from __future__ import annotations

import ast
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path, PurePosixPath
from types import ModuleType

from . import adapter_support
from .config import constants
from .model import Diagnostic, Document, DocumentSet, Location, SelectionKind, Severity


def _make_cached_ast_parse(original_parse: Callable[..., ast.AST]) -> Callable[..., ast.AST]:
    parse_cache: dict[str, ast.AST | SyntaxError] = {}

    def _cached_parse(source: str | bytes | ast.AST, *all_args: object, **all_kwargs: object) -> ast.AST:
        if not isinstance(source, str) or all_args or all_kwargs:
            return original_parse(source, *all_args, **all_kwargs)
        cached = parse_cache.get(source)
        if cached is not None:
            if isinstance(cached, SyntaxError):
                raise cached
            return cached
        try:
            parsed = original_parse(source)
        except SyntaxError as error:
            parse_cache[source] = error
            raise
        parse_cache[source] = parsed
        return parsed

    return _cached_parse


@contextmanager
def _python_ast_scope() -> Iterator[None]:
    original_parse, original_walk = ast.parse, ast.walk
    walk_cache: dict[int, tuple[ast.Module, tuple[ast.AST, ...]]] = {}

    def _cached_walk(node: ast.AST) -> Iterator[ast.AST]:
        if not isinstance(node, ast.Module):
            return original_walk(node)
        cached = walk_cache.get(id(node))
        if cached is not None and cached[0] is node:
            return iter(cached[1])
        all_nodes = tuple(original_walk(node))
        walk_cache[id(node)] = (node, all_nodes)
        return iter(all_nodes)

    ast.parse = _make_cached_ast_parse(original_parse)
    ast.walk = _cached_walk
    try:
        yield
    finally:
        ast.parse, ast.walk = original_parse, original_walk


def _terminology_diagnostic(finding: str) -> Diagnostic:
    finding_match = constants.TERMINOLOGY_FINDING_PATTERN.fullmatch(finding)
    if finding_match is None:
        raise ValueError(finding)
    return Diagnostic(
        constants.TERMINOLOGY_SWEEP_RULE_ID,
        Severity.ERROR,
        finding_match.group(constants.TERMINOLOGY_MESSAGE_GROUP),
        Location(
            PurePosixPath(finding_match.group(constants.TERMINOLOGY_PATH_GROUP)),
            int(finding_match.group(constants.TERMINOLOGY_LINE_NUMBER_GROUP)),
        ),
    )


def terminology_diagnostics(
    document_set: DocumentSet,
    load_module: adapter_support.HookModuleLoader,
) -> tuple[Diagnostic, ...]:
    """Report prose that near-misses a newly introduced identifier.

    Args:
        document_set: Staged or base change selection and repository root.
        load_module: Shared script module loader.

    Returns:
        Diagnostics that name the prose file and line.
    """
    all_arguments: tuple[Path | str, ...]
    if document_set.selection is SelectionKind.BASE:
        if document_set.base_revision is None:
            raise ValueError("Base selection is missing its comparison revision")
        checker_name = "strict_base_terminology_findings"
        all_arguments = (document_set.repository_root, document_set.base_revision)
    elif document_set.selection is SelectionKind.STAGED:
        checker_name = "strict_staged_terminology_findings"
        all_arguments = (document_set.repository_root,)
    else:
        return ()
    all_scoped_paths = document_set.scoped_paths
    if all_scoped_paths is not None and not all_scoped_paths:
        return ()
    terminology_module = load_module(constants.TERMINOLOGY_SWEEP_MODULE_NAME)
    helper_stdout = StringIO()
    helper_stderr = StringIO()
    all_keywords: dict[str, object] = (
        {}
        if all_scoped_paths is None
        else {"all_paths": tuple(each_path.as_posix() for each_path in all_scoped_paths)}
    )
    with redirect_stdout(helper_stdout), redirect_stderr(helper_stderr):
        all_findings = getattr(terminology_module, checker_name)(
            *all_arguments, **all_keywords
        )
    return tuple(_terminology_diagnostic(each_finding) for each_finding in all_findings)


def _stable_validator_message(document: Document, raw_message: str) -> str:
    _prefix, path_separator, message_tail = raw_message.partition(document.path.name)
    if not path_separator or not message_tail.startswith(":"):
        return raw_message
    return f"{document.path.as_posix()}{message_tail}"


def _validator_messages(
    document: Document, did_pass: bool, printed_text: str
) -> tuple[str, ...]:
    if did_pass:
        return ()
    return tuple(
        _stable_validator_message(document, each_line)
        for each_line in printed_text.splitlines()
        if each_line.strip()
    )


