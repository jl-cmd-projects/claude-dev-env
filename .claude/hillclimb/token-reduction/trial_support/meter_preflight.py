"""Read the account's meter through the account broker before the first brokered trial launches.

Runner exit codes here are the runner's own (``RUNNER_*_EXIT_CODE``); the
broker's exit codes (``BROKER_*_EXIT_CODE``) are inputs and never leave the
runner as its own exit code::

    broker run [--account-digest D] -- python -c ""      report in the run directory
      broker exit 0                                       ready: the broker chose the account, so trials start
      broker exit 3, wait_cause meter_unread, and every unread read was HTTP 401 or 403
                                                          runner exit 7 at once: the usage endpoint rejected the sign-in
      broker exit 3, wait_cause meter_unread              wait, then read again, up to METER_PREFLIGHT_READ_ATTEMPTS reads
      broker exit 3, wait_cause meter_unread, last read   runner exit 5: no meter reading
      broker exit 3, wait_cause no_room or outside_roster_spent
                                                          runner exit 6: quota spent; the message names a reset
                                                          time only when the broker's reason names one
      any other broker exit, or no exit in time           runner exit 5, detailed by broker_exit_label:
                                                          broker exit 6 unknown or ambiguous digest, broker exit 4
                                                          no usable sign-in token, broker exit 3 with no known
                                                          wait_cause, broker exit 5 preflight-child-failed; any
                                                          other code reads "account broker exited N"

A report value of the wrong JSON type reads as absent (``report_text``,
``report_mapping``), and a report that cannot be decoded reads as ``{}``, so
a malformed report ends in one of the exits above.

The preflight starts the same broker command a trial starts, the broker of
this checkout, pinned the same way, so the broker reads the same meter and
makes the same choice. Its child is a Python process that does nothing. The
broker runs with no pipes: stdout goes to the null device and stderr to a
temporary file, so a grandchild that outlives it holds no pipe the runner
waits on. A broker that runs past ``METER_PREFLIGHT_TIMEOUT_SECONDS`` has its
process tree ended (``process_tree_kill.terminate_process_tree``), and the
runner waits at most ``METER_PREFLIGHT_KILL_WAIT_SECONDS`` more.

The HTTP status of each unread meter read comes from ``unread_http_statuses``,
the one place that parses the broker's reason text: a status counts only where
it opens an account's parenthesized unread reason, ``(HTTP Error 429:`` or
``(usage probe failed: HTTP Error 429:``. A wait before the next read lasts
the backoff for that read, ``METER_PREFLIGHT_FIRST_DELAY_SECONDS`` times
``METER_PREFLIGHT_DELAY_FACTOR`` per earlier wait. After an HTTP 429 the wait
is raised to the broker's next meter check (``final_decision.resets_at`` plus
``METER_PREFLIGHT_NEXT_CHECK_MARGIN_SECONDS``), since the broker holds a
rate-limited meter until then and a read before it returns the same unread
meter. Any other unread meter, such as a read timeout, carries no hold, so the
plain backoff applies. Each wait is capped at
``METER_PREFLIGHT_MAX_DELAY_SECONDS``. Once a read succeeds, the broker state
holds a good reading, and the broker keeps it through a later meter-read rate
limit, so a trial's launch chooses on it and does not wait with
``meter_unread``. A refusal starts no trial, so no trial is recorded as
``broker-wait`` for want of a first reading.
"""

from __future__ import annotations

import contextlib
import importlib
import logging
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import IO

from token_table_support.config.constants import TEXT_ENCODING
from trial_support.config.constants import (
    ALL_QUOTA_WAIT_CAUSES,
    ALL_REJECTED_SIGN_IN_HTTP_STATUSES,
    BROKER_WAIT_EXIT_CODE,
    DECISION_REASON_KEY,
    DECISION_RESETS_AT_KEY,
    DECODE_ERROR_HANDLER,
    FAILURE_ADVISOR_BLOCKED,
    FAILURE_EXIT_CODE,
    FAILURE_PREFLIGHT_CHILD,
    FINAL_DECISION_KEY,
    HTTP_STATUS_SEPARATOR,
    KNOWN_RESET_MARKER,
    METER_PREFLIGHT_DELAY_FACTOR,
    METER_PREFLIGHT_FIRST_DELAY_SECONDS,
    METER_PREFLIGHT_KILL_WAIT_SECONDS,
    METER_PREFLIGHT_MAX_DELAY_SECONDS,
    METER_PREFLIGHT_NEXT_CHECK_MARGIN_SECONDS,
    METER_PREFLIGHT_READ_ATTEMPTS,
    METER_PREFLIGHT_REPORT_TEMPLATE,
    METER_PREFLIGHT_TIMEOUT_SECONDS,
    METER_UNREAD_WAIT_CAUSE,
    OUTSIDE_ROSTER_SPENT_WAIT_CAUSE,
    PROCESS_TREE_MODULE_NAME,
    PROCESS_TREE_SUPPORT_ROOT,
    RATE_LIMITED_HTTP_STATUS,
    RUNNER_NO_METER_READING_EXIT_CODE,
    RUNNER_QUOTA_SPENT_EXIT_CODE,
    RUNNER_SIGN_IN_REJECTED_EXIT_CODE,
    SUCCESS_EXIT_CODE,
    SUMMARY_LOGGER_NAME,
    UNREAD_HTTP_STATUS_PATTERN,
    WAIT_CAUSE_KEY,
)
from trial_support.launcher import meter_preflight_argv
from trial_support.provenance import read_broker_report, report_mapping, report_text
from trial_support.trial import broker_exit_label

