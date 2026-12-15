"""Build the sanitized provenance line committed beside each trial.

One line per committed trial in ``run_logs/<harness>/<arm>.jsonl``::

    {"task_id": "t-a", "trial_id": "t1", "started_utc": "2026-12-05T14:03:09Z",
     "wall_seconds": 81.2, "terminal_subtype": "success", "num_turns": 9,
     "request_count": 9, "first_request_context_length": 21934,
     "claude_version": "2.5.0 (Claude Code)", "platform_system": "Linux",
     "platform_release": "6.8.0", "python_version": "3.13.1",
     "order_seed": 20261205, "account_digest": "direct", "arm_digest": "53ab9be6d6aa",
     "grader_digest": "9f1c2e0b7a44", "runner_digest": "4b0e19a2c7d3", "broker_digest": "direct",
     "source_commit": "7b698b4a732811c913f8c4c17c4059ba86578ac6"}

``runner_digest`` is ``runner_digest()``: the runner code that launched,
measured, scheduled and committed the trial, ``run_trials.py`` with its
imports and the session and launch modules it loads from beside the eval root.

``source_commit`` is the 40-hex-digit HEAD of the checkout the run started
from (``trial_support.checkout.clean_checkout_commit``), present when the run
read it, as the command line always does; a run whose ``RunContext`` holds no
commit writes no such key.

``account_digest`` is the first 12 hex digits of SHA-256 over the account name of
the broker report's last ``attempt`` event, or ``direct``. A brokered trial
whose report names no account is discarded, so the key is never null. The line holds no
stream content, no absolute path, no host name, no account name and no email.

``arm_digest`` is ``trial_support.treatments.arm_digest`` of the resolved arm
that ran the trial. ``grader_digest`` is ``grader_digest()``: the first 12 hex
digits of SHA-256 over the whole bytes of ``grade.py``, every file under
``grade_support/`` outside ``tests/`` (the oracle data with it),
``tasks.json``, every other eval-root module those files' imports load
(``grader_source_paths``), and the ``fixture/`` tree, read from the
runner's own eval root, so a trial names what graded it, and an edit to a
file the grader never loads leaves the digest as it was. ``broker_digest`` is
``broker_digest()`` for a brokered trial: the first 12 hex digits of SHA-256
over the account broker's source files in this checkout
(``ALL_BROKER_DIGEST_PATHS``, the import closure of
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
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from token_table_support.config.constants import (
    LINE_TERMINATOR,
    PROVENANCE_DIRECTORY_NAME,
    PROVENANCE_SUFFIX,
    TEXT_ENCODING,
)
from token_table_support.strict_json import decode_strict_json
from trial_support.config.broker_source_constants import ALL_BROKER_DIGEST_PATHS
from trial_support.config.constants import (
    ACCOUNT_KEY_LENGTH,
    ALL_GRADER_EXCLUDED_PARTS,
    ATTEMPT_EVENT_TYPE,
    BROKER_DIGEST_LENGTH,
    DIRECT_ACCOUNT_KEY,
    EVAL_ROOT,
    FAILURE_ACCOUNT_MISMATCH,
    FAILURE_BROKER_ACCOUNT,
    FIXTURE_DIRECTORY_NAME,
    GRADER_DIGEST_BYTE_ORDER,
    GRADER_DIGEST_FIELD_SEPARATOR,
    GRADER_DIGEST_LENGTH,
    GRADER_DIGEST_LENGTH_BYTES,
    GRADER_ENTRY_FILE_NAME,
    GRADER_SUPPORT_DIRECTORY_NAME,
    LAUNCH_SUPPORT_ROOT,
    MODULE_NAME_SEPARATOR,
    PACKAGE_INIT_FILE_NAME,
    PACKAGE_ROOT,
    PYTHON_SOURCE_SUFFIX,
    SESSION_SUPPORT_ROOT,
    STAR_IMPORT_NAME,
    TASKS_FILE_NAME,
)
from trial_support.config.run_guard_constants import (
    ALL_RULES_LAUNCH_MODULE_PATHS,
    RUNNER_DIGEST_KEY,
    RUNNER_DIGEST_LENGTH,
    RUNNER_ENTRY_PATH,
    SESSION_ENTRY_PATH,
    SOURCE_COMMIT_KEY,
)
from trial_support.definitions import Arm, TrialItemBlocked
from trial_support.fixture_tree import fixture_tree_hash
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
    source_commit: str | None = None
    runner_digest: str | None = None
    grader_digest: str | None = None
    user_config_digest: str | None = None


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
        TrialItemBlocked: A brokered trial's report holds no attempt account,
            or names one that is not valid Unicode, such as a lone surrogate
            escape, so the report is malformed and the trial is refused.
    """
    if is_direct:
        return DIRECT_ACCOUNT_KEY
    account_name = _attempt_account(report_path)
    if account_name is None:
        raise TrialItemBlocked(FAILURE_BROKER_ACCOUNT, f"broker report {report_path.name} names no attempt account")
    try:
        account_bytes = account_name.encode(TEXT_ENCODING)
    except UnicodeEncodeError as error:
        raise TrialItemBlocked(
            FAILURE_BROKER_ACCOUNT, f"broker report {report_path.name} names an attempt account that is not valid Unicode"
        ) from error
    return hashlib.sha256(account_bytes).hexdigest()[:ACCOUNT_KEY_LENGTH]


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