def _messages_for_validator_outcomes(
    document: Document, all_validator_outcomes: Iterable[object]
) -> tuple[str, ...]:
    return tuple(
        each_message
        for each_outcome in all_validator_outcomes
        for each_message in _validator_messages(
            document,
            bool(vars(each_outcome)["passed"]),
            str(vars(each_outcome)["output"]),
        )
    )


def _validator_messages_for_text(
    document: Document,
    absolute_path: Path,
    text: str,
    validator_module: ModuleType,
) -> tuple[str, ...]:
    all_validator_outcomes = validator_module.validate_proposed_file(
        absolute_path.as_posix(),
        text,
        config_source_path=absolute_path,
        include_ruff=False,
        excluded_validator_names=constants.ALL_OVERLAPPING_VALIDATOR_NAMES,
    )
    return _messages_for_validator_outcomes(document, all_validator_outcomes)


def _message_body(message: str) -> str:
    _head, separator, body = message.partition(
        constants.VALIDATOR_MESSAGE_PREFIX_SEPARATOR
    )
    return body if separator and body else message


def _message_identity(message: str) -> str:
    return constants.VALIDATOR_MESSAGE_DIGIT_PATTERN.sub(
        constants.VALIDATOR_MESSAGE_DIGIT_PLACEHOLDER, _message_body(message)
    )


def _all_measured_sizes(message: str) -> tuple[int, ...]:
    return tuple(
        int(each_digit_run)
        for each_digit_run in constants.VALIDATOR_MESSAGE_DIGIT_PATTERN.findall(
            _message_body(message)
        )
    )


def _has_grown_since(message: str, prior_message: str) -> bool:
    return any(
        each_size > each_prior_size
        for each_size, each_prior_size in zip(
            _all_measured_sizes(message), _all_measured_sizes(prior_message)
        )
    )


def _prior_messages_by_identity(
    all_prior_messages: tuple[str, ...],
) -> dict[str, list[str]]:
    all_prior_by_identity: dict[str, list[str]] = {}
    for each_prior_message in all_prior_messages:
        all_prior_by_identity.setdefault(
            _message_identity(each_prior_message), []
        ).append(each_prior_message)
    return all_prior_by_identity


def _is_introduced_message(
    message: str, all_prior_by_identity: dict[str, list[str]]
) -> bool:
    all_matches = all_prior_by_identity.get(_message_identity(message))
    if not all_matches:
        return True
    return _has_grown_since(message, all_matches.pop())


def _messages_introduced_by_the_change(
    all_candidate_messages: tuple[str, ...],
    all_prior_messages: tuple[str, ...],
) -> tuple[str, ...]:
    """Keep the messages the prior text did not already carry.

    ::

        prior: Function 'main' is 47 lines (max 30)
        now:   Function 'main' is 47 lines (max 30)   -> dropped, untouched debt
        now:   Function 'main' is 61 lines (max 30)   -> kept, the change grew it
        now:   Function 'added' is 47 lines (max 30)  -> kept, a new breach

    A message keeps its identity when it moves down the file or its measured
    size falls, so only a new breach or a worse one survives. Each prior message
    covers one candidate.

    Args:
        all_candidate_messages: Messages the post-edit text produced.
        all_prior_messages: Messages the prior text produced.

    Returns:
        The messages this change is answerable for.
    """
    all_prior_by_identity = _prior_messages_by_identity(all_prior_messages)
    return tuple(
        each_message
        for each_message in all_candidate_messages
        if _is_introduced_message(each_message, all_prior_by_identity)
    )


def validator_diagnostics(
    document: Document,
    repository_root: Path,
    load_module: adapter_support.HookModuleLoader,
) -> tuple[Diagnostic, ...]:
    """Run the fast validator set on one document, scoped to the change.

    A module already over the file-length cap reported that breach on every edit
    it received, so a one-line change failed on debt it did not create. Grading
    the prior text the same way and subtracting leaves the breaches this change
    introduced or made worse.

    Args:
        document: Current source text, prior text, and path.
        repository_root: Request repository root for configuration resolution.
        load_module: Hook module loader.

    Returns:
        Path-normalized diagnostics for the failures this change is answerable for.
    """
    absolute_path = adapter_support._document_path(repository_root, document)
    validator_module = load_module("validators.run_all_validators")
    with _python_ast_scope():
        all_messages = _validator_messages_for_text(
            document, absolute_path, document.text, validator_module
        )
        if all_messages and document.prior_text is not None:
            all_prior_messages = _validator_messages_for_text(
                document, absolute_path, document.prior_text, validator_module
            )
            all_messages = _messages_introduced_by_the_change(
                all_messages, all_prior_messages
            )
    return adapter_support._diagnostics_for_messages(document, "validators", all_messages)


def _is_untouched_function(
    message: str, all_changed_lines: frozenset[int], scoping_module: ModuleType
) -> bool:
    span_range = scoping_module.function_length_span_range(message)
    return span_range is not None and all_changed_lines.isdisjoint(span_range)


