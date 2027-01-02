"""Report a change that breaks code outside this repository.

::

    outside-callers.json lists scripts/cde_lint.py, and the change turns
    def read(path, *, limit=10)  into  def read(path, limit)   limit is now required
    def read(path)               into  def _read(path)         read is gone
    add_argument("--base")       into  add_argument("--from")  --base is gone

The list as it stood before the change decides, so one change cannot both
retire a name and remove it. Only names without a leading underscore count. A
flag spelled through a constant, and the shape of printed output, are outside
what this reads.
"""

from __future__ import annotations

import ast
import json
from collections.abc import Iterator
from itertools import chain
from pathlib import PurePosixPath
from typing import NamedTuple

from .config import constants
from .model import Diagnostic, DocumentSet, Location, Severity

Function = ast.FunctionDef | ast.AsyncFunctionDef
Definition = Function | ast.ClassDef
Import = ast.Import | ast.ImportFrom
Assignment = ast.Assign | ast.AnnAssign
Block = ast.If | ast.Try | ast.With | ast.ExceptHandler


class Break(NamedTuple):
    """One change that stops an old caller."""

    line: int
    name: str
    reason: str


class Parameter(NamedTuple):
    """One thing a call passes: an argument, a record field, or a flag."""

    line: int
    is_required: bool
    position: int | None = None


def _statements(scope: ast.AST) -> Iterator[ast.AST]:
    for each_statement in chain.from_iterable(
        getattr(scope, each_block, ()) for each_block in constants.ALL_BLOCK_FIELDS
    ):
        yield each_statement
        if isinstance(each_statement, Block):
            yield from _statements(each_statement)


def _names(statement: ast.AST) -> list[str]:
    if isinstance(statement, Import):
        return [each_alias.asname or each_alias.name for each_alias in statement.names]
    if isinstance(statement, Definition):
        return [statement.name]
    if not isinstance(statement, Assignment):
        return []
    return [
        each_node.id
        for each_target in getattr(statement, "targets", None) or [statement.target]
        for each_node in ast.walk(each_target)
        if isinstance(each_node, ast.Name)
    ]


def _node_by_name(scope: ast.Module | ast.ClassDef) -> dict[str, ast.AST]:
    """Map each name to what binds it: a definition, else an assignment or import.

    A record class without a constructor stands for its own constructor.
    """
    node_by_name: dict[str, ast.AST] = {}
    for each_statement in sorted(
        _statements(scope),
        key=lambda each: (isinstance(each, Definition), isinstance(each, Assignment)),
    ):
        node_by_name |= dict.fromkeys(_names(each_statement), each_statement)
    all_markers = [*getattr(scope, "bases", ()), *getattr(scope, "decorator_list", ())]
    if any(map(constants.RECORD_MARKER_PATTERN.match, map(ast.unparse, all_markers))):
        node_by_name.setdefault(constants.CONSTRUCTOR_NAME, scope)
    return node_by_name


def _parameter_by_name(node: Definition) -> dict[str, Parameter]:
    if isinstance(node, ast.ClassDef):
        all_fields = [each for each in node.body if isinstance(each, ast.AnnAssign)]
        return {
            ast.unparse(each.target): Parameter(node.lineno, not each.value, each_index)
            for each_index, each in enumerate(all_fields)
        }
    arguments = node.args
    all_names = [each.arg for each in (*arguments.posonlyargs, *arguments.args)]
    if {*all_names[:1]} & constants.ALL_BOUND_PARAMETER_NAMES:
        del all_names[0]
    required_count = len(all_names) - len(arguments.defaults)
    parameter_by_name = {
        each_name: Parameter(node.lineno, each_index < required_count, each_index)
        for each_index, each_name in enumerate(all_names)
    }
    for each_keyword, each_default in zip(
        arguments.kwonlyargs, arguments.kw_defaults, strict=True
    ):
        is_required = each_default is None
        parameter_by_name[each_keyword.arg] = Parameter(node.lineno, is_required)
    if arguments.vararg:
        parameter_by_name[constants.EXTRA_POSITIONAL] = Parameter(node.lineno, False)
    if arguments.kwarg:
        parameter_by_name[constants.EXTRA_KEYWORD] = Parameter(node.lineno, False)
    if isinstance(node, ast.AsyncFunctionDef):
        parameter_by_name[constants.AWAIT] = Parameter(node.lineno, True)
    return parameter_by_name


def _parameter_by_flag(text: str, tree: ast.Module) -> dict[str, Parameter]:
    all_nodes = ast.walk(tree) if constants.ADD_ARGUMENT_METHOD in text else ()
    return {
        each_argument.value: Parameter(
            each_node.lineno,
            constants.REQUIRED_FLAG in map(ast.unparse, each_node.keywords),
        )
        for each_node in all_nodes
        if isinstance(each_node, ast.Call)
        and getattr(each_node.func, "attr", "") == constants.ADD_ARGUMENT_METHOD
        for each_argument in each_node.args
        if isinstance(each_argument, ast.Constant)
        and str(each_argument.value).startswith("-")
    }


