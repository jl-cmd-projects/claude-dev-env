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
digits of SHA-256 over ``grade.py``, every file under ``grade_support/``
outside ``tests/`` (the oracle data with it), ``tasks.json``, the
``fixture/`` tree, and the statements of each other eval-root module that
define the names those files import (``grader_source_paths``), read from the
runner's own eval root, so a trial names what graded it, and a runner-only
edit leaves the digest as it was. ``broker_digest`` is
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
from collections.abc import Sequence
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
    FIXTURE_DIRECTORY_NAME,
    GRADER_DIGEST_BYTE_ORDER,
    GRADER_DIGEST_FIELD_SEPARATOR,
    GRADER_DIGEST_LENGTH,
    GRADER_DIGEST_LENGTH_BYTES,
    GRADER_ENTRY_FILE_NAME,
    GRADER_SUPPORT_DIRECTORY_NAME,
    MODULE_NAME_SEPARATOR,
    PACKAGE_INIT_FILE_NAME,
    PACKAGE_ROOT,
    PYTHON_SOURCE_SUFFIX,
    STAR_IMPORT_NAME,
    TASKS_FILE_NAME,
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


def _bound_alias_name(statement: ast.Import | ast.ImportFrom, alias: ast.alias) -> str:
    if alias.asname:
        return alias.asname
    return alias.name if isinstance(statement, ast.ImportFrom) else alias.name.split(MODULE_NAME_SEPARATOR)[0]


def _statement_names(node: ast.AST) -> set[str]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return {node.name}
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return {_bound_alias_name(node, each_alias) for each_alias in node.names}
    if isinstance(node, ast.Name):
        return {node.id} if isinstance(node.ctx, ast.Store) else set()
    if isinstance(node, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
        return set()
    return {each_name for each_child in ast.iter_child_nodes(node) for each_name in _statement_names(each_child)}


def _is_bare_constant(statement: ast.stmt) -> bool:
    return isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant)


@dataclass(frozen=True)
class _ParsedModule:
    module_parts: tuple[str, ...]
    is_package: bool
    all_source_lines: tuple[bytes, ...]
    all_statements: tuple[ast.stmt, ...]
    all_names_by_statement: tuple[frozenset[str], ...]


def _parse_module(code_root: Path, source_path: Path) -> _ParsedModule:
    source_bytes = source_path.read_bytes()
    all_statements = tuple(ast.parse(source_bytes).body)
    relative_parts = source_path.relative_to(code_root).with_suffix("").parts
    is_package = source_path.name == PACKAGE_INIT_FILE_NAME
    return _ParsedModule(
        relative_parts[:-1] if is_package else relative_parts,
        is_package,
        tuple(source_bytes.splitlines(keepends=True)),
        all_statements,
        tuple(frozenset(_statement_names(each_statement)) for each_statement in all_statements),
    )


def _absolute_module_parts(parsed: _ParsedModule, node: ast.ImportFrom) -> list[str]:
    all_module_parts = node.module.split(MODULE_NAME_SEPARATOR) if node.module else []
    if node.level == 0:
        return all_module_parts
    package_parts = list(parsed.module_parts if parsed.is_package else parsed.module_parts[:-1])
    return package_parts[: len(package_parts) - (node.level - 1)] + all_module_parts


def _import_targets(
    code_root: Path, parsed: _ParsedModule, node: ast.Import | ast.ImportFrom, all_alias_names: Sequence[str] | None = None
) -> list[tuple[Path, str | None]]:
    """Return the eval-root files an import reaches, each whole (None) or as one name it reads.

    ::

        import trial_support.platform_seam                  ->  (__init__.py files, None), (platform_seam.py, None)
        from trial_support.platform_seam import remove_tree  ->  (__init__.py files, None), (platform_seam.py, "remove_tree")
        from trial_support import platform_seam              ->  (__init__.py files, None), (platform_seam.py, None)
        from trial_support.platform_seam import *            ->  (__init__.py files, None), (platform_seam.py, None)
        import json                                          ->  []
    """
    all_targets: list[tuple[Path, str | None]] = []
    if isinstance(node, ast.Import):
        for each_alias in node.names:
            all_parts = each_alias.name.split(MODULE_NAME_SEPARATOR)
            all_targets.extend((each_path, None) for each_path in _package_init_files(code_root, all_parts))
            module_path = _module_file(code_root, all_parts)
            if module_path is not None:
                all_targets.append((module_path, None))
        return all_targets
    all_module_parts = _absolute_module_parts(parsed, node)
    if not all_module_parts:
        return all_targets
    all_targets.extend((each_path, None) for each_path in _package_init_files(code_root, all_module_parts))
    module_path = _module_file(code_root, all_module_parts)
    for each_alias in node.names:
        if all_alias_names is not None and _bound_alias_name(node, each_alias) not in all_alias_names:
            continue
        submodule_path = _module_file(code_root, [*all_module_parts, each_alias.name])
        if submodule_path is not None:
            all_targets.append((submodule_path, None))
        elif module_path is not None:
            all_targets.append((module_path, None if each_alias.name == STAR_IMPORT_NAME else each_alias.name))
    return all_targets


