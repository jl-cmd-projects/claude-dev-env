from __future__ import annotations

import multiprocessing
import os
import sys
from collections.abc import Iterable, Sequence
from concurrent.futures import BrokenExecutor, ProcessPoolExecutor
from contextlib import suppress
from dataclasses import replace
from pathlib import Path, PurePosixPath

from .config.constants import (
    ALL_FORK_START_METHODS_BY_PLATFORM,
    ARCHIVED_AUDIT_RUBRICS_DIRECTORY_NAME,
    ARCHIVED_HOOKS_DIRECTORY_NAME,
    ARCHIVED_SKILLS_DIRECTORY_NAME,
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

_all_forked_checks: list[tuple[DocumentRule, Document, Path] | tuple[ChangeSetRule, DocumentSet, Path]] = []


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
    return DocumentSet(
        all_documents,
        document_set.selection,
        document_set.repository_root,
        all_deleted_paths,
        all_renamed_paths,
        document_set.base_revision,
    )


def _run_rules_on_every_core(
    all_rules: tuple[Rule, ...], document_set: DocumentSet
) -> tuple[list[Diagnostic], tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    start_method = ALL_FORK_START_METHODS_BY_PLATFORM.get(sys.platform)
    if len(document_set.documents) <= 1 or start_method is None:
        return _run_selected_rules(all_rules, document_set)
    root = document_set.repository_root.resolve()
    _all_forked_checks[:] = [
        (each_rule, document_set, root)
        for each_rule in all_rules
        if isinstance(each_rule, ChangeSetRule) and document_set.selection in each_rule.selections
    ] + [
        (each_rule, each_document, root)
        for each_rule in all_rules
        for each_document in sorted(document_set.documents, key=lambda document: -len(document.text))
        if isinstance(each_rule, DocumentRule)
    ]
    all_other_children = {*multiprocessing.active_children()}
    worker_count = min(len(document_set.documents), len(os.sched_getaffinity(0)))
    try:
        pool = ProcessPoolExecutor(worker_count, multiprocessing.get_context(start_method))
    except OSError:
        return _run_selected_rules(all_rules, document_set)
    with pool, suppress(OSError, BrokenExecutor):
        future_by_check = {
            (each_rule.rule_id, id(each_source)): pool.submit(_check_in_worker, each_index)
            for each_index, (each_rule, each_source, _) in enumerate(_all_forked_checks)
        }

        def with_forked_check(rule: Rule) -> Rule:
            if isinstance(rule, RepositoryRule):
                return rule
            return replace(rule, check=lambda source, *_: future_by_check[rule.rule_id, id(source)].result())

        outcome = _run_selected_rules(tuple(map(with_forked_check, all_rules)), document_set)
        if not outcome[2]:
            return outcome
    for each_worker in {*multiprocessing.active_children()} - all_other_children:
        each_worker.terminate()
        each_worker.join()
    return _run_selected_rules(all_rules, document_set)


def _check_in_worker(check_index: int) -> tuple[Diagnostic, ...]:
    rule, source, root = _all_forked_checks[check_index]
    if isinstance(rule, ChangeSetRule):
        return tuple(rule.check(source))
    return tuple(rule.check(source, root)) if rule.accepts(source) else ()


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
    except (
        AttributeError,
        ImportError,
        KeyError,
        OSError,
        RuntimeError,
        SyntaxError,
        TypeError,
        UnicodeError,
        ValueError,
    ):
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