def _change_scoped_messages(
    all_messages: Iterable[str],
    document: Document,
    load_pr_loop_module: adapter_support.HookModuleLoader,
) -> tuple[str, ...]:
    """Drop function-length messages for functions the change never touched.

    ::

        an import added above an existing long ``main`` -> dropped
        a statement added inside that ``main``          -> kept

    Args:
        all_messages: Every message the code-rule engine returned.
        document: Current document and the lines this change touched.
        load_pr_loop_module: Loader for the shared pull-request-loop scripts.

    Returns:
        The messages that remain in scope for this change.
    """
    all_changed_lines = document.changed_lines
    if all_changed_lines is None:
        return tuple(all_messages)
    scoping_module = load_pr_loop_module(constants.VIOLATION_SCOPING_MODULE_NAME)
    return tuple(
        each_message
        for each_message in all_messages
        if not _is_untouched_function(each_message, all_changed_lines, scoping_module)
    )


def code_rule_diagnostics(
    document: Document,
    repository_root: Path,
    load_module: adapter_support.HookModuleLoader,
    load_pr_loop_module: adapter_support.HookModuleLoader,
) -> tuple[Diagnostic, ...]:
    """Run the code-rule engine on one document.

    Args:
        document: Current text and optional prior text.
        repository_root: Request repository root for sibling-file resolution.
        load_module: Hook module loader.
        load_pr_loop_module: Loader for the shared pull-request-loop scripts.

    Returns:
        Diagnostics from the code-rule engine, scoped to the change.
    """
    absolute_path = adapter_support._document_path(repository_root, document)
    legacy_module = load_module("blocking.code_rules_enforcer")
    legacy_stdout = StringIO()
    legacy_stderr = StringIO()
    with redirect_stdout(legacy_stdout), redirect_stderr(legacy_stderr), _python_ast_scope():
        all_messages = legacy_module.validate_content_for_full_gate(
            document.text,
            absolute_path.as_posix(),
            old_content=document.prior_text or "",
            defer_scope_to_caller=True,
            sibling_directory=absolute_path.parent,
            include_comment_policy=True,
            include_advisories=False,
        )
    all_scoped_messages = _change_scoped_messages(
        all_messages, document, load_pr_loop_module
    )
    return adapter_support._diagnostics_for_messages(
        document, "code-rules", all_scoped_messages
    )


def state_description_diagnostics(
    document: Document,
    repository_root: Path,
    load_module: adapter_support.HookModuleLoader,
) -> tuple[Diagnostic, ...]:
    """Run the state-description detector on one document.

    Args:
        document: Current document text.
        repository_root: Request repository root for document-path resolution.
        load_module: Hook module loader.

    Returns:
        State-description diagnostics.
    """
    absolute_path = adapter_support._document_path(repository_root, document)
    detector_module = load_module("blocking.state_description_blocker")
    all_messages = detector_module.find_violations_with_lines(
        document.text, absolute_path.as_posix()
    )
    return adapter_support._diagnostics_for_state_messages(document, all_messages)


def plain_language_diagnostics(
    document: Document,
    repository_root: Path,
    load_module: adapter_support.HookModuleLoader,
) -> tuple[Diagnostic, ...]:
    """Run the stored-prose detector on one document.

    Args:
        document: Current document text.
        repository_root: Request repository root for document-path resolution.
        load_module: Hook module loader.

    Returns:
        Plain-language diagnostics.
    """
    adapter_support._document_path(repository_root, document)
    detector_module = load_module("blocking.plain_language_blocker")
    all_matches = detector_module.find_banned_terms(document.text)
    all_messages = [f"Banned prose term: {each_term}" for each_term, _ in all_matches]
    return adapter_support._diagnostics_for_messages(document, "plain-language", all_messages)


def docstring_gate_diagnostics(
    document: Document,
    repository_root: Path,
    load_module: adapter_support.HookModuleLoader,
) -> tuple[Diagnostic, ...]:
    """Run the docstring gate-count detector on one document.

    Args:
        document: Current document text.
        repository_root: Request repository root for document-path resolution.
        load_module: Hook module loader.

    Returns:
        Docstring gate diagnostics.
    """
    absolute_path = adapter_support._document_path(repository_root, document)
    detector_module = load_module("blocking.docstring_rule_gate_count_blocker")
    if not detector_module.is_target_rule_file(absolute_path.as_posix()):
        return ()
    all_messages = detector_module.find_gate_count_drift(document.text)
    return adapter_support._diagnostics_for_messages(document, "docstring-gate-count", all_messages)