def _nested_import_targets(code_root: Path, parsed: _ParsedModule, statement: ast.stmt) -> list[tuple[Path, str | None]]:
    return [
        each_target
        for each_node in ast.walk(statement)
        if isinstance(each_node, (ast.Import, ast.ImportFrom)) and each_node is not statement
        for each_target in _import_targets(code_root, parsed, each_node)
    ]


def _needed_import_text(statement: ast.Import | ast.ImportFrom, all_needed: set[str]) -> bytes:
    """Return an import statement reduced to the names a slice needs, one alias per line.

    ::

        from pkg.settings import (runner_name, grader_name), needing grader_name
            ->  b"from pkg.settings import grader_name\\n"

    So adding or dropping a name the grader never reads in that import leaves
    the digest as it was.
    """
    all_kept_aliases = [
        each_alias for each_alias in statement.names if _bound_alias_name(statement, each_alias) in all_needed
    ]
    all_lines = [
        ast.unparse(
            ast.ImportFrom(module=statement.module, names=[each_alias], level=statement.level)
            if isinstance(statement, ast.ImportFrom)
            else ast.Import(names=[each_alias])
        )
        for each_alias in all_kept_aliases
    ]
    return "".join(each_line + LINE_TERMINATOR for each_line in all_lines).encode(TEXT_ENCODING)


def _read_names(statement: ast.stmt) -> set[str]:
    return {
        each_node.id
        for each_node in ast.walk(statement)
        if isinstance(each_node, ast.Name) and isinstance(each_node.ctx, ast.Load)
    }


@dataclass
class _GraderClosure:
    code_root: Path
    all_parsed: dict[Path, _ParsedModule]
    all_whole: set[Path]
    all_needed_names: dict[Path, set[str]]

    def parsed(self, source_path: Path) -> _ParsedModule:
        """Return one module's parsed statements, parsing it once.

        Args:
            source_path: The module file.

        Returns:
            The module's statements and the names each binds.
        """
        if source_path not in self.all_parsed:
            self.all_parsed[source_path] = _parse_module(self.code_root, source_path)
        return self.all_parsed[source_path]

    def statement_targets(
        self, source_path: Path, statement_index: int, all_alias_names: Sequence[str] | None
    ) -> list[tuple[Path, str | None]]:
        """Return what one kept statement reaches: the module names it reads and the files its imports name.

        Args:
            source_path: The module file.
            statement_index: The statement's index among the module's top-level statements.
            all_alias_names: For a top-level import, the bound names to follow, or None for all.

        Returns:
            Each reached file, whole (None) or with one name it must define.
        """
        parsed = self.parsed(source_path)
        statement = parsed.all_statements[statement_index]
        all_module_names = set().union(*parsed.all_names_by_statement)
        all_targets = [(source_path, each_name) for each_name in _read_names(statement) & all_module_names]
        if isinstance(statement, (ast.Import, ast.ImportFrom)):
            all_targets.extend(_import_targets(self.code_root, parsed, statement, all_alias_names))
        all_targets.extend(_nested_import_targets(self.code_root, parsed, statement))
        return all_targets

    def visit(self, source_path: Path, name: str | None) -> list[tuple[Path, str | None]]:
        """Take one file whole, or one name it defines, into the closure.

        Args:
            source_path: The module file.
            name: The name the grader reads from it, or None for the whole file.

        Returns:
            The further files and names the newly kept statements reach.
        """
        if source_path in self.all_whole:
            return []
        if name is None:
            self.all_whole.add(source_path)
            return [
                each_target
                for each_index in range(len(self.parsed(source_path).all_statements))
                for each_target in self.statement_targets(source_path, each_index, None)
            ]
        return self._visit_name(source_path, name)

    def _visit_name(self, source_path: Path, name: str) -> list[tuple[Path, str | None]]:
        parsed = self.parsed(source_path)
        all_needed = self.all_needed_names.setdefault(source_path, set())
        all_kept_indexes = [] if all_needed else [
            each_index
            for each_index, each_statement in enumerate(parsed.all_statements)
            if not parsed.all_names_by_statement[each_index] and not _is_bare_constant(each_statement)
        ]
        all_targets = [
            each_target for each_index in all_kept_indexes for each_target in self.statement_targets(source_path, each_index, None)
        ]
        if name in all_needed:
            return all_targets
        all_needed.add(name)
        return all_targets + [
            each_target
            for each_index, each_statement_names in enumerate(parsed.all_names_by_statement)
            if name in each_statement_names
            for each_target in self.statement_targets(source_path, each_index, [name])
        ]

    def content(self, source_path: Path) -> bytes:
        """Return the bytes one closure file adds to the digest.

        Args:
            source_path: A file the closure holds.

        Returns:
            The whole file, or, for a file only some names of which are
            read, the statements that define them, each import reduced to
            those names, and any top-level statement that binds no name.
        """
        if source_path in self.all_whole:
            return source_path.read_bytes()
        parsed = self.parsed(source_path)
        all_needed = self.all_needed_names[source_path]
        all_kept: list[bytes] = []
        for each_statement, each_statement_names in zip(parsed.all_statements, parsed.all_names_by_statement):
            is_kept = bool(each_statement_names & all_needed) or (
                not each_statement_names and not _is_bare_constant(each_statement)
            )
            if not is_kept:
                continue
            if isinstance(each_statement, (ast.Import, ast.ImportFrom)):
                all_kept.append(_needed_import_text(each_statement, all_needed))
                continue
            all_decorator_lines = [each_node.lineno for each_node in getattr(each_statement, "decorator_list", ())]
            first_line = min([each_statement.lineno, *all_decorator_lines])
            all_kept.extend(parsed.all_source_lines[first_line - 1 : each_statement.end_lineno])
        return b"".join(all_kept)


