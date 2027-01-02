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
from itertools import chain

from .config import constants

FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef


@dataclass(frozen=True)
class Signature:
    positional: tuple[str, ...]
    keywords: frozenset[str]
    required: frozenset[str]
    takes_extra_positional: bool
    takes_extra_keywords: bool
    is_async: bool = False

    @property
    def names(self) -> frozenset[str]:
        """Return every parameter a caller can fill."""
        return self.keywords.union(self.positional)


@dataclass
class Scope:
    functions: dict[str, Signature] = field(default_factory=dict)
    classes: dict[str, Scope] = field(default_factory=dict)
    lines: dict[str, int] = field(default_factory=dict)
    imported: set[str] = field(default_factory=set)
    bases: tuple[str, ...] = ()

    def has(self, name: str) -> bool:
        """Return whether the scope binds *name*, imports it or star-imports."""
        return name in self.lines or bool(
            self.imported & {name, constants.STAR_IMPORT_NAME}
        )


@dataclass(frozen=True)
class Break:
    line: int
    name: str
    reason: str


def _is_public(name: str) -> bool:
    return not name.startswith("_") or name == constants.CONSTRUCTOR_NAME


def _function_signature(node: FunctionNode, is_method: bool) -> Signature:
    all_decorators = {
        ast.unparse(each_decorator) for each_decorator in node.decorator_list
    }
    is_bound = is_method and constants.STATIC_METHOD_DECORATOR not in all_decorators
    all_positional = [*node.args.posonlyargs, *node.args.args]
    required_count = len(all_positional) - len(node.args.defaults)
    return Signature(
        positional=tuple(each.arg for each in all_positional[int(is_bound) :]),
        keywords=frozenset(each.arg for each in node.args.kwonlyargs),
        required=frozenset(
            each.arg for each in all_positional[int(is_bound) : required_count]
        ).union(
            each_argument.arg
            for each_argument, each_default in zip(
                node.args.kwonlyargs, node.args.kw_defaults, strict=True
            )
            if each_default is None
        ),
        takes_extra_positional=node.args.vararg is not None,
        takes_extra_keywords=node.args.kwarg is not None,
        is_async=isinstance(node, ast.AsyncFunctionDef),
    )


def _is_record(node: ast.ClassDef) -> bool:
    all_markers = {
        ast.unparse(each.func if isinstance(each, ast.Call) else each).split(".")[-1]
        for each in (*node.bases, *node.decorator_list)
    }
    return bool(all_markers & constants.ALL_RECORD_MARKERS)


def _record_constructor(node: ast.ClassDef) -> Signature:
    default_by_field = {
        each.target.id: each.value
        for each in node.body
        if isinstance(each, ast.AnnAssign) and isinstance(each.target, ast.Name)
    }
    return Signature(
        positional=tuple(default_by_field),
        keywords=frozenset(),
        required=frozenset(
            each_name
            for each_name, each_default in default_by_field.items()
            if each_default is None
        ),
        takes_extra_positional=False,
        takes_extra_keywords=False,
    )


def _statements(all_statements: Iterable[ast.stmt]) -> Iterator[ast.stmt]:
    for each_statement in all_statements:
        if not isinstance(each_statement, (ast.If, ast.Try, ast.With)):
            yield each_statement
            continue
        yield from _statements(
            [
                *each_statement.body,
                *getattr(each_statement, "orelse", ()),
                *chain.from_iterable(
                    each_handler.body
                    for each_handler in getattr(each_statement, "handlers", ())
                ),
            ]
        )


def _assigned_names(statement: ast.stmt) -> list[str]:
    all_targets: list[ast.expr] = []
    if isinstance(statement, ast.Assign):
        all_targets = statement.targets
    elif isinstance(statement, ast.AnnAssign):
        all_targets = [statement.target]
    return [
        each_node.id
        for each_target in all_targets
        for each_node in ast.walk(each_target)
        if isinstance(each_node, ast.Name)
    ]


def _bind(scope: Scope, statement: ast.stmt, is_class: bool) -> None:
    if isinstance(statement, (ast.Import, ast.ImportFrom)):
        scope.imported.update(
            each_alias.asname or each_alias.name for each_alias in statement.names
        )
    elif isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
        scope.functions[statement.name] = _function_signature(statement, is_class)
        scope.lines[statement.name] = statement.lineno
    elif isinstance(statement, ast.ClassDef):
        scope.classes[statement.name] = _read_class(statement)
        scope.lines[statement.name] = statement.lineno
    else:
        scope.lines.update(dict.fromkeys(_assigned_names(statement), statement.lineno))


