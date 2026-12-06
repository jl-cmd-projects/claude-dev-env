"""Read the account's meter through the account broker before the first brokered trial launches.

::

    broker run [--account-digest D] -- python -c ""      report in the run directory
      exit 0                                              ready: the broker chose the account, so trials start
      exit 3, wait_cause meter_unread                     wait, then read again, up to METER_PREFLIGHT_READ_ATTEMPTS reads
      exit 3, wait_cause meter_unread on the last read    MeterPreflightRunFatal, exit 5
      exit 3, wait_cause no_room or outside_roster_spent  MeterPreflightRunFatal, exit 6: quota spent; the message
                                                          names a reset time only when the broker's reason names one
      any other exit, or no exit in time                  MeterPreflightRunFatal, exit 5, detailed by broker_exit_label:
                                                          6 unknown or ambiguous digest, 4 no usable sign-in token,
                                                          3 with no known wait_cause, 5 preflight-child-failed;
                                                          any other code reads "account broker exited N"

The preflight starts the same broker command a trial starts, pinned the same
way, so the broker reads the same meter and makes the same choice. Its child
is a Python process that does nothing. A wait before the next read lasts the
backoff for that read, ``METER_PREFLIGHT_FIRST_DELAY_SECONDS`` times
``METER_PREFLIGHT_DELAY_FACTOR`` per earlier wait. When the broker's reason
names a rate limit (``HTTP Error 429``), the wait is raised to the broker's
next meter check (``final_decision.resets_at`` plus
``METER_PREFLIGHT_NEXT_CHECK_MARGIN_SECONDS``), since the broker holds a
rate-limited meter until then and a read before it returns the same unread
meter. Any other unread meter, such as a read timeout, carries no hold, so
the plain backoff applies. Each wait is capped at ``METER_PREFLIGHT_MAX_DELAY_SECONDS``. Once a read
succeeds, the broker state holds a good reading, and the broker keeps it
through a later meter-read rate limit, so a trial's launch chooses on it and
does not wait with ``meter_unread``. A refusal starts no trial, so no trial is
recorded as ``broker-wait`` for want of a first reading.
"""

from __future__ import annotations

import logging
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from token_table_support.config.constants import TEXT_ENCODING
from trial_support.config.constants import (
    ALL_QUOTA_WAIT_CAUSES,
    BROKER_WAIT_EXIT_CODE,
    DECISION_REASON_KEY,
    DECISION_RESETS_AT_KEY,
    DECODE_ERROR_HANDLER,
    FAILURE_ADVISOR_BLOCKED,
    FAILURE_EXIT_CODE,
    FAILURE_PREFLIGHT_CHILD,
    FINAL_DECISION_KEY,
    KNOWN_RESET_MARKER,
    METER_PREFLIGHT_DELAY_FACTOR,
    METER_PREFLIGHT_FAILED_EXIT_CODE,
    METER_PREFLIGHT_FIRST_DELAY_SECONDS,
    METER_PREFLIGHT_MAX_DELAY_SECONDS,
    METER_PREFLIGHT_NEXT_CHECK_MARGIN_SECONDS,
    METER_PREFLIGHT_READ_ATTEMPTS,
    METER_PREFLIGHT_REPORT_TEMPLATE,
    METER_PREFLIGHT_TIMEOUT_SECONDS,
    METER_RATE_LIMIT_MARKER,
    METER_UNREAD_WAIT_CAUSE,
    OUTSIDE_ROSTER_SPENT_WAIT_CAUSE,
    QUOTA_SPENT_EXIT_CODE,
    SUCCESS_EXIT_CODE,
    SUMMARY_LOGGER_NAME,
    WAIT_CAUSE_KEY,
)
from trial_support.launcher import meter_preflight_argv
from trial_support.provenance import read_broker_report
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