summary_logger = logging.getLogger(SUMMARY_LOGGER_NAME)


@dataclass(frozen=True)
class BrokerExit:
    exit_code: int | None
    error_text: str


BrokerProcess = Callable[[list[str]], BrokerExit]


@dataclass(frozen=True)
class MeterPreflight:
    broker_process: BrokerProcess
    sleep: Callable[[float], None]
    clock: Callable[[], datetime]


class MeterPreflightRunFatal(Exception):
    """The preflight found no usable meter reading, so the run stops before any trial starts."""

    def __init__(self, exit_code: int, message: str) -> None:
        super().__init__(message)
        self.exit_code = exit_code
        self.message = message


def _process_tree_module() -> ModuleType:
    if str(PROCESS_TREE_SUPPORT_ROOT) not in sys.path:
        sys.path.append(str(PROCESS_TREE_SUPPORT_ROOT))
    return importlib.import_module(PROCESS_TREE_MODULE_NAME)


def _last_line(stderr_file: IO[bytes]) -> str:
    stderr_file.seek(0)
    all_lines = stderr_file.read().decode(TEXT_ENCODING, DECODE_ERROR_HANDLER).strip().splitlines()
    return all_lines[-1] if all_lines else ""


def run_broker_process(all_argv: list[str]) -> BrokerExit:
    """Start the account broker with no pipes and wait for it, bounded.

    ::

        broker exits 3 at once                     ->  BrokerExit(3, <last stderr line>)
        broker exits, a grandchild keeps running   ->  BrokerExit(<code>, ...) as soon as the broker exits
        broker runs past the timeout               ->  tree ended; BrokerExit(None, "no exit within N s")
        broker cannot start                        ->  BrokerExit(None, "<error type>: <error>")

    Args:
        all_argv: The broker command.

    Returns:
        The broker's exit code and its last stderr line, or no exit code and
        the error text when it could not start or did not exit within
        ``METER_PREFLIGHT_TIMEOUT_SECONDS``.
    """
    process_tree = _process_tree_module()
    with tempfile.TemporaryFile() as stderr_file:
        try:
            process = subprocess.Popen(
                all_argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=stderr_file,
                start_new_session=process_tree.should_start_new_session(),
            )
        except OSError as error:
            return BrokerExit(None, f"{type(error).__name__}: {error}")
        try:
            exit_code = process.wait(timeout=METER_PREFLIGHT_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            process_tree.terminate_process_tree(process)
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=METER_PREFLIGHT_KILL_WAIT_SECONDS)
            return BrokerExit(None, f"no exit within {METER_PREFLIGHT_TIMEOUT_SECONDS} s")
        return BrokerExit(exit_code, _last_line(stderr_file))


def live_meter_preflight() -> MeterPreflight:
    """Return the preflight the command line runs: the checkout's broker, the wall clock and ``time.sleep``."""
    return MeterPreflight(run_broker_process, time.sleep, lambda: datetime.now(timezone.utc))


def unread_http_statuses(all_decision_fields: dict[str, object]) -> tuple[int, ...]:
    """Return the HTTP status of each unread meter read the broker's decision names.

    ::

        "... (acct (usage probe failed: HTTP Error 429: Too Many Requests)); next check at ..."  ->  (429,)
        "... (acct (HTTP Error 401: Unauthorized))"                                             ->  (401,)
        "... (acct (HTTP Error 500: upstream said HTTP Error 429 earlier))"                     ->  (500,)
        "... (acct (<urlopen error timed out>))", or a reason that is not text                  ->  ()

    Every caller reads unread statuses through this function, the one parse
    of the broker's reason text.

    Args:
        all_decision_fields: The broker report's ``final_decision``.

    Returns:
        The statuses in reason order.
    """
    reason = report_text(all_decision_fields, DECISION_REASON_KEY) or ""
    return tuple(int(each_status) for each_status in UNREAD_HTTP_STATUS_PATTERN.findall(reason))