def _package_init_files(code_root: Path, all_parts: Sequence[str]) -> list[Path]:
    all_candidates = [
        code_root.joinpath(*all_parts[:each_length], PACKAGE_INIT_FILE_NAME) for each_length in range(1, len(all_parts) + 1)
    ]
    return [each_path for each_path in all_candidates if each_path.is_file()]


def _module_file(code_root: Path, all_parts: Sequence[str]) -> Path | None:
    module_path = code_root.joinpath(*all_parts[:-1], all_parts[-1] + PYTHON_SOURCE_SUFFIX)
    if module_path.is_file():
        return module_path
    package_path = code_root.joinpath(*all_parts, PACKAGE_INIT_FILE_NAME)
    return package_path if package_path.is_file() else None


def _package_parts(code_root: Path, source_path: Path) -> list[str]:
    return list(source_path.relative_to(code_root).parts[:-1])


def _from_module_parts(code_root: Path, source_path: Path, node: ast.ImportFrom) -> list[str]:
    all_module_parts = node.module.split(MODULE_NAME_SEPARATOR) if node.module else []
    if node.level == 0:
        return all_module_parts
    package_parts = _package_parts(code_root, source_path)
    return package_parts[: len(package_parts) - (node.level - 1)] + all_module_parts


def _import_targets(code_root: Path, source_path: Path, node: ast.Import | ast.ImportFrom) -> list[Path]:
    """Return the eval-root files one import statement loads.

    ::

        import trial_support.platform_seam                  ->  __init__.py files, platform_seam.py
        from trial_support.platform_seam import remove_tree  ->  __init__.py files, platform_seam.py
        from trial_support import platform_seam              ->  __init__.py files, platform_seam.py
        import json                                          ->  []
    """
    if isinstance(node, ast.Import):
        all_targets: list[Path] = []
        for each_alias in node.names:
            all_parts = each_alias.name.split(MODULE_NAME_SEPARATOR)
            all_targets.extend(_package_init_files(code_root, all_parts))
            module_path = _module_file(code_root, all_parts)
            all_targets.extend([module_path] if module_path is not None else [])
        return all_targets
    all_module_parts = _from_module_parts(code_root, source_path, node)
    if not all_module_parts:
        return []
    all_targets = _package_init_files(code_root, all_module_parts)
    module_path = _module_file(code_root, all_module_parts)
    all_targets.extend([module_path] if module_path is not None else [])
    for each_alias in node.names:
        if each_alias.name == STAR_IMPORT_NAME:
            continue
        submodule_path = _module_file(code_root, [*all_module_parts, each_alias.name])
        all_targets.extend([submodule_path] if submodule_path is not None else [])
    return all_targets


def _grader_entry_files(code_root: Path) -> list[Path]:
    support_root = code_root / GRADER_SUPPORT_DIRECTORY_NAME
    return [code_root / GRADER_ENTRY_FILE_NAME] + [
        each_path
        for each_path in support_root.rglob("*")
        if each_path.is_file() and not ALL_GRADER_EXCLUDED_PARTS & set(each_path.relative_to(support_root).parts)
    ]


def _file_import_targets(code_root: Path, source_path: Path) -> set[Path]:
    return {
        each_target
        for each_node in ast.walk(ast.parse(source_path.read_bytes(), filename=str(source_path)))
        if isinstance(each_node, (ast.Import, ast.ImportFrom))
        for each_target in _import_targets(code_root, source_path, each_node)
    }


