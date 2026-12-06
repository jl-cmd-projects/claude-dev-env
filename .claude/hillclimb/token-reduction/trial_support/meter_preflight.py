"""Read the account's meter through the account broker before the first brokered trial launches.

Runner exit codes here are the runner's own (``RUNNER_*_EXIT_CODE``); the
broker's exit codes (``BROKER_*_EXIT_CODE``) are inputs and never leave the
runner as its own exit code. Each read's refusal is labeled by
``broker_refusal.classify_broker_exit`` from the broker's exit code and its
report's structured fields, the same labels a trial's launch gets::

    broker run [--account-digest D] -- python -c ""      report in the run directory
      broker exit 0                                       ready: the broker chose the account, so trials start
      broker-sign-in-refused (every meter_unread_details entry signed_out, on broker exit 3 or 4)
                                                          runner exit 7 at once: sign the account in again
      broker-wait-meter-unread                            wait, then read again, up to METER_PREFLIGHT_READ_ATTEMPTS reads
      broker-wait-meter-unread on the last read           runner exit 5: no meter reading
      broker-wait-no-room or broker-wait-outside-roster-spent
                                                          runner exit 6: quota spent; the message names
                                                          final_decision.resets_at when the report has one
      any other broker exit, or no exit in time           runner exit 5, with the label and detail: broker exit 6
                                                          unknown or ambiguous digest, broker exit 4 with no
                                                          signed-out cause broker-no-usable-account, broker exit 3
                                                          with no known wait_cause broker-wait, broker exit 5
                                                          preflight-child-failed; any other code reads
                                                          "account broker exited N"

A report value of the wrong JSON type reads as absent, and a report that
cannot be decoded reads as ``{}``, so a malformed report ends in one of the
exits above; a report without ``meter_unread_details`` is never signed out
and never rate limited.

The preflight starts the same broker command a trial starts, the broker of
this checkout (``MeterPreflight.broker_script``), pinned the same way, so the
broker reads the same meter and makes the same choice. Its child is a Python
process that does nothing. The broker runs with no pipes: stdout goes to the
null device and stderr to a temporary file, so a grandchild that outlives it
holds no pipe the runner waits on. A broker that runs past
``METER_PREFLIGHT_TIMEOUT_SECONDS`` has its process tree ended
(``process_tree_kill.terminate_process_tree``), and the runner waits at most
``METER_PREFLIGHT_KILL_WAIT_SECONDS`` more.

A wait before the next read is ``broker_refusal.wait_seconds``: the backoff
for that read, raised after an HTTP 429 (an entry's ``http_status``) to the
broker's ``final_decision.retry_at`` plus a margin, since the broker holds a
rate-limited meter until then, and capped at
``METER_PREFLIGHT_MAX_DELAY_SECONDS``. Once a read succeeds, the broker state
holds a good reading, and the broker keeps it through a later meter-read rate
limit. A refusal starts no trial, so no trial is recorded for want of a first
reading.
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
from trial_support.broker_refusal import (
    BrokerRefusal,
    classify_broker_exit,
    is_rate_limited,
    retry_at,
    wait_seconds,
)
from trial_support.config.constants import (
    ALL_QUOTA_WAIT_CAUSES,
    DECISION_RESETS_AT_KEY,
    DECODE_ERROR_HANDLER,
    FAILURE_ADVISOR_BLOCKED,
    FAILURE_BROKER_SIGN_IN_REFUSED,
    FAILURE_EXIT_CODE,
    FAILURE_PREFLIGHT_CHILD,
    METER_PREFLIGHT_KILL_WAIT_SECONDS,
    METER_PREFLIGHT_READ_ATTEMPTS,
    METER_PREFLIGHT_REPORT_TEMPLATE,
    METER_PREFLIGHT_TIMEOUT_SECONDS,
    OUTSIDE_ROSTER_SPENT_WAIT_CAUSE,
    PROCESS_TREE_MODULE_NAME,
    PROCESS_TREE_SUPPORT_ROOT,
    REPOSITORY_BROKER_SCRIPT,
    RUNNER_NO_METER_READING_EXIT_CODE,
    RUNNER_QUOTA_SPENT_EXIT_CODE,
    RUNNER_SIGN_IN_REJECTED_EXIT_CODE,
    SUCCESS_EXIT_CODE,
    SUMMARY_LOGGER_NAME,
    WAIT_CAUSE_KEY,
)
from trial_support.launcher import meter_preflight_argv
from trial_support.provenance import read_broker_report, report_text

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
    broker_script: Path = REPOSITORY_BROKER_SCRIPT


class MeterPreflightRunFatal(Exception):
    """The preflight refused, so the run stops before any trial starts."""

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


def live_meter_preflight(
    broker_script: Path = REPOSITORY_BROKER_SCRIPT, sleep: Callable[[float], None] = time.sleep
) -> MeterPreflight:
    """Return the preflight the command line runs: ``run_broker_process``, the wall clock and ``sleep``.

    Args:
        broker_script: The broker script to start, the checkout's broker
            unless a test passes its own through ``run_trials.main``.
        sleep: The wait between reads, ``time.sleep`` unless a test passes its own.

    Returns:
        The preflight.
    """
    return MeterPreflight(run_broker_process, sleep, lambda: datetime.now(timezone.utc), broker_script)


def _account_text(account_digest: str | None) -> str:
    return f"account {account_digest}" if account_digest is not None else "any roster account"


def _signed_out_subject(account_digest: str | None) -> str:
    return f"account {account_digest}" if account_digest is not None else "every roster account"


def unread_text(all_decision_fields: dict[str, object]) -> str:
    """Return what kept the meter unread, from the structured report fields.

    Args:
        all_decision_fields: The broker report's ``final_decision``.

    Returns:
        A rate limit (HTTP 429) when an entry of ``meter_unread_details``
        says so, else a plain unread meter.
    """
    return (
        "the usage endpoint rate-limited the meter read (HTTP 429)"
        if is_rate_limited(all_decision_fields)
        else "the meter went unread"
    )


def retry_text(all_decision_fields: dict[str, object]) -> str:
    """Return when the broker's rate-limit hold ends, as a clause to append, or nothing.

    Args:
        all_decision_fields: The broker report's ``final_decision``.

    Returns:
        ``; run again after <retry_at>`` after an HTTP 429 whose hold end
        parses, else an empty string.
    """
    hold_end = retry_at(all_decision_fields) if is_rate_limited(all_decision_fields) else None
    return f"; run again after {hold_end.isoformat()}" if hold_end is not None else ""


def _quota_text(all_decision_fields: dict[str, object], account_digest: str | None) -> str:
    wait_cause = report_text(all_decision_fields, WAIT_CAUSE_KEY)
    resets_text = report_text(all_decision_fields, DECISION_RESETS_AT_KEY)
    reset_clause = f"; run again after {resets_text}" if resets_text is not None else ""
    if wait_cause == OUTSIDE_ROSTER_SPENT_WAIT_CAUSE:
        return f"an account outside the roster is spent (wait_cause {wait_cause}); no trial started{reset_clause}"
    if wait_cause not in ALL_QUOTA_WAIT_CAUSES:
        return f"the broker holds {_account_text(account_digest)} after a usage limit; no trial started"
    if account_digest is None:
        return f"no roster account has room (wait_cause {wait_cause}); no trial started{reset_clause}"
    return f"account {account_digest} has no room (wait_cause {wait_cause}); no trial started{reset_clause}"


def _refusal_cause(broker_exit: BrokerExit, refusal: BrokerRefusal, account_digest: str | None) -> tuple[int, str]:
    if refusal.runner_exit_code == RUNNER_QUOTA_SPENT_EXIT_CODE:
        return RUNNER_QUOTA_SPENT_EXIT_CODE, _quota_text(refusal.all_decision_fields, account_digest)
    if refusal.runner_exit_code == RUNNER_SIGN_IN_REJECTED_EXIT_CODE and refusal.label == FAILURE_BROKER_SIGN_IN_REFUSED:
        return (
            RUNNER_SIGN_IN_REJECTED_EXIT_CODE,
            (
                f"the broker reports {_signed_out_subject(account_digest)} signed out: {refusal.detail};"
                " no trial started; sign the account in again"
            ),
        )
    label, detail = refusal.label, refusal.detail
    if label == FAILURE_EXIT_CODE:
        detail = f"account broker exited {broker_exit.exit_code}"
    if label == FAILURE_ADVISOR_BLOCKED:
        label, detail = FAILURE_PREFLIGHT_CHILD, f"account broker exited {broker_exit.exit_code}; the no-op Python child failed"
    stderr_note = f"; broker stderr: {broker_exit.error_text}" if broker_exit.error_text else ""
    return (
        RUNNER_NO_METER_READING_EXIT_CODE,
        f"no meter reading for {_account_text(account_digest)}: {label}: {detail}{stderr_note}; no trial started",
    )


def _unread_meter_refusal(
    preflight: MeterPreflight, run_directory: Path, account_digest: str | None, read_number: int
) -> BrokerRefusal | None:
    report_path = run_directory / METER_PREFLIGHT_REPORT_TEMPLATE.format(read_number=read_number)
    broker_exit = preflight.broker_process(meter_preflight_argv(report_path, account_digest, preflight.broker_script))
    if broker_exit.exit_code == SUCCESS_EXIT_CODE:
        return None
    if broker_exit.exit_code is None:
        raise MeterPreflightRunFatal(
            RUNNER_NO_METER_READING_EXIT_CODE,
            f"the account broker did not finish: {broker_exit.error_text}; no trial started",
        )
    refusal = classify_broker_exit(broker_exit.exit_code, read_broker_report(report_path))
    if not refusal.is_waitable:
        raise MeterPreflightRunFatal(*_refusal_cause(broker_exit, refusal, account_digest))
    return refusal


def require_meter_reading(preflight: MeterPreflight, run_directory: Path, account_digest: str | None) -> int:
    """Read the account's meter through the broker until the broker would run a trial, as the module docstring lists.

    Args:
        preflight: The broker process, the sleep, the clock and the broker script.
        run_directory: The run directory that receives each read's broker report.
        account_digest: The pinned account, or None when the broker may choose any account.

    Returns:
        The number of reads it took.

    Raises:
        MeterPreflightRunFatal: No read let the broker choose the account; its
            exit code is runner exit 5 (no meter reading), 6 (quota spent) or
            7 (sign-in refused).
    """
    account_text = _account_text(account_digest)
    all_decision_fields: dict[str, object] = {}
    for each_read_number in range(1, METER_PREFLIGHT_READ_ATTEMPTS + 1):
        refusal = _unread_meter_refusal(preflight, run_directory, account_digest, each_read_number)
        if refusal is None:
            summary_logger.info(
                "meter preflight: read %d of %d: the broker chose %s; trials start",
                each_read_number, METER_PREFLIGHT_READ_ATTEMPTS, account_text,
            )
            return each_read_number
        all_decision_fields = refusal.all_decision_fields
        if each_read_number == METER_PREFLIGHT_READ_ATTEMPTS:
            break
        delay_seconds = wait_seconds(each_read_number - 1, all_decision_fields, preflight.clock())
        summary_logger.info(
            "meter preflight: read %d of %d: %s for %s; reading again in %.0f s",
            each_read_number, METER_PREFLIGHT_READ_ATTEMPTS, unread_text(all_decision_fields), account_text, delay_seconds,
        )
        preflight.sleep(delay_seconds)
    raise MeterPreflightRunFatal(
        RUNNER_NO_METER_READING_EXIT_CODE,
        f"no meter reading for {account_text} after {METER_PREFLIGHT_READ_ATTEMPTS} reads:"
        f" {unread_text(all_decision_fields)}; no trial started{retry_text(all_decision_fields)}",
    )
