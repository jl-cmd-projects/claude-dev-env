"""Compare two versions of a Python file as a caller outside the repository sees it.

::

    def read(path, *, limit=10)  ->  def read(path, limit)   limit lost its default
    def read(path)               ->  def _read(path)         read is gone
    add_argument("--base")       ->  add_argument("--from")  the --base flag is gone

Only names without a leading underscore count. A flag spelled through a
constant, and the shape of printed output, are outside what this reads.
"""

from __future__ import annotations

import ast
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import NamedTuple

from .config import constants


class Signature(NamedTuple):
    """Each parameter with its default, where None marks a required one."""

    positional: dict[str, ast.expr | None]
    keywords: dict[str, ast.expr | None]
    all_extras: frozenset[str] = frozenset()
    is_async: bool = False


@dataclass
class Scope:
    """What a module or class binds, with the shape of its functions and classes."""

    line: int
    all_bases: list[str]
    all_imported: set[str] = field(default_factory=set)
    line_by_name: dict[str, int] = field(default_factory=dict)
    shape_by_name: dict[str, Signature | Scope] = field(default_factory=dict)


class Break(NamedTuple):
    """One change that stops an old caller."""

    line: int
    name: str
    reason: str


def _function_signature(
    node: ast.FunctionDef | ast.AsyncFunctionDef, is_method: bool
) -> Signature:
    all_arguments = [*node.args.posonlyargs, *node.args.args]
    required_count = len(all_arguments) - len(node.args.defaults)
    all_defaults = [*[None] * required_count, *node.args.defaults]
    is_bound = is_method and constants.STATIC_METHOD_DECORATOR not in map(
        ast.unparse, node.decorator_list
    )
    all_names = [each_argument.arg for each_argument in all_arguments]
    all_keywords = [each_argument.arg for each_argument in node.args.kwonlyargs]
    extra_by_kind = {"positional": node.args.vararg, "keyword": node.args.kwarg}
    return Signature(
        dict([*zip(all_names, all_defaults, strict=True)][is_bound:]),
        dict(zip(all_keywords, node.args.kw_defaults, strict=True)),
        frozenset(each_kind for each_kind in extra_by_kind if extra_by_kind[each_kind]),
        isinstance(node, ast.AsyncFunctionDef),
    )


def _is_record(node: ast.ClassDef) -> bool:
    return any(
        ast.unparse(each_marker).split("(")[0].split(".")[-1]
        in constants.ALL_RECORD_MARKERS
        for each_marker in (*node.bases, *node.decorator_list)
    )


def _add_record_constructor(scope: Scope, node: ast.ClassDef) -> None:
    default_by_field = {
        each_statement.target.id: each_statement.value
        for each_statement in node.body
        if isinstance(each_statement, ast.AnnAssign)
        and isinstance(each_statement.target, ast.Name)
    }
    scope.shape_by_name[constants.CONSTRUCTOR_NAME] = Signature(default_by_field, {})
    scope.line_by_name[constants.CONSTRUCTOR_NAME] = node.lineno


def _statements(all_nodes: Iterable[ast.AST]) -> Iterator[ast.AST]:
    for each_node in all_nodes:
        if isinstance(each_node, (ast.If, ast.Try, ast.With, ast.ExceptHandler)):
            yield from _statements(each_node.body)
            yield from _statements(getattr(each_node, "orelse", ()))
            yield from _statements(getattr(each_node, "handlers", ()))
        else:
            yield each_node


def _bind(scope: Scope, node: ast.AST, is_method: bool) -> None:
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        scope.all_imported.update(each.asname or each.name for each in node.names)
    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        scope.line_by_name[node.name] = node.lineno
        scope.shape_by_name[node.name] = (
            _read_scope(node)
            if isinstance(node, ast.ClassDef)
            else _function_signature(node, is_method)
        )
    elif isinstance(node, (ast.Assign, ast.AnnAssign)):
        all_targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        scope.line_by_name.update(
            (each_node.id, node.lineno)
            for each_target in all_targets
            for each_node in ast.walk(each_target)
            if isinstance(each_node, ast.Name)
        )