def _grader_entry_files(code_root: Path) -> list[Path]:
    support_root = code_root / GRADER_SUPPORT_DIRECTORY_NAME
    return [code_root / GRADER_ENTRY_FILE_NAME] + [
        each_path
        for each_path in support_root.rglob("*")
        if each_path.is_file() and not ALL_GRADER_EXCLUDED_PARTS & set(each_path.relative_to(support_root).parts)
    ]


def _grader_closure(code_root: Path) -> _GraderClosure:
    closure = _GraderClosure(code_root, {}, set(), {})
    all_entry_files = _grader_entry_files(code_root)
    closure.all_whole.update(each_path for each_path in all_entry_files if each_path.suffix != PYTHON_SOURCE_SUFFIX)
    all_pending: list[tuple[Path, str | None]] = [
        (each_path, None) for each_path in all_entry_files if each_path.suffix == PYTHON_SOURCE_SUFFIX
    ]
    while all_pending:
        source_path, name = all_pending.pop()
        all_pending.extend(closure.visit(source_path, name))
    return closure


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
        file under ``code_root`` the grader's import closure reaches, with
        each imported package's ``__init__.py``, such as
        ``token_table_support/strict_json.py`` and
        ``trial_support/platform_seam.py``; sorted by their POSIX path
        relative to ``code_root``. The closure follows each import to the
        names it reads: ``from trial_support.platform_seam import
        remove_tree`` reaches ``remove_tree`` and the names that definition
        reads, so ``grader_digest`` takes only those statements of a module
        outside ``grade_support/``. A new grader module and what it imports
        join the closure with no change here. ``fixture/`` enters
        ``grader_digest`` as its ``fixture_tree_hash``.

    Raises:
        OSError: A source file cannot be read.
        SyntaxError: A source file does not parse.
    """
    closure = _grader_closure(code_root)
    all_paths = {*closure.all_whole, *closure.all_needed_names, code_root / TASKS_FILE_NAME}
    return sorted(all_paths, key=lambda each_path: _relative_name(code_root, each_path))


def _grader_inputs(code_root: Path) -> list[tuple[str, bytes]]:
    closure = _grader_closure(code_root)
    all_inputs = [
        (_relative_name(code_root, each_path), closure.content(each_path))
        for each_path in {*closure.all_whole, *closure.all_needed_names}
    ]
    all_inputs.append((TASKS_FILE_NAME, (code_root / TASKS_FILE_NAME).read_bytes()))
    fixture_hash = fixture_tree_hash(code_root / FIXTURE_DIRECTORY_NAME)
    all_inputs.append((FIXTURE_DIRECTORY_NAME, fixture_hash.encode(TEXT_ENCODING)))
    return sorted(all_inputs)


def grader_digest(code_root: Path = EVAL_ROOT) -> str:
    """Return the digest of what a trial is graded with.

    The inputs are ``grader_source_paths``: each grader file whole, the
    statements of each other eval-root module that define the names the
    grader reads, ``tasks.json``, and the ``fixture_tree_hash`` of
    ``fixture/``. A runner-only edit, such as a constant in
    ``trial_support/config/constants.py`` the grader never reads, leaves the
    digest as it was. Each input adds its relative POSIX name, a zero byte,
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
    hasher = hashlib.sha256()
    for each_name, each_bytes in _grader_inputs(code_root):
        hasher.update(each_name.encode(TEXT_ENCODING))
        hasher.update(GRADER_DIGEST_FIELD_SEPARATOR)
        hasher.update(len(each_bytes).to_bytes(GRADER_DIGEST_LENGTH_BYTES, GRADER_DIGEST_BYTE_ORDER))
        hasher.update(each_bytes)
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

