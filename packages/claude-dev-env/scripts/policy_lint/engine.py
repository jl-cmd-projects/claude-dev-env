from __future__ import annotations

import multiprocessing
import os
import sys
from collections.abc import Callable, Iterable, Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from functools import partial
from pathlib import Path, PurePosixPath

from . import adapters
from .config.constants import (
    ALL_FORK_START_METHODS_BY_PLATFORM,
    ARCHIVED_AUDIT_RUBRICS_DIRECTORY_NAME,
    ARCHIVED_HOOKS_DIRECTORY_NAME,
    ARCHIVED_SKILLS_DIRECTORY_NAME,
    PYTHON_SUFFIX,
)
from .model import (
    ChangeSetRule,
    Diagnostic,
    Document,
    DocumentRule,
    DocumentSet,
    LintReport,
    LintRequest,
    RepositoryRule,
    Rule,
    SelectionKind,
)
from .registry import default_registry, selected_rules
from .selection import select_documents

_all_forked_checks: list[tuple[str, Document | None, Callable[[], Iterable[Diagnostic]]]] = []
_ALL_RULE_FAULTS = (
    AttributeError, ImportError, KeyError, OSError, RuntimeError,
    SyntaxError, TypeError, UnicodeError, ValueError,
)


def _has_multiple_python_documents(document_set: DocumentSet) -> bool:
    return (
        sum(
            1
            for each_document in document_set.documents
            if each_document.path.suffix.lower() == PYTHON_SUFFIX
        )
        > 1
    )


@contextmanager
def _batch_rule_scope(
    all_rules: tuple[Rule, ...],
    document_set: DocumentSet,
) -> Iterator[None]:
    if not _has_multiple_python_documents(document_set):
        yield
        return
    all_rule_ids = {each_rule.rule_id for each_rule in all_rules}
    with ExitStack() as scope_stack:
        if "validators" in all_rule_ids:
            adapters._hooks_module("validators.run_all_validators")
        if "code-rules" in all_rule_ids:
            adapters._hooks_module("blocking.code_rules_enforcer")
            duplicate_module = adapters._hooks_module("blocking.code_rules_duplicate_body")
            paired_module = adapters._hooks_module("blocking.code_rules_paired_test")
            scope_stack.enter_context(duplicate_module.batch_sibling_signatures_scope())
            scope_stack.enter_context(paired_module.batch_paired_test_scope())
        yield


def lint(
    request: LintRequest,
    all_registry: Sequence[Rule] | None = None,
) -> LintReport:
    """Run the selected rules on one source selection.

    Repository and diff selections check active code. File and editor
    selections include archived skills, archived hooks, and archived
    audit rubrics.

    Args:
        request: Repository root, source, and rule sets.
        all_registry: Optional registry replacement.

    Returns:
        A report of diagnostics and rule execution state.
    """
    document_set = _runtime_document_set(select_documents(request))
    candidate_rules = (
        tuple(all_registry) if all_registry is not None else default_registry()
    )
    selected = selected_rules(candidate_rules, request.rule_sets)
    with _batch_rule_scope(selected, document_set):
        all_diagnostics, executed, failed, skipped = _run_rules_on_every_core(
            selected, document_set
        )
    return LintReport(
        1,
        tuple(sorted(all_diagnostics, key=_diagnostic_sort_key)),
        tuple(each_document.path for each_document in document_set.documents),
        executed,
        failed,
        skipped,
    )


def _changed_files_request(
    repository_root: Path,
    all_paths: Sequence[Path | str] | None,
    base_revision: str | None,
    is_staged: bool,
    all_rule_sets: frozenset[str],
) -> LintRequest:
    if base_revision is not None and is_staged:
        raise ValueError("Choose either base_revision or is_staged, not both")
    all_resolved_paths = (
        None if all_paths is None else tuple(Path(each_path) for each_path in all_paths)
    )
    if base_revision is not None:
        return LintRequest.base(
            repository_root, base_revision, all_rule_sets, all_resolved_paths
        )
    if is_staged:
        return LintRequest.staged(repository_root, all_rule_sets, all_resolved_paths)
    if all_resolved_paths is not None:
        return LintRequest.files(repository_root, all_resolved_paths, all_rule_sets)
    raise ValueError("Provide all_paths, base_revision, or is_staged=True")