def run_broker_process(all_argv: list[str]) -> BrokerExit:
    """Start the account broker with an empty stdin and wait for it.

    Args:
        all_argv: The broker command.

    Returns:
        The broker's exit code and its last stderr line, or no exit code and
        the error text when it could not start or did not exit within
        ``METER_PREFLIGHT_TIMEOUT_SECONDS``.
    """
    try:
        completed = subprocess.run(
            all_argv,
            input=b"",
            capture_output=True,
            timeout=METER_PREFLIGHT_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return BrokerExit(None, f"no exit within {METER_PREFLIGHT_TIMEOUT_SECONDS} s")
    except OSError as error:
        return BrokerExit(None, f"{type(error).__name__}: {error}")
    all_stderr_lines = (
        completed.stderr.decode(TEXT_ENCODING, DECODE_ERROR_HANDLER)
        .strip()
        .splitlines()
    )
    return BrokerExit(
        completed.returncode, all_stderr_lines[-1] if all_stderr_lines else ""
    )


def live_meter_preflight() -> MeterPreflight:
    """Return the preflight the command line runs: the installed broker, the wall clock and ``time.sleep``."""
    return MeterPreflight(
        run_broker_process, time.sleep, lambda: datetime.now(timezone.utc)
    )


def _account_text(account_digest: str | None) -> str:
    return (
        f"account {account_digest}"
        if account_digest is not None
        else "any roster account"
    )


def _is_rate_limited(all_decision_fields: dict[str, object]) -> bool:
    return METER_RATE_LIMIT_MARKER in str(all_decision_fields.get(DECISION_REASON_KEY, ""))


def _seconds_until_next_check(
    all_decision_fields: dict[str, object], now: datetime
) -> float:
    resets_text = all_decision_fields.get(DECISION_RESETS_AT_KEY)
    if not isinstance(resets_text, str):
        return 0.0
    try:
        next_check = datetime.fromisoformat(resets_text)
    except ValueError:
        return 0.0
    if next_check.tzinfo is None:
        next_check = next_check.replace(tzinfo=timezone.utc)
    return (next_check - now).total_seconds()


def wait_seconds(
    wait_index: int, all_decision_fields: dict[str, object], now: datetime
) -> float:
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
        plus a margin when the reason names a rate limit, capped at
        ``METER_PREFLIGHT_MAX_DELAY_SECONDS``.
    """
    backoff_seconds = (
        METER_PREFLIGHT_FIRST_DELAY_SECONDS * METER_PREFLIGHT_DELAY_FACTOR**wait_index
    )
    next_check_seconds = (
        _seconds_until_next_check(all_decision_fields, now) + METER_PREFLIGHT_NEXT_CHECK_MARGIN_SECONDS
        if _is_rate_limited(all_decision_fields)
        else 0.0
    )
    return min(
        max(backoff_seconds, next_check_seconds), METER_PREFLIGHT_MAX_DELAY_SECONDS
    )


def _final_decision(all_report_fields: dict[str, object]) -> dict[str, object]:
    all_decision_fields = all_report_fields.get(FINAL_DECISION_KEY)
    return all_decision_fields if isinstance(all_decision_fields, dict) else {}


def _unread_text(all_decision_fields: dict[str, object]) -> str:
    return (
        "the usage endpoint rate-limited the meter read (HTTP 429)"
        if _is_rate_limited(all_decision_fields)
        else "the meter went unread"
    )


def _retry_text(all_decision_fields: dict[str, object]) -> str:
    resets_text = all_decision_fields.get(DECISION_RESETS_AT_KEY)
    return f"; run again after {resets_text}" if isinstance(resets_text, str) else ""


def _known_reset_text(all_decision_fields: dict[str, object]) -> str:
    is_known_reset = KNOWN_RESET_MARKER in str(all_decision_fields.get(DECISION_REASON_KEY, ""))
    return _retry_text(all_decision_fields) if is_known_reset else ""


def _quota_text(all_decision_fields: dict[str, object], account_digest: str | None) -> str:
    wait_cause = all_decision_fields.get(WAIT_CAUSE_KEY)
    if wait_cause == OUTSIDE_ROSTER_SPENT_WAIT_CAUSE:
        return f"an account outside the roster is spent (wait_cause {wait_cause})"
    if account_digest is None:
        return f"no roster account has room (wait_cause {wait_cause})"
    return f"account {account_digest} has no room (wait_cause {wait_cause})"


def _refusal_cause(
    broker_exit: BrokerExit, all_report_fields: dict[str, object], account_digest: str | None
) -> tuple[int, str]:
    all_decision_fields = _final_decision(all_report_fields)
    if broker_exit.exit_code == BROKER_WAIT_EXIT_CODE and all_decision_fields.get(WAIT_CAUSE_KEY) in ALL_QUOTA_WAIT_CAUSES:
        return (
            QUOTA_SPENT_EXIT_CODE,
            f"{_quota_text(all_decision_fields, account_digest)}; no trial started{_known_reset_text(all_decision_fields)}",
        )
    if broker_exit.exit_code is None:
        return (
            METER_PREFLIGHT_FAILED_EXIT_CODE,
            f"the account broker did not finish: {broker_exit.error_text}; no trial started",
        )
    label, detail = broker_exit_label(broker_exit.exit_code, all_report_fields)
    if label == FAILURE_EXIT_CODE:
        detail = f"account broker exited {broker_exit.exit_code}"
    if label == FAILURE_ADVISOR_BLOCKED:
        label, detail = FAILURE_PREFLIGHT_CHILD, f"account broker exited {broker_exit.exit_code}; the no-op Python child failed"
    stderr_note = (
        f"; broker stderr: {broker_exit.error_text}" if broker_exit.error_text else ""
    )
    return (
        METER_PREFLIGHT_FAILED_EXIT_CODE,
        f"no meter reading for {_account_text(account_digest)}: {label}: {detail}{stderr_note}; no trial started",
    )


def require_meter_reading(
    preflight: MeterPreflight, run_directory: Path, account_digest: str | None
) -> int:
    """Read the account's meter through the broker until the broker would run a trial, as the module docstring lists.

    Args:
        preflight: The broker process, the sleep and the clock.
        run_directory: The run directory that receives each read's broker report.
        account_digest: The pinned account, or None when the broker may choose any account.

    Returns:
        The number of reads it took.

    Raises:
        MeterPreflightRunFatal: No read let the broker choose the account; its
            exit code is 5 for a meter or broker fault and 6 for spent quota.
    """
    account_text = _account_text(account_digest)
    all_decision_fields: dict[str, object] = {}
    for each_read_number in range(1, METER_PREFLIGHT_READ_ATTEMPTS + 1):
        report_path = run_directory / METER_PREFLIGHT_REPORT_TEMPLATE.format(
            read_number=each_read_number
        )
        broker_exit = preflight.broker_process(
            meter_preflight_argv(report_path, account_digest)
        )
        if broker_exit.exit_code == SUCCESS_EXIT_CODE:
            summary_logger.info(
                "meter preflight: read %d of %d: the broker chose %s; trials start",
                each_read_number,
                METER_PREFLIGHT_READ_ATTEMPTS,
                account_text,
            )
            return each_read_number
        all_report_fields = read_broker_report(report_path)
        all_decision_fields = _final_decision(all_report_fields)
        is_unread_wait = (
            broker_exit.exit_code == BROKER_WAIT_EXIT_CODE
            and all_decision_fields.get(WAIT_CAUSE_KEY) == METER_UNREAD_WAIT_CAUSE
        )
        if not is_unread_wait:
            raise MeterPreflightRunFatal(*_refusal_cause(broker_exit, all_report_fields, account_digest))
        if each_read_number == METER_PREFLIGHT_READ_ATTEMPTS:
            break
        delay_seconds = wait_seconds(
            each_read_number - 1, all_decision_fields, preflight.clock()
        )
        summary_logger.info(
            "meter preflight: read %d of %d: %s for %s; reading again in %.0f s",
            each_read_number,
            METER_PREFLIGHT_READ_ATTEMPTS,
            _unread_text(all_decision_fields),
            account_text,
            delay_seconds,
        )
        preflight.sleep(delay_seconds)
    raise MeterPreflightRunFatal(
        METER_PREFLIGHT_FAILED_EXIT_CODE,
        f"no meter reading for {account_text} after {METER_PREFLIGHT_READ_ATTEMPTS} reads:"
        f" {_unread_text(all_decision_fields)}; no trial started"
        f"{_retry_text(all_decision_fields) if _is_rate_limited(all_decision_fields) else ''}",
    )