def workflow_substitution_diagnostics(
    document: Document,
    repository_root: Path,
    load_module: adapter_support.HookModuleLoader,
) -> tuple[Diagnostic, ...]:
    """Run the workflow substitution detector on one document.

    Args:
        document: Current document text.
        repository_root: Request repository root for document-path resolution.
        load_module: Hook module loader.

    Returns:
        Workflow substitution diagnostics.
    """
    adapter_support._document_path(repository_root, document)
    detector_module = load_module("blocking.workflow_substitution_slot_blocker")
    if not detector_module.content_has_violation(document.text):
        return ()
    return adapter_support._diagnostics_for_messages(
        document, "workflow-substitution", ("Workflow substitution slot is incomplete",)
    )


def rmtree_diagnostics(
    document: Document,
    repository_root: Path,
    load_module: adapter_support.HookModuleLoader,
) -> tuple[Diagnostic, ...]:
    """Run the Windows cleanup detectors on one document.

    Args:
        document: Current text.
        repository_root: Request repository root for document-path resolution.
        load_module: Hook module loader.

    Returns:
        Cleanup safety diagnostics.
    """
    absolute_path = adapter_support._document_path(repository_root, document)
    unsafe_module = load_module("blocking.windows_rmtree_blocker")
    duplicate_module = load_module("blocking.duplicate_rmtree_helper_blocker")
    all_messages: list[str] = []
    if unsafe_module.payload_contains_unsafe_rmtree(document.text):
        all_messages.append("Unsafe rmtree ignore_errors usage")
    if (
        not duplicate_module.path_is_exempt(absolute_path.as_posix())
        and duplicate_module.payload_defines_sanctioned_helper(document.text)
    ):
        all_messages.append("Duplicate sanctioned rmtree helper")
    return adapter_support._diagnostics_for_messages(document, "rmtree-safety", all_messages)


def subprocess_budget_diagnostics(
    document: Document,
    repository_root: Path,
    load_module: adapter_support.HookModuleLoader,
) -> tuple[Diagnostic, ...]:
    """Run the subprocess budget detector on one document.

    Args:
        document: Current text.
        repository_root: Request repository root for document-path resolution.
        load_module: Hook module loader.

    Returns:
        Subprocess budget diagnostics.
    """
    adapter_support._document_path(repository_root, document)
    detector_module = load_module("blocking.subprocess_budget_completeness")
    maybe_issue = detector_module.find_undercounted_budget(document.text)
    if maybe_issue is None:
        return ()
    function_name, all_omitted_counts = maybe_issue
    message = f"Subprocess budget omits counts in {function_name}: {sorted(all_omitted_counts)}"
    return adapter_support._diagnostics_for_messages(document, "subprocess-budget", (message,))


def hook_prose_diagnostics(
    document: Document,
    repository_root: Path,
    load_module: adapter_support.HookModuleLoader,
) -> tuple[Diagnostic, ...]:
    """Run the hook-prose consistency detector on one document.

    Args:
        document: Current text.
        repository_root: Request repository root for document-path resolution.
        load_module: Hook module loader.

    Returns:
        Hook-prose diagnostics.
    """
    absolute_path = adapter_support._document_path(repository_root, document)
    detector_module = load_module("blocking.hook_prose_detector_consistency")
    if not detector_module.is_hook_python_module(absolute_path.as_posix()):
        return ()
    if not detector_module.content_has_violation(
        document.text, absolute_path.as_posix()
    ):
        return ()
    return adapter_support._diagnostics_for_messages(
        document,
        "hook-prose-consistency",
        ("Hook prose detector does not match its output contract",),
    )


def open_question_diagnostics(
    document: Document,
    repository_root: Path,
    load_module: adapter_support.HookModuleLoader,
) -> tuple[Diagnostic, ...]:
    """Run the open-question plan detector on one document.

    Args:
        document: Current plan text.
        repository_root: Request repository root for document-path resolution.
        load_module: Hook module loader.

    Returns:
        Plan question diagnostics.
    """
    adapter_support._document_path(repository_root, document)
    detector_module = load_module("blocking.open_questions_in_plans_blocker")
    if not detector_module._content_has_open_questions(document.text):
        return ()
    return adapter_support._diagnostics_for_messages(
        document, "open-questions", ("Plan contains an open question",)
    )


def hook_format_diagnostics(
    document: Document,
    repository_root: Path,
    load_module: adapter_support.HookModuleLoader,
) -> tuple[Diagnostic, ...]:
    """Check one settings document for a nonportable hook command.

    Args:
        document: Current settings text and path.
        repository_root: Request repository root for document-path resolution.
        load_module: Hook module loader.

    Returns:
        A diagnostic when the command uses a home-relative Python script path.
    """
    adapter_support._document_path(repository_root, document)
    detector_module = load_module("validation.hook_format_validator")
    if detector_module.SIMPLE_PATTERN.search(document.text) is None:
        return ()
    return adapter_support._diagnostics_for_messages(
        document,
        "hook-format",
        ("Hook command uses a home-relative Python script path",),
    )