def import_closure(code_root: Path, all_entry_paths: Sequence[Path]) -> set[Path]:
    """Return the entry files and every eval-root file their imports load, followed transitively.

    Args:
        code_root: The eval root the imports resolve against.
        all_entry_paths: The files to start from.

    Returns:
        The entry files, every ``.py`` file under ``code_root`` an import
        statement in them or in a file they reach loads, and each imported
        package's ``__init__.py``.

    Raises:
        OSError: A source file cannot be read.
        SyntaxError: A source file does not parse.
    """
    all_closure = set(all_entry_paths)
    all_pending = [each_path for each_path in all_closure if each_path.suffix == PYTHON_SOURCE_SUFFIX]
    while all_pending:
        all_new_targets = _file_import_targets(code_root, all_pending.pop()) - all_closure
        all_closure |= all_new_targets
        all_pending.extend(all_new_targets)
    return all_closure


def _grader_closure(code_root: Path) -> set[Path]:
    return import_closure(code_root, _grader_entry_files(code_root))


def _relative_name(code_root: Path, source_path: Path) -> str:
    return source_path.relative_to(code_root).as_posix()


def grader_source_paths(code_root: Path = EVAL_ROOT) -> list[Path]:
    """Return the files whose content decides a trial's grade, in digest order.

    Args:
        code_root: The eval root holding ``grade.py``, ``grade_support/``,
            ``tasks.json`` and ``fixture/``.

    Returns:
        ``grade.py``; every file under ``grade_support/`` outside ``tests/``
        and ``__pycache__``, which takes in the oracle data under
        ``grade_support/oracle_data/``; ``tasks.json``; and every ``.py``
        file under ``code_root`` that an import statement anywhere in those
        files, or in a file they reach, loads, with each imported package's
        ``__init__.py``, such as ``token_table_support/strict_json.py``,
        ``trial_support/platform_seam.py`` and the
        ``trial_support/config/constants.py`` it imports; sorted by their
        POSIX path relative to ``code_root``. Each file is taken whole, so a
        statement that changes what the grader reads as a side effect is in
        the digest wherever it sits in the file. A new grader module and what
        it imports join the closure with no change here. ``fixture/`` enters
        ``grader_digest`` as its ``fixture_tree_hash``.

    Raises:
        OSError: A source file cannot be read.
        SyntaxError: A source file does not parse.
    """
    all_paths = {*_grader_closure(code_root), code_root / TASKS_FILE_NAME}
    return sorted(all_paths, key=lambda each_path: _relative_name(code_root, each_path))


def _grader_inputs(code_root: Path) -> list[tuple[str, bytes]]:
    all_inputs = [
        (_relative_name(code_root, each_path), each_path.read_bytes()) for each_path in grader_source_paths(code_root)
    ]
    fixture_hash = fixture_tree_hash(code_root / FIXTURE_DIRECTORY_NAME)
    all_inputs.append((FIXTURE_DIRECTORY_NAME, fixture_hash.encode(TEXT_ENCODING)))
    return sorted(all_inputs)


def framed_sha256(all_named_inputs: Iterable[tuple[str, bytes]]) -> str:
    """Return the SHA-256 of named byte inputs, framed so no two input sets share a stream.

    Each input adds its name as UTF-8, a zero byte, its byte length as 8
    big-endian bytes, then its bytes, in the order given.

    Args:
        all_named_inputs: ``(name, bytes)`` pairs.

    Returns:
        The 64 hex digits of the digest.
    """
    hasher = hashlib.sha256()
    for each_name, each_bytes in all_named_inputs:
        hasher.update(each_name.encode(TEXT_ENCODING))
        hasher.update(GRADER_DIGEST_FIELD_SEPARATOR)
        hasher.update(len(each_bytes).to_bytes(GRADER_DIGEST_LENGTH_BYTES, GRADER_DIGEST_BYTE_ORDER))
        hasher.update(each_bytes)
    return hasher.hexdigest()


def grader_digest(code_root: Path = EVAL_ROOT) -> str:
    """Return the digest of what a trial is graded with.

    The inputs are ``grader_source_paths``, each file's whole bytes:
    ``grade.py``, ``grade_support/``, ``tasks.json``, and every eval-root
    module the grader's imports load; then the ``fixture_tree_hash`` of
    ``fixture/``. Any byte change in one of those files changes the digest,
    a runner constant in ``trial_support/config/constants.py`` among them,
    since the grader imports that module. An edit to a file the grader's
    imports never load, such as ``run_trials.py``, ``trial_support/trial.py``
    or a test, leaves the digest as it was. Each input adds its relative POSIX name, a zero byte,
    its byte length as 8 big-endian bytes, then its bytes, so no two input
    sets share a stream.

    Args:
        code_root: The eval root holding ``grade.py``, ``grade_support/``,
            ``tasks.json`` and ``fixture/``.

    Returns:
        The first 12 hex digits of SHA-256 over every grader input.

    Raises:
        OSError: A grader file cannot be read.
        TrialRunFatal: ``fixture/`` is missing or holds a symbolic link.
    """
    return framed_sha256(_grader_inputs(code_root))[:GRADER_DIGEST_LENGTH]