def lint_changed_files(
    repository_root: Path,
    all_paths: Sequence[Path | str] | None = None,
    *,
    base_revision: str | None = None,
    is_staged: bool = False,
    all_rule_sets: frozenset[str] = frozenset({"changed"}),
    all_registry: Sequence[Rule] | None = None,
) -> LintReport:
    """Run the policy linter on one set of changed files.

    ::

        lint_changed_files(repo, base_revision="origin/main")
        lint_changed_files(repo, ["src/a.py", "src/b.py"], base_revision="origin/main")
        lint_changed_files(repo, is_staged=True)
        lint_changed_files(repo, ["src/a.py"])

    Args:
        repository_root: Repository root containing the files.
        all_paths: Optional file paths to check. With ``base_revision`` or
            ``is_staged``, limits the diff to those paths. Without either,
            checks those worktree files directly.
        base_revision: Revision compared against the worktree through its
            merge base with HEAD.
        is_staged: Whether to lint staged index changes against HEAD.
        all_rule_sets: Rule sets requested by the caller.
        all_registry: Optional registry replacement.

    Returns:
        A report of diagnostics and rule execution state.

    Raises:
        ValueError: If both ``base_revision`` and ``is_staged`` are set, or if
            no source is named.
    """
    request = _changed_files_request(
        repository_root, all_paths, base_revision, is_staged, all_rule_sets
    )
    return lint(request, all_registry=all_registry)


def _is_runtime_path(path: PurePosixPath) -> bool:
    return (
        path.parts[0] != ARCHIVED_SKILLS_DIRECTORY_NAME
        and ARCHIVED_HOOKS_DIRECTORY_NAME not in path.parts
        and ARCHIVED_AUDIT_RUBRICS_DIRECTORY_NAME not in path.parts
    )


def _runtime_document_set(document_set: DocumentSet) -> DocumentSet:
    if document_set.selection in {SelectionKind.FILES, SelectionKind.TEXT}:
        return document_set
    all_documents = tuple(
        each_document
        for each_document in document_set.documents
        if _is_runtime_path(each_document.path)
    )
    all_deleted_paths = tuple(
        each_path
        for each_path in document_set.deleted_paths
        if _is_runtime_path(each_path)
    ) + tuple(
        old_path
        for old_path, new_path in document_set.renamed_paths
        if _is_runtime_path(old_path) and not _is_runtime_path(new_path)
    )
    all_renamed_paths = tuple(
        each_pair
        for each_pair in document_set.renamed_paths
        if _is_runtime_path(each_pair[1])
    )
    all_scoped_paths = (
        None
        if document_set.scoped_paths is None
        else tuple(
            each_path
            for each_path in document_set.scoped_paths
            if _is_runtime_path(each_path)
        )
    )
    return DocumentSet(
        all_documents,
        document_set.selection,
        document_set.repository_root,
        all_deleted_paths,
        all_renamed_paths,
        document_set.base_revision,
        all_scoped_paths,
    )


