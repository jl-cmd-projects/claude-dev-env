"""Build the sanitized provenance line committed beside each trial.

One line per committed trial in ``run_logs/<harness>/<arm>.jsonl``::

    {"task_id": "t-a", "trial_id": "t1", "started_utc": "2026-12-05T14:03:09Z",
     "wall_seconds": 81.2, "terminal_subtype": "success", "num_turns": 9,
     "request_count": 9, "first_request_context_length": 21934,
     "claude_version": "2.5.0 (Claude Code)", "platform_system": "Linux",
     "platform_release": "6.8.0", "python_version": "3.13.1",
     "order_seed": 20261205, "account_digest": "direct", "arm_digest": "53ab9be6d6aa",
     "grader_digest": "9f1c2e0b7a44", "broker_digest": "direct"}

``account_digest`` is the first 12 hex digits of SHA-256 over the account name of
the broker report's last ``attempt`` event, or ``direct``. A brokered trial
whose report names no account is discarded, so the key is never null. The line holds no
stream content, no absolute path, no host name, no account name and no email.

``arm_digest`` is ``trial_support.treatments.arm_digest`` of the resolved arm
that ran the trial. ``grader_digest`` is ``grader_digest()``: the first 12 hex
digits of SHA-256 over ``grade.py``, every ``.py`` file under
``grade_support/`` outside ``tests/``, and every eval-root module those
files import (``grader_source_paths``), read from the runner's own eval
root, so a trial names the grader code that graded it. ``broker_digest`` is
``broker_digest()`` for a brokered trial: the first 12 hex digits of SHA-256
over the account broker's source files in this checkout
(``ALL_BROKER_SOURCE_PATHS``, the import closure of
``packages/claude-dev-env/scripts/account_broker.py``), the copy the runner
launches; a direct trial records ``direct``. Lines committed before
a key existed lack it; ``manifest`` replacing a killed attempt's line
keys on ``task_id`` and ``trial_id`` and accepts every form, and
``token_table_support.provenance_log`` counts a missing ``grader_digest`` as
``unrecorded``.
"""

from __future__ import annotations