def _labeled_closure(label_root: Path, code_root: Path, all_entry_paths: Sequence[Path]) -> list[tuple[str, bytes]]:
    return [
        (each_path.relative_to(label_root).as_posix(), each_path.read_bytes())
        for each_path in import_closure(code_root, all_entry_paths)
    ]


def runner_digest(code_root: Path = EVAL_ROOT, all_extra_entries: Sequence[str] = ()) -> str:
    """Return the digest of the runner code: what launches, measures, schedules and commits a trial.

    Each file is named relative to the folder holding the eval root::

        token-reduction/run_trials.py                       and every eval-root file it imports:
                                                            launcher, extract_usage, reconcile,
                                                            order, trial, manifest and the rest
        features-start-with-an-eval/session_eval_support/session.py   loaded with importlib
        rules-index/rules_eval_support/launch.py           loaded with importlib
        rules-index/rules_eval_support/config/constants.py loaded with importlib

    The grader enters ``grader_digest`` instead; the runner loads it with
    ``importlib`` only when it grades. ``run_trials.py`` loads
    ``trial_support/suite_cli.py`` with ``importlib`` too, so a suite run
    passes it as an extra entry and a Claude Code digest leaves the suite code out.

    Args:
        code_root: The eval root holding ``trial_support/``.
        all_extra_entries: More entry files, relative to ``code_root``, whose closures join the runner's.

    Returns:
        The first 12 hex digits of the digest.

    Raises:
        OSError: A source file cannot be read.
        SyntaxError: A source file does not parse.
    """
    label_root = code_root.parent
    session_root = label_root / SESSION_SUPPORT_ROOT.name
    rules_root = label_root / LAUNCH_SUPPORT_ROOT.name
    all_inputs = [
        *_labeled_closure(
            label_root,
            code_root,
            [code_root / RUNNER_ENTRY_PATH, *(code_root / each for each in all_extra_entries)],
        ),
        *_labeled_closure(label_root, session_root, [session_root / SESSION_ENTRY_PATH]),
        *_labeled_closure(label_root, rules_root, [rules_root / each for each in ALL_RULES_LAUNCH_MODULE_PATHS]),
    ]
    return framed_sha256(sorted(all_inputs))[:RUNNER_DIGEST_LENGTH]


def broker_digest(package_root: Path = PACKAGE_ROOT) -> str:
    """Return the digest of the account broker code this checkout launches.

    Each file of ``ALL_BROKER_DIGEST_PATHS`` adds its relative POSIX path, a
    zero byte, its byte length as 8 big-endian bytes, then its bytes
    (``framed_sha256``), as ``grader_digest`` does.

    Args:
        package_root: The ``packages/claude-dev-env`` folder of the checkout.

    Returns:
        The first 12 hex digits of SHA-256 over the broker's source files.

    Raises:
        OSError: A broker source file cannot be read.
    """
    all_inputs = [(each_relative, (package_root / each_relative).read_bytes()) for each_relative in ALL_BROKER_DIGEST_PATHS]
    return framed_sha256(all_inputs)[:BROKER_DIGEST_LENGTH]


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
        context: The run's ``claude --version`` text, order seed, account
            mode, source commit and run-start runner and grader digests; the
            line gains ``source_commit`` when the context holds one, and takes
            ``runner_digest`` and ``grader_digest`` from it, or from the files
            on disk when it holds none.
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
        **({"user_config_digest": context.user_config_digest} if context.user_config_digest is not None else {}),
        "platform_system": platform.system(),
        "platform_release": platform.release(),
        "python_version": platform.python_version(),
        "order_seed": context.order_seed,
        "account_digest": account_digest(report_path, context.is_direct),
        "arm_digest": arm_digest(arm),
        "grader_digest": context.grader_digest or grader_digest(),
        RUNNER_DIGEST_KEY: context.runner_digest or runner_digest(),
        "broker_digest": DIRECT_ACCOUNT_KEY if context.is_direct else broker_digest(),
        **({SOURCE_COMMIT_KEY: context.source_commit} if context.source_commit is not None else {}),
    }