def _run_rules_on_every_core(
    all_rules: tuple[Rule, ...], document_set: DocumentSet
) -> tuple[list[Diagnostic], tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    start_method = ALL_FORK_START_METHODS_BY_PLATFORM.get(sys.platform)
    if len(document_set.documents) <= 1 or start_method is None:
        return _run_selected_rules(all_rules, document_set)
    _all_forked_checks.clear()
    all_planned_rules = tuple(
        replace(each_rule, check=partial(_plan_check, each_rule.rule_id, each_rule.check)) for each_rule in all_rules
    )
    _, executed, failed, skipped = _run_selected_rules(all_planned_rules, document_set)
    _all_forked_checks.sort(key=lambda check: -len(check[1].text) if check[1] else -sys.maxsize)
    all_indexes = range(len(_all_forked_checks))
    worker_count = min(len(all_indexes), len(os.sched_getaffinity(0))) or 1
    all_other_children = {*multiprocessing.active_children()}
    try:
        with ProcessPoolExecutor(worker_count, multiprocessing.get_context(start_method)) as pool:
            all_outcomes = list(pool.map(_run_forked_check, all_indexes))
    except (OSError, RuntimeError):
        all_outcomes = list(map(_run_forked_check, all_indexes))
    finally:
        for each_worker in {*multiprocessing.active_children()} - all_other_children:
            each_worker.terminate()
            each_worker.join()
    all_found = [(each_id, each) for (each_id, *_), each in zip(_all_forked_checks, all_outcomes)]
    all_failed = {*failed, *(each_id for each_id, each in all_found if each is None)}
    return (
        [each for each_id, all_each in all_found if all_each and each_id not in all_failed for each in all_each],
        tuple(each_id for each_id in executed if each_id not in all_failed),
        tuple(each_rule.rule_id for each_rule in all_rules if each_rule.rule_id in all_failed),
        skipped,
    )


def _plan_check(
    rule_id: str, check: Callable[..., Iterable[Diagnostic]], source: object, *all_roots: Path
) -> tuple[Diagnostic, ...]:
    document = source if isinstance(source, Document) else None
    _all_forked_checks.append((rule_id, document, partial(check, source, *all_roots)))
    return ()


def _run_forked_check(check_index: int) -> tuple[Diagnostic, ...] | None:
    _, document, run_check = _all_forked_checks[check_index]
    try:
        all_diagnostics = tuple(run_check())
        return _scoped_diagnostics(all_diagnostics, document) if document else all_diagnostics
    except _ALL_RULE_FAULTS:
        return None


def _run_selected_rules(
    all_rules: tuple[Rule, ...], document_set: DocumentSet
) -> tuple[list[Diagnostic], tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    resolved_repository_root = document_set.repository_root.resolve()
    all_diagnostics: list[Diagnostic] = []
    all_executed_rules: list[str] = []
    all_failed_rules: list[str] = []
    all_skipped_rules: list[str] = []
    for each_rule in all_rules:
        _run_rule(
            each_rule,
            document_set,
            resolved_repository_root,
            all_diagnostics,
            all_executed_rules,
            all_failed_rules,
            all_skipped_rules,
        )
    return (
        all_diagnostics,
        tuple(all_executed_rules),
        tuple(all_failed_rules),
        tuple(all_skipped_rules),
    )


def _run_rule(
    rule: Rule,
    document_set: DocumentSet,
    resolved_repository_root: Path,
    all_diagnostics: list[Diagnostic],
    all_executed_rules: list[str],
    all_failed_rules: list[str],
    all_skipped_rules: list[str],
) -> None:
    pending_diagnostics: list[Diagnostic] = []
    all_skipped_before = len(all_skipped_rules)
    if _rule_execution_failed(
        rule,
        document_set,
        resolved_repository_root,
        pending_diagnostics,
        all_skipped_rules,
    ):
        all_failed_rules.append(rule.rule_id)
        return
    if len(all_skipped_rules) != all_skipped_before:
        return
    all_diagnostics.extend(pending_diagnostics)
    all_executed_rules.append(rule.rule_id)


def _rule_execution_failed(
    rule: Rule,
    document_set: DocumentSet,
    resolved_repository_root: Path,
    all_diagnostics: list[Diagnostic],
    all_skipped_rules: list[str],
) -> bool:
    try:
        _execute_rule(
            rule,
            document_set,
            resolved_repository_root,
            all_diagnostics,
            all_skipped_rules,
        )
    except _ALL_RULE_FAULTS:
        return True
    return False


def _execute_rule(
    rule: Rule,
    document_set: DocumentSet,
    resolved_repository_root: Path,
    all_diagnostics: list[Diagnostic],
    all_skipped_rules: list[str],
) -> None:
    if isinstance(rule, DocumentRule):
        _run_document_rule(
            rule,
            document_set,
            resolved_repository_root,
            all_diagnostics,
            all_skipped_rules,
        )
        return
    if isinstance(rule, ChangeSetRule):
        _run_changeset_rule(rule, document_set, all_diagnostics, all_skipped_rules)
        return
    _run_repository_rule(rule, document_set, all_diagnostics, all_skipped_rules)


def _run_document_rule(
    rule: DocumentRule,
    document_set: DocumentSet,
    resolved_repository_root: Path,
    all_diagnostics: list[Diagnostic],
    all_skipped_rules: list[str],
) -> None:
    all_documents = tuple(
        each_document
        for each_document in document_set.documents
        if rule.accepts(each_document)
    )
    if not all_documents:
        all_skipped_rules.append(rule.rule_id)
        return
    for each_document in all_documents:
        all_diagnostics.extend(
            _scoped_diagnostics(
                rule.check(each_document, resolved_repository_root),
                each_document,
            )
        )


def _run_changeset_rule(
    rule: ChangeSetRule,
    document_set: DocumentSet,
    all_diagnostics: list[Diagnostic],
    all_skipped_rules: list[str],
) -> None:
    if document_set.selection not in rule.selections:
        all_skipped_rules.append(rule.rule_id)
        return
    all_diagnostics.extend(rule.check(document_set))


def _run_repository_rule(
    rule: RepositoryRule,
    document_set: DocumentSet,
    all_diagnostics: list[Diagnostic],
    all_skipped_rules: list[str],
) -> None:
    if document_set.selection is not SelectionKind.REPOSITORY:
        all_skipped_rules.append(rule.rule_id)
        return
    all_diagnostics.extend(rule.check(document_set))


def _scoped_diagnostics(
    all_diagnostics: Iterable[Diagnostic],
    document: Document,
) -> tuple[Diagnostic, ...]:
    if document.changed_lines is None:
        return tuple(all_diagnostics)
    return tuple(
        each_diagnostic
        for each_diagnostic in all_diagnostics
        if each_diagnostic.location is None
        or each_diagnostic.location.start_line in document.changed_lines
    )


def _diagnostic_sort_key(diagnostic: Diagnostic) -> tuple[str, int, int, str, str]:
    if diagnostic.location is None:
        return ("", 0, 0, diagnostic.rule_id, diagnostic.message)
    return (
        diagnostic.location.path.as_posix(),
        diagnostic.location.start_line,
        diagnostic.location.start_column,
        diagnostic.rule_id,
        diagnostic.message,
    )