def _call_breaks(
    all_prior: dict[str, Parameter], all_current: dict[str, Parameter], line: int
) -> Iterator[Break]:
    for each_name, each_parameter in all_current.items():
        was_required = each_name in all_prior and all_prior[each_name].is_required
        if each_parameter.is_required and not was_required:
            yield Break(each_parameter.line, each_name, "is now required")
    is_any_position_taken = constants.EXTRA_POSITIONAL in all_current
    for each_name, (_, _, each_position) in all_prior.items():
        parameter = all_current.get(each_name)
        is_absorbed = (
            constants.EXTRA_KEYWORD in all_current
            and each_name not in constants.ALL_NEVER_ABSORBED_NAMES
        )
        if parameter is None and not is_absorbed:
            yield Break(line, each_name, "is gone")
        if parameter is None or is_any_position_taken or each_position is None:
            continue
        if parameter.position != each_position:
            yield Break(parameter.line, each_name, "moved to another position")


def _scope_breaks(
    before: ast.Module | ast.ClassDef, after: ast.Module | ast.ClassDef, prefix: str
) -> Iterator[Break]:
    node_by_name = _node_by_name(after)
    all_prior_bases, all_bases = (
        [*map(ast.unparse, getattr(each_scope, "bases", ()))]
        for each_scope in (before, after)
    )
    is_open = "*" in node_by_name or all_prior_bases != all_bases
    for each_name, each_prior in _node_by_name(before).items():
        is_constructor = each_name == constants.CONSTRUCTOR_NAME
        is_private = each_name.startswith("_") and not is_constructor
        if is_private or isinstance(each_prior, Import):
            continue
        callable_kind = Definition if is_constructor else Function
        node = node_by_name.get(each_name)
        line = getattr(node or after, "lineno", 1)
        full_name = f"{prefix}{each_name}"
        if node is None and not is_open:
            yield Break(line, full_name, "is gone")
        elif isinstance(each_prior, callable_kind) and isinstance(node, callable_kind):
            prior_call, call = map(_parameter_by_name, (each_prior, node))
            yield from (
                Break(each.line, full_name, f"{each.name} {each.reason}")
                for each in _call_breaks(prior_call, call, line)
            )
        elif isinstance(each_prior, ast.ClassDef) and isinstance(node, ast.ClassDef):
            yield from _scope_breaks(each_prior, node, f"{full_name}.")


def breaks_between(prior_text: str, text: str) -> Iterator[Break]:
    """Yield each change that stops a caller of the prior version.

    Args:
        prior_text: The file as outside callers use it today.
        text: The file after the change.

    Yields:
        One entry for each removed or incompatible name and flag.
    """
    before, after = ast.parse(prior_text), ast.parse(text)
    yield from _scope_breaks(before, after, "")
    yield from _call_breaks(
        _parameter_by_flag(prior_text, before), _parameter_by_flag(text, after), 1
    )


def _retired_by_path(document_set: DocumentSet) -> dict[PurePosixPath, list[str]]:
    list_path = PurePosixPath(constants.OUTSIDE_CALLERS_LIST_PATH)
    list_file = document_set.repository_root / list_path
    text_by_path = {each.path: each.prior_text for each in document_set.documents}
    if list_path not in text_by_path and list_file.is_file():
        text_by_path[list_path] = list_file.read_text("utf-8")
    list_text = text_by_path.get(list_path)
    if list_text is None:
        return {}
    retired_by_file = json.loads(list_text)[constants.OUTSIDE_CALLERS_FILES_KEY]
    return {
        PurePosixPath(constants.OUTSIDE_CALLERS_PACKAGE_PATH, each_file): each_names
        for each_file, each_names in retired_by_file.items()
    }


def _listed_breaks(document_set: DocumentSet) -> Iterator[tuple[PurePosixPath, Break]]:
    retired_by_path = _retired_by_path(document_set)
    all_watched = {*retired_by_path, PurePosixPath(constants.OUTSIDE_CALLERS_LIST_PATH)}
    all_moved = {each_old_path for each_old_path, _ in document_set.renamed_paths}
    for each_path in sorted(all_watched & {*document_set.deleted_paths, *all_moved}):
        yield each_path, Break(1, each_path.name, "is deleted or moved")
    for each_document in document_set.documents:
        path, prior_text = each_document.path, each_document.prior_text
        is_python = path.suffix == constants.PYTHON_SUFFIX
        if is_python and path in retired_by_path and prior_text is not None:
            yield from (
                (path, each_break)
                for each_break in breaks_between(prior_text, each_document.text)
                if each_break.name not in retired_by_path[path]
            )


def outside_caller_diagnostics(document_set: DocumentSet) -> Iterator[Diagnostic]:
    """Yield one error for each break in a file that outside code uses.

    Args:
        document_set: Staged or base change selection.

    Yields:
        An error for the list or a listed file that is deleted or moved, and
        for each public name or flag an old caller loses.
    """
    for each_path, each_break in _listed_breaks(document_set):
        yield Diagnostic(
            constants.OUTSIDE_CALLERS_RULE_ID,
            Severity.ERROR,
            constants.OUTSIDE_CALLERS_MESSAGE.format_map(each_break._asdict()),
            Location(each_path, each_break.line, 1),
        )