def _read_scope(all_statements: Iterable[ast.stmt], is_class: bool) -> Scope:
    scope = Scope()
    for each_statement in _statements(all_statements):
        _bind(scope, each_statement, is_class)
    return scope


def _read_class(node: ast.ClassDef) -> Scope:
    scope = _read_scope(node.body, is_class=True)
    scope.bases = tuple(ast.unparse(each_base) for each_base in node.bases)
    if _is_record(node) and constants.CONSTRUCTOR_NAME not in scope.functions:
        scope.functions[constants.CONSTRUCTOR_NAME] = _record_constructor(node)
        scope.lines[constants.CONSTRUCTOR_NAME] = node.lineno
    return scope


def _name_reasons(before: Signature, after: Signature) -> Iterator[str]:
    for each_name in sorted(after.required - before.required):
        yield (
            f"{each_name} lost its default"
            if each_name in before.names
            else f"now requires {each_name}"
        )
    if not after.takes_extra_keywords:
        yield from (
            f"no longer takes {each_name}"
            for each_name in sorted(before.names - after.names)
        )
    if not after.takes_extra_positional:
        yield from (
            f"{each_name} moved to another position"
            for each_index, each_name in enumerate(before.positional)
            if each_name in after.names
            and after.positional[each_index : each_index + 1] != (each_name,)
        )


def _signature_reasons(before: Signature, after: Signature) -> Iterator[str]:
    if before.is_async != after.is_async:
        yield "changed between sync and async"
    yield from _name_reasons(before, after)
    if before.takes_extra_positional and not after.takes_extra_positional:
        yield "no longer takes extra positional arguments"
    if before.takes_extra_keywords and not after.takes_extra_keywords:
        yield "no longer takes extra keyword arguments"


def _scope_breaks(
    before: Scope, after: Scope, prefix: str, scope_line: int
) -> Iterator[Break]:
    for each_name in filter(_is_public, before.lines):
        line = after.lines.get(each_name, scope_line)
        full_name = f"{prefix}{each_name}"
        if not after.has(each_name) and before.bases == after.bases:
            yield Break(line, full_name, "is gone")
        if each_name in before.functions and each_name in after.functions:
            yield from (
                Break(line, full_name, each_reason)
                for each_reason in _signature_reasons(
                    before.functions[each_name], after.functions[each_name]
                )
            )
        if each_name in before.classes and each_name in after.classes:
            yield from _scope_breaks(
                before.classes[each_name],
                after.classes[each_name],
                f"{full_name}.",
                line,
            )


def _is_required_call(call: ast.Call) -> bool:
    return any(
        each.arg == constants.REQUIRED_KEYWORD
        and isinstance(each.value, ast.Constant)
        and each.value.value is True
        for each in call.keywords
    )


def _call_by_flag(tree: ast.Module) -> dict[str, ast.Call]:
    return {
        each_argument.value: each_node
        for each_node in ast.walk(tree)
        if isinstance(each_node, ast.Call)
        and isinstance(each_node.func, ast.Attribute)
        and each_node.func.attr == constants.ADD_ARGUMENT_METHOD
        for each_argument in each_node.args
        if isinstance(each_argument, ast.Constant)
        and isinstance(each_argument.value, str)
        and each_argument.value.startswith("-")
    }


def _flag_breaks(before: ast.Module, after: ast.Module) -> Iterator[Break]:
    prior_call_by_flag = _call_by_flag(before)
    call_by_flag = _call_by_flag(after)
    for each_flag in prior_call_by_flag:
        if each_flag not in call_by_flag:
            yield Break(1, each_flag, "is gone")
    for each_flag, each_call in call_by_flag.items():
        prior_call = prior_call_by_flag.get(each_flag)
        if _is_required_call(each_call) and not (
            prior_call and _is_required_call(prior_call)
        ):
            yield Break(each_call.lineno, each_flag, "is now required")


def breaks_between(prior_text: str, text: str) -> tuple[Break, ...]:
    """Return each change that stops a caller of the prior version.

    Args:
        prior_text: The file as outside callers use it today.
        text: The file after the change.

    Returns:
        One entry for each removed or incompatible name and flag.
    """
    before = ast.parse(prior_text)
    after = ast.parse(text)
    return (
        *_scope_breaks(
            _read_scope(before.body, is_class=False),
            _read_scope(after.body, is_class=False),
            "",
            1,
        ),
        *_flag_breaks(before, after),
    )
