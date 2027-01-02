"""Report a change that breaks code outside this repository.

::

    outside-callers.json lists scripts/cde_lint.py, and the change turns
    def read(path, *, limit=10)  into  def read(path, limit)   limit lost its default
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


class Break(NamedTuple):
    """One change that stops an old caller."""

    line: int
    name: str
    reason: str


def _bound_names(node: ast.AST) -> list[tuple[str, ast.AST | None]]:
    if isinstance(node, ast.Import | ast.ImportFrom):
        return [
            (each_alias.asname or each_alias.name, None) for each_alias in node.names
        ]
    if isinstance(node, Function | ast.ClassDef):
        return [(node.name, node)]
    if isinstance(node, ast.Assign | ast.AnnAssign):
        return [
            (each_name.id, node)
            for each_target in getattr(node, "targets", None) or [node.target]
            for each_name in ast.walk(each_target)
            if isinstance(each_name, ast.Name)
        ]
    if not isinstance(node, ast.If | ast.Try | ast.With | ast.ExceptHandler):
        return []
    return [
        each_pair
        for each_block in ("body", "orelse", "handlers")
        for each_statement in getattr(node, each_block, ())
        for each_pair in _bound_names(each_statement)
    ]


def _node_by_name(scope: ast.Module | ast.ClassDef) -> dict[str, ast.AST | None]:
    """Map each bound name to its definition, or to None when only imported.

    A record class without a constructor stands for its own constructor.
    """
    node_by_name: dict[str, ast.AST | None] = {}
    for each_name, each_node in chain.from_iterable(map(_bound_names, scope.body)):
        is_definition = isinstance(each_node, Function | ast.ClassDef)
        prior_node = None if is_definition else node_by_name.get(each_name)
        node_by_name[each_name] = prior_node or each_node
    if (
        isinstance(scope, ast.ClassDef)
        and constants.CONSTRUCTOR_NAME not in node_by_name
        and any(
            constants.RECORD_MARKER_PATTERN.match(ast.unparse(each_marker))
            for each_marker in (*scope.bases, *scope.decorator_list)
        )
    ):
        node_by_name[constants.CONSTRUCTOR_NAME] = scope
    return node_by_name


def _parameters(node: Function | ast.ClassDef) -> dict[str, tuple[int | None, bool]]:
    """Map each parameter to its position, if any, and whether it is required."""
    if isinstance(node, ast.ClassDef):
        all_fields = [
            each_statement
            for each_statement in node.body
            if isinstance(each_statement, ast.AnnAssign)
        ]
        return {
            ast.unparse(each_field.target): (each_index, each_field.value is None)
            for each_index, each_field in enumerate(all_fields)
        }
    arguments = node.args
    all_names = [each.arg for each in (*arguments.posonlyargs, *arguments.args)]
    if {*all_names[:1]} & constants.ALL_BOUND_PARAMETER_NAMES:
        del all_names[0]
    required_count = len(all_names) - len(arguments.defaults)
    parameter_by_name: dict[str, tuple[int | None, bool]] = {
        each_name: (each_index, each_index < required_count)
        for each_index, each_name in enumerate(all_names)
    }
    for each_keyword, each_default in zip(
        arguments.kwonlyargs, arguments.kw_defaults, strict=True
    ):
        parameter_by_name[each_keyword.arg] = (None, each_default is None)
    if arguments.vararg:
        parameter_by_name[constants.EXTRA_POSITIONAL] = (None, False)
    if arguments.kwarg:
        parameter_by_name[constants.EXTRA_KEYWORD] = (None, False)
    return parameter_by_name


def _signature_reasons(
    before: Function | ast.ClassDef, after: Function | ast.ClassDef
) -> Iterator[str]:
    prior_by_name, parameter_by_name = _parameters(before), _parameters(after)
    if isinstance(before, ast.AsyncFunctionDef) != isinstance(
        after, ast.AsyncFunctionDef
    ):
        yield "changed between sync and async"
    for each_name in sorted(parameter_by_name):
        was_required = prior_by_name.get(each_name, (None, False))[1]
        if parameter_by_name[each_name][1] and not was_required:
            yield (
                f"{each_name} lost its default"
                if each_name in prior_by_name
                else f"now requires {each_name}"
            )
    for each_name in sorted(prior_by_name.keys() - parameter_by_name.keys()):
        if (
            constants.EXTRA_KEYWORD not in parameter_by_name
            or each_name == constants.EXTRA_POSITIONAL
        ):
            yield f"no longer takes {each_name}"
    for each_name, (each_position, _) in prior_by_name.items():
        if (
            each_position is not None
            and constants.EXTRA_POSITIONAL not in parameter_by_name
            and parameter_by_name.get(each_name, (each_position,))[0] != each_position
        ):
            yield f"{each_name} moved to another position"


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
        if each_prior is None or (each_name.startswith("_") and not is_constructor):
            continue
        callable_kind = Function | ast.ClassDef if is_constructor else Function
        node = node_by_name.get(each_name)
        line = getattr(node or after, "lineno", 1)
        full_name = f"{prefix}{each_name}"
        all_pair_kinds = {type(each_prior), type(node)}
        if each_name not in node_by_name and not is_open:
            yield Break(line, full_name, "is gone")
        if isinstance(each_prior, callable_kind) and isinstance(node, callable_kind):
            yield from (
                Break(line, full_name, each_reason)
                for each_reason in _signature_reasons(each_prior, node)
            )
        if all_pair_kinds == {ast.ClassDef} and not is_constructor:
            yield from _scope_breaks(each_prior, node, f"{full_name}.")


def _call_by_flag(text: str, tree: ast.Module) -> dict[str, tuple[int, bool]]:
    """Map each flag to its line and whether it is required."""
    if constants.ADD_ARGUMENT_METHOD not in text:
        return {}
    return {
        each_argument.value: (
            each_node.lineno,
            any(
                each.arg == "required" and getattr(each.value, "value", None) is True
                for each in each_node.keywords
            ),
        )
        for each_node in ast.walk(tree)
        if isinstance(each_node, ast.Call)
        and getattr(each_node.func, "attr", "") == constants.ADD_ARGUMENT_METHOD
        for each_argument in each_node.args
        if isinstance(each_argument, ast.Constant)
        and str(each_argument.value).startswith("-")
    }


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
    prior_call_by_flag = _call_by_flag(prior_text, before)
    call_by_flag = _call_by_flag(text, after)
    for each_flag in prior_call_by_flag:
        if each_flag not in call_by_flag:
            yield Break(1, each_flag, "is gone")
    for each_flag, (each_line, each_is_required) in call_by_flag.items():
        if each_is_required and not prior_call_by_flag.get(each_flag, (1, False))[1]:
            yield Break(each_line, each_flag, "is now required")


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


def _listed_breaks(
    document_set: DocumentSet,
) -> Iterator[tuple[PurePosixPath, Break]]:
    retired_by_path = _retired_by_path(document_set)
    all_gone_paths = {
        *document_set.deleted_paths,
        *(each_old_path for each_old_path, _ in document_set.renamed_paths),
    }
    list_path = PurePosixPath(constants.OUTSIDE_CALLERS_LIST_PATH)
    for each_path in sorted(all_gone_paths & {list_path, *retired_by_path}):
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
    for each_path, (each_line, each_name, each_reason) in _listed_breaks(document_set):
        yield Diagnostic(
            constants.OUTSIDE_CALLERS_RULE_ID,
            Severity.ERROR,
            constants.OUTSIDE_CALLERS_MESSAGE.format(
                name=each_name, reason=each_reason
            ),
            Location(each_path, each_line, 1),
        )