def _is_rate_limited(all_decision_fields: dict[str, object]) -> bool:
    return RATE_LIMITED_HTTP_STATUS in unread_http_statuses(all_decision_fields)


def _is_sign_in_rejected(all_decision_fields: dict[str, object]) -> bool:
    all_statuses = unread_http_statuses(all_decision_fields)
    return bool(all_statuses) and all(each_status in ALL_REJECTED_SIGN_IN_HTTP_STATUSES for each_status in all_statuses)


def _seconds_until_next_check(all_decision_fields: dict[str, object], now: datetime) -> float:
    resets_text = report_text(all_decision_fields, DECISION_RESETS_AT_KEY)
    if resets_text is None:
        return 0.0
    try:
        next_check = datetime.fromisoformat(resets_text)
        if next_check.tzinfo is None:
            next_check = next_check.replace(tzinfo=timezone.utc)
        return (next_check - now).total_seconds()
    except (ValueError, OverflowError):
        return 0.0


def wait_seconds(wait_index: int, all_decision_fields: dict[str, object], now: datetime) -> float:
    """Return how long to wait before the next meter read.

    ::

        wait 0, no rate limit                        ->  60 s
        wait 2, no rate limit                        ->  240 s
        wait 0, rate limit, next check in 300 s      ->  305 s
        wait 0, rate limit, next check in 2 hours    ->  1230 s
        wait 0, timeout, placeholder check in 1 hour ->  60 s

    Args:
        wait_index: How many waits came before this one.
        all_decision_fields: The broker report's ``final_decision``.
        now: The current time.

    Returns:
        The backoff for this wait, raised to the broker's next meter check
        plus a margin after an HTTP 429, capped at
        ``METER_PREFLIGHT_MAX_DELAY_SECONDS``.
    """
    backoff_seconds = METER_PREFLIGHT_FIRST_DELAY_SECONDS * METER_PREFLIGHT_DELAY_FACTOR**wait_index
    next_check_seconds = (
        _seconds_until_next_check(all_decision_fields, now) + METER_PREFLIGHT_NEXT_CHECK_MARGIN_SECONDS
        if _is_rate_limited(all_decision_fields)
        else 0.0
    )
    return min(max(backoff_seconds, next_check_seconds), METER_PREFLIGHT_MAX_DELAY_SECONDS)


def _account_text(account_digest: str | None) -> str:
    return f"account {account_digest}" if account_digest is not None else "any roster account"


def _unread_text(all_decision_fields: dict[str, object]) -> str:
    return (
        "the usage endpoint rate-limited the meter read (HTTP 429)"
        if _is_rate_limited(all_decision_fields)
        else "the meter went unread"
    )


def _retry_text(all_decision_fields: dict[str, object]) -> str:
    resets_text = report_text(all_decision_fields, DECISION_RESETS_AT_KEY)
    return f"; run again after {resets_text}" if resets_text is not None else ""


def _known_reset_text(all_decision_fields: dict[str, object]) -> str:
    is_known_reset = KNOWN_RESET_MARKER in (report_text(all_decision_fields, DECISION_REASON_KEY) or "")
    return _retry_text(all_decision_fields) if is_known_reset else ""


def _quota_text(all_decision_fields: dict[str, object], account_digest: str | None) -> str:
    wait_cause = report_text(all_decision_fields, WAIT_CAUSE_KEY)
    if wait_cause == OUTSIDE_ROSTER_SPENT_WAIT_CAUSE:
        return f"an account outside the roster is spent (wait_cause {wait_cause})"
    if account_digest is None:
        return f"no roster account has room (wait_cause {wait_cause})"
    return f"account {account_digest} has no room (wait_cause {wait_cause})"


