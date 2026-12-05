"""Build the sanitized provenance line committed beside each trial.

One line per committed trial in ``run_logs/<harness>/<arm>.jsonl``::

    {"task_id": "t-a", "trial_id": "t1", "started_utc": "2026-12-05T14:03:09Z",
     "wall_seconds": 81.2, "terminal_subtype": "success", "num_turns": 9,
     "request_count": 9, "first_request_context_length": 21934,
     "claude_version": "2.5.0 (Claude Code)", "platform_system": "Linux",
     "platform_release": "6.8.0", "python_version": "3.13.1",
     "order_seed": 20261205, "account_digest": "direct", "arm_digest": "53ab9be6d6aa"}

``account_digest`` is the first 12 hex digits of SHA-256 over the account name of
the broker report's last ``attempt`` event, or ``direct``. A brokered trial
whose report names no account is discarded, so the key is never null. The line holds no
stream content, no absolute path, no host name, no account name and no email.

``arm_digest`` is ``trial_support.treatments.arm_digest`` of the resolved arm
that ran the trial. Lines committed before the key existed lack it; the only
reader, ``manifest`` replacing a killed attempt's line, keys on ``task_id``
and ``trial_id`` and accepts either form.
"""

from __future__ import annotations

import hashlib
import json
import platform
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from token_table_support.config.constants import (
    PROVENANCE_DIRECTORY_NAME,
    PROVENANCE_SUFFIX,
    TEXT_ENCODING,
)
from trial_support.config.constants import (
    ACCOUNT_KEY_LENGTH,
    ATTEMPT_EVENT_TYPE,
    DIRECT_ACCOUNT_KEY,
    FAILURE_BROKER_ACCOUNT,
)
from trial_support.definitions import Arm, TrialItemBlocked
from trial_support.treatments import arm_digest


@dataclass(frozen=True)
class TrialStamp:
    task_id: str
    trial_id: str
    started_utc: str
    wall_seconds: float


@dataclass(frozen=True)
class RunContext:
    claude_version: str | None
    order_seed: int
    is_direct: bool


def provenance_relative_path(harness: str, arm_name: str) -> str:
    """Return the committed provenance log of one arm, relative to the eval root.

    Args:
        harness: The harness name.
        arm_name: The arm name.

    Returns:
        ``run_logs/<harness>/<arm>.jsonl``.
    """
    return PurePosixPath(PROVENANCE_DIRECTORY_NAME, harness, arm_name + PROVENANCE_SUFFIX).as_posix()


def _attempt_account(report_path: Path) -> str | None:
    try:
        report = json.loads(report_path.read_bytes().decode(TEXT_ENCODING))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    all_events = report.get("events") if isinstance(report, dict) else None
    if not isinstance(all_events, list):
        return None
    all_accounts = [
        each_event.get("account")
        for each_event in all_events
        if isinstance(each_event, dict) and each_event.get("type") == ATTEMPT_EVENT_TYPE
    ]
    return all_accounts[-1] if all_accounts and isinstance(all_accounts[-1], str) else None


def account_digest(report_path: Path, is_direct: bool) -> str:
    """Return the account key of one trial.

    Args:
        report_path: The broker report the trial's launch wrote.
        is_direct: Whether the trial ran on the caller's account.

    Returns:
        ``direct``, or the 12-hex-digit key of the last attempt's account.

    Raises:
        TrialItemBlocked: A brokered trial's report holds no attempt account.
    """
    if is_direct:
        return DIRECT_ACCOUNT_KEY
    account_name = _attempt_account(report_path)
    if account_name is None:
        raise TrialItemBlocked(FAILURE_BROKER_ACCOUNT, f"broker report {report_path.name} names no attempt account")
    return hashlib.sha256(account_name.encode(TEXT_ENCODING)).hexdigest()[:ACCOUNT_KEY_LENGTH]


def provenance_fields(
    stamp: TrialStamp,
    all_session_fields: dict[str, object],
    context: RunContext,
    report_path: Path,
    arm: Arm,
) -> dict[str, object]:
    """Return one trial's provenance line in its committed key order.

    Args:
        stamp: The task id, trial id, UTC start and wall-clock seconds.
        all_session_fields: ``terminal_subtype``, ``num_turns``, ``request_count``
            and ``first_request_context_length`` from the reduced stream.
        context: The run's ``claude --version`` text, order seed and account mode.
        report_path: The broker report of the trial's launch.
        arm: The resolved arm that ran the trial.

    Returns:
        The sanitized fields.

    Raises:
        TrialItemBlocked: A brokered trial's report holds no attempt account.
    """
    return {
        "task_id": stamp.task_id,
        "trial_id": stamp.trial_id,
        "started_utc": stamp.started_utc,
        "wall_seconds": stamp.wall_seconds,
        **all_session_fields,
        "claude_version": context.claude_version,
        "platform_system": platform.system(),
        "platform_release": platform.release(),
        "python_version": platform.python_version(),
        "order_seed": context.order_seed,
        "account_digest": account_digest(report_path, context.is_direct),
        "arm_digest": arm_digest(arm),
    }