import ast
import hashlib
import json
import platform
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from token_table_support.config.constants import (
    LINE_TERMINATOR,
    PROVENANCE_DIRECTORY_NAME,
    PROVENANCE_SUFFIX,
    TEXT_ENCODING,
)
from token_table_support.strict_json import decode_strict_json
from trial_support.config.constants import (
    ACCOUNT_KEY_LENGTH,
    ALL_BROKER_SOURCE_PATHS,
    ALL_GRADER_EXCLUDED_PARTS,
    ATTEMPT_EVENT_TYPE,
    BROKER_DIGEST_LENGTH,
    DIRECT_ACCOUNT_KEY,
    EVAL_ROOT,
    FAILURE_ACCOUNT_MISMATCH,
    FAILURE_BROKER_ACCOUNT,
    GRADER_DIGEST_BYTE_ORDER,
    GRADER_DIGEST_FIELD_SEPARATOR,
    GRADER_DIGEST_LENGTH,
    GRADER_DIGEST_LENGTH_BYTES,
    GRADER_ENTRY_FILE_NAME,
    GRADER_SOURCE_PATTERN,
    GRADER_SUPPORT_DIRECTORY_NAME,
    MODULE_NAME_SEPARATOR,
    PACKAGE_INIT_FILE_NAME,
    PACKAGE_ROOT,
    PYTHON_SOURCE_SUFFIX,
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
    pinned_account_digest: str | None = None


def provenance_relative_path(harness: str, arm_name: str) -> str:
    """Return the committed provenance log of one arm, relative to the eval root.

    Args:
        harness: The harness name.
        arm_name: The arm name.

    Returns:
        ``run_logs/<harness>/<arm>.jsonl``.
    """
    return PurePosixPath(PROVENANCE_DIRECTORY_NAME, harness, arm_name + PROVENANCE_SUFFIX).as_posix()


def read_broker_report(report_path: Path) -> dict[str, object]:
    """Read a broker report, or return an empty mapping when it is missing or unreadable.

    Args:
        report_path: The report the trial's launch wrote.

    Returns:
        The decoded JSON object, or ``{}`` when the file is missing, is not
        UTF-8, is not JSON, nests too deep to decode, or holds no object.
    """
    try:
        report = json.loads(report_path.read_bytes().decode(TEXT_ENCODING))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return {}
    return report if isinstance(report, dict) else {}


def report_text(all_report_fields: dict[str, object], key: str) -> str | None:
    """Return one report value when it is text, so a malformed value reads as absent.

    ::

        {"wait_cause": "no_room"}       -> "no_room"
        {"wait_cause": ["no_room"]}     -> None
        {}                              -> None

    Args:
        all_report_fields: A decoded broker report, or one mapping inside it.
        key: The key to read.

    Returns:
        The value, or None when it is missing or not a string.
    """
    report_entry = all_report_fields.get(key)
    return report_entry if isinstance(report_entry, str) else None


def report_mapping(all_report_fields: dict[str, object], key: str) -> dict[str, object]:
    """Return one report value when it is a JSON object, or an empty mapping.

    Args:
        all_report_fields: A decoded broker report, or one mapping inside it.
        key: The key to read, such as ``final_decision``.

    Returns:
        The mapping, or ``{}`` when it is missing or not an object.
    """
    report_entry = all_report_fields.get(key)
    return report_entry if isinstance(report_entry, dict) else {}


def last_attempt_event(all_report_fields: dict[str, object]) -> dict[str, object]:
    """Return the report's last ``attempt`` event, or an empty mapping.

    Args:
        all_report_fields: A decoded broker report.

    Returns:
        The event, or ``{}`` when the report holds none.
    """
    all_events = all_report_fields.get("events")
    if not isinstance(all_events, list):
        return {}
    all_attempts = [
        each_event
        for each_event in all_events
        if isinstance(each_event, dict) and each_event.get("type") == ATTEMPT_EVENT_TYPE
    ]
    return all_attempts[-1] if all_attempts else {}


def _attempt_account(report_path: Path) -> str | None:
    account_name = last_attempt_event(read_broker_report(report_path)).get("account")
    return account_name if isinstance(account_name, str) else None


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


def established_account_digests(eval_root: Path, arm: Arm, task_id: str, trial_id: str) -> frozenset[str]:
    """Return the account digests the arm's other committed trials ran on.

    Args:
        eval_root: The eval root holding ``run_logs/``.
        arm: The arm being run.
        task_id: The trial's task, whose own line is left out.
        trial_id: The trial's id, whose own line is left out.

    Returns:
        The ``account_digest`` of every line of ``run_logs/<harness>/<arm>.jsonl``
        but the trial's own; empty when the log is missing.

    Raises:
        OSError: The log exists and cannot be read.
    """
    log_path = eval_root / provenance_relative_path(arm.harness, arm.arm)
    if not log_path.is_file():
        return frozenset()
    all_digests: set[str] = set()
    for each_line in log_path.read_bytes().decode(TEXT_ENCODING).split(LINE_TERMINATOR):
        if not each_line:
            continue
        try:
            decoded_line = decode_strict_json(each_line)
        except ValueError:
            continue
        if not isinstance(decoded_line, dict) or (decoded_line.get("task_id"), decoded_line.get("trial_id")) == (task_id, trial_id):
            continue
        if isinstance(decoded_line.get("account_digest"), str):
            all_digests.add(decoded_line["account_digest"])
    return frozenset(all_digests)


def require_expected_account(
    trial_account: str, pinned_account_digest: str | None, all_established: frozenset[str]
) -> None:
    """Refuse a trial that ran on an account other than the pinned one or the arm's established one.

    Args:
        trial_account: The trial's ``account_digest``.
        pinned_account_digest: The ``--account-digest`` the run passed, or None.
        all_established: ``established_account_digests`` of the arm.

    Raises:
        TrialItemBlocked: ``account-mismatch``: the trial's account differs
            from the pinned digest, from the one digest the arm's other trials
            share, or the arm's other trials already name two accounts.
    """
    if pinned_account_digest is not None and trial_account != pinned_account_digest:
        raise TrialItemBlocked(
            FAILURE_ACCOUNT_MISMATCH,
            f"trial ran on account {trial_account}, the run is pinned to {pinned_account_digest}; nothing written",
        )
    if len(all_established) > 1:
        raise TrialItemBlocked(
            FAILURE_ACCOUNT_MISMATCH,
            f"the arm's trials already name accounts {sorted(all_established)}; recollect the odd ones first;"
            " nothing written",
        )
    if all_established and trial_account not in all_established:
        raise TrialItemBlocked(
            FAILURE_ACCOUNT_MISMATCH,
            f"trial ran on account {trial_account}, the arm's trials ran on {min(all_established)};"
            " rerun with --account-digest; nothing written",
        )


def _module_files(code_root: Path, module_name: str) -> list[Path]:
    all_parts = module_name.split(MODULE_NAME_SEPARATOR)
    all_candidates = [
        code_root.joinpath(*all_parts[:each_length], PACKAGE_INIT_FILE_NAME) for each_length in range(1, len(all_parts) + 1)
    ]
    all_candidates.append(code_root.joinpath(*all_parts[:-1], all_parts[-1] + PYTHON_SOURCE_SUFFIX))
    return [each_path for each_path in all_candidates if each_path.is_file()]


def _imported_module_names(source_path: Path) -> set[str]:
    all_names: set[str] = set()
    for each_node in ast.walk(ast.parse(source_path.read_bytes())):
        if isinstance(each_node, ast.Import):
            all_names.update(each_alias.name for each_alias in each_node.names)
        elif isinstance(each_node, ast.ImportFrom) and each_node.level == 0 and each_node.module:
            all_names.add(each_node.module)
            all_names.update(
                f"{each_node.module}{MODULE_NAME_SEPARATOR}{each_alias.name}" for each_alias in each_node.names
            )
    return all_names


def grader_source_paths(code_root: Path = EVAL_ROOT) -> list[Path]:
    """Return the grader's source files in digest order.

    Args:
        code_root: The eval root holding ``grade.py`` and ``grade_support/``.

    Returns:
        ``grade.py``, each ``.py`` file under ``grade_support/`` outside
        ``tests/`` and ``__pycache__``, and every ``.py`` file under
        ``code_root`` those files import, directly or through each other, with
        each imported package's ``__init__.py``, such as
        ``token_table_support/strict_json.py`` and
        ``trial_support/platform_seam.py``; sorted by their POSIX path
        relative to ``code_root``.

    Raises:
        OSError: A source file cannot be read.
        SyntaxError: A source file does not parse.
    """
    support_root = code_root / GRADER_SUPPORT_DIRECTORY_NAME
    all_pending = [code_root / GRADER_ENTRY_FILE_NAME] + [
        each_path
        for each_path in support_root.rglob(GRADER_SOURCE_PATTERN)
        if each_path.is_file() and not ALL_GRADER_EXCLUDED_PARTS & set(each_path.relative_to(support_root).parts)
    ]
    all_found: set[Path] = set()
    while all_pending:
        source_path = all_pending.pop()
        if source_path in all_found:
            continue
        all_found.add(source_path)
        for each_module_name in _imported_module_names(source_path):
            all_pending.extend(_module_files(code_root, each_module_name))
    return sorted(all_found, key=lambda each_path: each_path.relative_to(code_root).as_posix())


def grader_digest(code_root: Path = EVAL_ROOT) -> str:
    """Return the digest of the grader code a trial is graded with.

    Each file adds its relative POSIX path, a zero byte, its byte length as
    8 big-endian bytes, then its bytes, so no two file sets share a stream.

    Args:
        code_root: The eval root holding ``grade.py`` and ``grade_support/``.

    Returns:
        The first 12 hex digits of SHA-256 over every file of ``grader_source_paths``.

    Raises:
        OSError: A grader file cannot be read.
    """
    hasher = hashlib.sha256()
    for each_path in grader_source_paths(code_root):
        file_bytes = each_path.read_bytes()
        hasher.update(each_path.relative_to(code_root).as_posix().encode(TEXT_ENCODING))
        hasher.update(GRADER_DIGEST_FIELD_SEPARATOR)
        hasher.update(len(file_bytes).to_bytes(GRADER_DIGEST_LENGTH_BYTES, GRADER_DIGEST_BYTE_ORDER))
        hasher.update(file_bytes)
    return hasher.hexdigest()[:GRADER_DIGEST_LENGTH]


def broker_digest(package_root: Path = PACKAGE_ROOT) -> str:
    """Return the digest of the account broker code this checkout launches.

    Each file of ``ALL_BROKER_SOURCE_PATHS`` adds its relative POSIX path, a
    zero byte, its byte length as 8 big-endian bytes, then its bytes, as
    ``grader_digest`` does.

    Args:
        package_root: The ``packages/claude-dev-env`` folder of the checkout.

    Returns:
        The first 12 hex digits of SHA-256 over the broker's source files.

    Raises:
        OSError: A broker source file cannot be read.
    """
    hasher = hashlib.sha256()
    for each_relative in ALL_BROKER_SOURCE_PATHS:
        file_bytes = (package_root / each_relative).read_bytes()
        hasher.update(each_relative.encode(TEXT_ENCODING))
        hasher.update(GRADER_DIGEST_FIELD_SEPARATOR)
        hasher.update(len(file_bytes).to_bytes(GRADER_DIGEST_LENGTH_BYTES, GRADER_DIGEST_BYTE_ORDER))
        hasher.update(file_bytes)
    return hasher.hexdigest()[:BROKER_DIGEST_LENGTH]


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
        "grader_digest": grader_digest(),
        "broker_digest": DIRECT_ACCOUNT_KEY if context.is_direct else broker_digest(),
    }