def _refusal_cause(
    broker_exit: BrokerExit, all_report_fields: dict[str, object], account_digest: str | None
) -> tuple[int, str]:
    all_decision_fields = report_mapping(all_report_fields, FINAL_DECISION_KEY)
    wait_cause = report_text(all_decision_fields, WAIT_CAUSE_KEY)
    if broker_exit.exit_code == BROKER_WAIT_EXIT_CODE and wait_cause in ALL_QUOTA_WAIT_CAUSES:
        return (
            RUNNER_QUOTA_SPENT_EXIT_CODE,
            f"{_quota_text(all_decision_fields, account_digest)}; no trial started{_known_reset_text(all_decision_fields)}",
        )
    if broker_exit.exit_code is None:
        return (
            RUNNER_NO_METER_READING_EXIT_CODE,
            f"the account broker did not finish: {broker_exit.error_text}; no trial started",
        )
    label, detail = broker_exit_label(broker_exit.exit_code, all_report_fields)
    if label == FAILURE_EXIT_CODE:
        detail = f"account broker exited {broker_exit.exit_code}"
    if label == FAILURE_ADVISOR_BLOCKED:
        label, detail = FAILURE_PREFLIGHT_CHILD, f"account broker exited {broker_exit.exit_code}; the no-op Python child failed"
    stderr_note = f"; broker stderr: {broker_exit.error_text}" if broker_exit.error_text else ""
    return (
        RUNNER_NO_METER_READING_EXIT_CODE,
        f"no meter reading for {_account_text(account_digest)}: {label}: {detail}{stderr_note}; no trial started",
    )


def _unread_meter_decision(
    preflight: MeterPreflight, run_directory: Path, account_digest: str | None, read_number: int
) -> dict[str, object] | None:
    report_path = run_directory / METER_PREFLIGHT_REPORT_TEMPLATE.format(read_number=read_number)
    broker_exit = preflight.broker_process(meter_preflight_argv(report_path, account_digest))
    if broker_exit.exit_code == SUCCESS_EXIT_CODE:
        return None
    all_report_fields = read_broker_report(report_path)
    all_decision_fields = report_mapping(all_report_fields, FINAL_DECISION_KEY)
    is_unread_wait = (
        broker_exit.exit_code == BROKER_WAIT_EXIT_CODE
        and report_text(all_decision_fields, WAIT_CAUSE_KEY) == METER_UNREAD_WAIT_CAUSE
    )
    if not is_unread_wait:
        raise MeterPreflightRunFatal(*_refusal_cause(broker_exit, all_report_fields, account_digest))
    if _is_sign_in_rejected(all_decision_fields):
        raise MeterPreflightRunFatal(
            RUNNER_SIGN_IN_REJECTED_EXIT_CODE,
            f"the usage endpoint rejected the sign-in of {_account_text(account_digest)}"
            f" (HTTP {HTTP_STATUS_SEPARATOR.join(str(each) for each in unread_http_statuses(all_decision_fields))});"
            " no trial started; sign the account in again",
        )
    return all_decision_fields


def require_meter_reading(preflight: MeterPreflight, run_directory: Path, account_digest: str | None) -> int:
    """Read the account's meter through the broker until the broker would run a trial, as the module docstring lists.

    Args:
        preflight: The broker process, the sleep and the clock.
        run_directory: The run directory that receives each read's broker report.
        account_digest: The pinned account, or None when the broker may choose any account.

    Returns:
        The number of reads it took.

    Raises:
        MeterPreflightRunFatal: No read let the broker choose the account; its
            exit code is runner exit 5 (no meter reading), 6 (quota spent) or
            7 (sign-in rejected).
    """
    account_text = _account_text(account_digest)
    all_decision_fields: dict[str, object] = {}
    for each_read_number in range(1, METER_PREFLIGHT_READ_ATTEMPTS + 1):
        unread_decision = _unread_meter_decision(preflight, run_directory, account_digest, each_read_number)
        if unread_decision is None:
            summary_logger.info(
                "meter preflight: read %d of %d: the broker chose %s; trials start",
                each_read_number, METER_PREFLIGHT_READ_ATTEMPTS, account_text,
            )
            return each_read_number
        all_decision_fields = unread_decision
        if each_read_number == METER_PREFLIGHT_READ_ATTEMPTS:
            break
        delay_seconds = wait_seconds(each_read_number - 1, all_decision_fields, preflight.clock())
        summary_logger.info(
            "meter preflight: read %d of %d: %s for %s; reading again in %.0f s",
            each_read_number, METER_PREFLIGHT_READ_ATTEMPTS, _unread_text(all_decision_fields), account_text, delay_seconds,
        )
        preflight.sleep(delay_seconds)
    raise MeterPreflightRunFatal(
        RUNNER_NO_METER_READING_EXIT_CODE,
        f"no meter reading for {account_text} after {METER_PREFLIGHT_READ_ATTEMPTS} reads:"
        f" {_unread_text(all_decision_fields)}; no trial started"
        f"{_retry_text(all_decision_fields) if _is_rate_limited(all_decision_fields) else ''}",
    )