def _read_scope(node: ast.Module | ast.ClassDef) -> Scope:
    is_class = isinstance(node, ast.ClassDef)
    scope = Scope(
        getattr(node, "lineno", 1), [*map(ast.unparse, getattr(node, "bases", ()))]
    )
    for each_statement in _statements(node.body):
        _bind(scope, each_statement, is_class)
    if (
        is_class
        and constants.CONSTRUCTOR_NAME not in scope.shape_by_name
        and _is_record(node)
    ):
        _add_record_constructor(scope, node)
    return scope


def _required(default_by_name: dict[str, ast.expr | None]) -> set[str]:
    return {
        each_name for each_name in default_by_name if not default_by_name[each_name]
    }


def _signature_reasons(before: Signature, after: Signature) -> Iterator[str]:
    prior_by_name = before.positional | before.keywords
    default_by_name = after.positional | after.keywords
    all_positions = [*after.positional]
    if before.is_async != after.is_async:
        yield "changed between sync and async"
    for each_name in sorted(_required(default_by_name) - _required(prior_by_name)):
        yield (
            f"{each_name} lost its default"
            if each_name in prior_by_name
            else f"now requires {each_name}"
        )
    if "keyword" not in after.all_extras:
        for each_name in sorted(prior_by_name.keys() - default_by_name.keys()):
            yield f"no longer takes {each_name}"
    if "positional" not in after.all_extras:
        yield from (
            f"{each_name} moved to another position"
            for each_index, each_name in enumerate(before.positional)
            if each_name in default_by_name
            and all_positions[each_index : each_index + 1] != [each_name]
        )
    for each_kind in sorted(before.all_extras - after.all_extras, reverse=True):
        yield f"no longer takes extra {each_kind} arguments"


def _is_public(name: str) -> bool:
    return not name.startswith("_") or name == constants.CONSTRUCTOR_NAME


def _scope_breaks(before: Scope, after: Scope, prefix: str) -> Iterator[Break]:
    all_bound = after.line_by_name.keys() | after.all_imported
    is_open = "*" in all_bound or before.all_bases != after.all_bases
    for each_name in filter(_is_public, before.line_by_name):
        line = after.line_by_name.get(each_name, after.line)
        full_name = f"{prefix}{each_name}"
        prior_shape = before.shape_by_name.get(each_name)
        shape = after.shape_by_name.get(each_name)
        if each_name not in all_bound and not is_open:
            yield Break(line, full_name, "is gone")
        if isinstance(prior_shape, Scope) and isinstance(shape, Scope):
            yield from _scope_breaks(prior_shape, shape, f"{full_name}.")
        if isinstance(prior_shape, Signature) and isinstance(shape, Signature):
            yield from (
                Break(line, full_name, each_reason)
                for each_reason in _signature_reasons(prior_shape, shape)
            )


def _call_by_flag(text: str, tree: ast.Module) -> dict[str, tuple[int, bool]]:
    if constants.ADD_ARGUMENT_METHOD not in text:
        return {}
    return {
        each_argument.value: (
            each_node.lineno,
            constants.REQUIRED_ARGUMENT in map(ast.unparse, each_node.keywords),
        )
        for each_node in ast.walk(tree)
        if isinstance(each_node, ast.Call)
        and isinstance(each_node.func, ast.Attribute)
        and each_node.func.attr == constants.ADD_ARGUMENT_METHOD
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
    yield from _scope_breaks(_read_scope(before), _read_scope(after), "")
    prior_call_by_flag = _call_by_flag(prior_text, before)
    call_by_flag = _call_by_flag(text, after)
    for each_flag in prior_call_by_flag:
        if each_flag not in call_by_flag:
            yield Break(1, each_flag, "is gone")
    for each_flag, (each_line, each_is_required) in call_by_flag.items():
        if each_is_required and not prior_call_by_flag.get(each_flag, (1, False))[1]:
            yield Break(each_line, each_flag, "is now required")
