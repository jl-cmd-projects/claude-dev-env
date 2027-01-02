"""Report a change that breaks code outside this repository.

::

    outside-callers.json lists scripts/cde_lint.py, and the change turns
    def read(path, *, limit=10)  into  def read(path, limit)   read limit is now required
    def read(path)               into  def _read(path)         read is gone
    add_argument("--base")       into  add_argument("--from")  --base is gone

The list as it stood before the change decides, so one change cannot both
retire a name and remove it. Only names without a leading underscore count.

A Python file is read without running it. These pass unseen: a flag spelled
through a constant, a flag moved by a loop or helper or between subcommands that
are not plain text, a positional command argument, what a flag accepts, an import
the file also uses unless ``__all__`` lists it, an attribute set on ``self``, a
property made by a call, the constructor of a base from another file, and the
shape of printed output. Any other member has to sit in its class or in a base in
the same file. A file in another language is only held in place.
"""

from __future__ import annotations

import ast
import json
from collections import Counter
from collections.abc import Iterator
from pathlib import PurePosixPath
from typing import NamedTuple

from .config import constants
from .model import Diagnostic, DocumentSet, Location, Severity

Function = ast.FunctionDef | ast.AsyncFunctionDef
Definition = Function | ast.ClassDef
Scope = ast.Module | ast.ClassDef
Literal = ast.Constant | ast.JoinedStr | ast.Tuple | ast.List | ast.Dict | ast.Set
Readable = Definition | Literal
Break = tuple[int, str]


class Option(NamedTuple):
    """One flag or subcommand, under every spelling it is registered with."""

    all_names: tuple[str, ...]
    command: str | None
    is_required: bool


def _markers(node: ast.AST) -> list[str]:
    all_markers = (*getattr(node, "bases", ()), *getattr(node, "decorator_list", ()))
    return [ast.unparse(each) for each in all_markers]


def _inherit_members(tree: ast.Module) -> None:
    """Put what each class inherits from this file ahead of its own members."""
    body_by_name: dict[str, list[ast.stmt]] = {}
    for each_class in tree.body:
        if isinstance(each_class, ast.ClassDef):
            for each_base in map(ast.unparse, each_class.bases):
                each_class.body = body_by_name.get(each_base, []) + each_class.body
            body_by_name[each_class.name] = each_class.body


def _bindings(scope: ast.AST) -> Iterator[tuple[str, ast.AST]]:
    """Yield each name a scope defines, assigns or imports, with its node.

    The writing half of a property comes out as ``name.setter``.
    """
    for each_node in ast.iter_child_nodes(scope):
        if isinstance(each_node, Definition):
            own_prefix = f"{each_node.name}."
            all_markers = _markers(each_node)
            all_halves = [each for each in all_markers if each.startswith(own_prefix)]
            yield (all_halves or [each_node.name])[0], each_node
        elif isinstance(each_node, ast.alias):
            yield each_node.asname or each_node.name.partition(".")[0], each_node
        elif isinstance(each_node, ast.Assign | ast.AnnAssign):
            all_targets = getattr(each_node, "targets", None) or [each_node.target]
            for each_target in all_targets:
                for each_name in ast.walk(each_target):
                    if isinstance(getattr(each_name, "ctx", None), ast.Store):
                        assigned = each_node.value if each_name is each_target else None
                        yield getattr(each_name, "id", "_"), assigned or each_name
        elif not isinstance(each_node, ast.expr):
            if getattr(each_node, "module", None) != "__future__":
                yield from _bindings(each_node)


def _node_by_name(scope: Scope) -> dict[str, ast.AST]:
    """Map each name to its definition, else to its last import or value.

    A class that defines no constructor gets the one Python writes for it.
    """
    all_bindings = list(_bindings(scope))
    all_bindings.sort(
        key=lambda each: isinstance(each[1], Definition) - isinstance(each[1], Literal)
    )
    node_by_name = dict(all_bindings)
    all_markers = _markers(scope)
    is_record = any(map(constants.RECORD_MARKER_PATTERN.match, all_markers))
    if isinstance(scope, ast.ClassDef) and (is_record or not all_markers):
        all_members = map(ast.unparse, scope.body if is_record else ())
        all_parameters = [
            f"{each_field[1]}=None" if each_field[2] else each_field[1]
            for each_field in map(constants.FIELD_PATTERN.match, all_members)
            if each_field
        ]
        if all_parameters and constants.KEYWORD_ONLY in "".join(all_markers):
            all_parameters.insert(0, "*")
        text = f"def __init__(self, {', '.join(all_parameters)}): ..."
        constructor = ast.parse("\n" * (scope.lineno - 1) + text).body[0]
        node_by_name.setdefault(constants.CONSTRUCTOR_NAME, constructor)
    return node_by_name


def _use(node: ast.AST) -> str:
    is_property = any(each.endswith("property") for each in _markers(node))
    if is_property or isinstance(node, Literal):
        return "plain read"
    return "awaited call" if isinstance(node, ast.AsyncFunctionDef) else "plain call"


def _shape(arguments: ast.arguments) -> tuple[list[str], list[str], set[str]]:
    """Return the bound object, each place, and what a caller must pass.

    A place that no name can fill is called ``argument 1``.
    """
    all_places = [each.arg for each in (*arguments.posonlyargs, *arguments.args)]
    all_bound = [each for each in all_places[:1] if each in constants.ALL_BOUND_NAMES]
    required_count = len(all_places) - len(arguments.defaults)
    for each_index in range(len(all_bound), len(arguments.posonlyargs)):
        all_places[each_index] = f"argument {each_index + 1 - len(all_bound)}"
    all_required = {*all_places[:required_count]}.difference(all_bound)
    for each_argument, each_default in zip(
        arguments.kwonlyargs, arguments.kw_defaults, strict=True
    ):
        if each_default is None:
            all_required.add(each_argument.arg)
    return all_bound, all_places[len(all_bound) :], all_required


def _signature_breaks(before: ast.arguments, after: ast.arguments) -> Iterator[str]:
    """Yield why Python refuses a call, or feeds it to another name, by places filled."""
    all_old_bound, all_old_places, all_old_required = _shape(before)
    all_bound, all_places, all_required = _shape(after)
    all_old_names, all_names = (
        {each.arg for each in (*each_side.args, *each_side.kwonlyargs)}
        - constants.ALL_BOUND_NAMES
        for each_side in (before, after)
    )
    if all_bound == ["self"] != all_old_bound:
        yield "self is now required"
    all_passable = all_old_names | ({"", *all_names} if before.kwarg else set())
    last_count = len(all_old_places)
    if before.vararg:
        last_count = max(last_count, len(all_places)) + 1
    is_moved = False
    for each_count in range(last_count + 1):
        if each_count:
            was, now = (
                [*each_side, *["*args"] * each_count][each_count - 1]
                for each_side in (all_old_places, all_places)
            )
            is_renamed = was != now and was in all_old_names and now in all_names
            if is_renamed or (now == "*args" and not after.vararg):
                is_moved = True
                place = "" if was == "*args" else f" at place {each_count}"
                yield f"{was}{place} is gone"
        all_needed = all_old_required.difference(all_old_places[:each_count])
        if is_moved or not all_needed <= all_old_names:
            continue
        all_filled = all_places[:each_count]
        all_lost = set()
        for each_name in sorted(all_passable.difference(all_old_places[:each_count])):
            if each_name in all_filled:
                place = f" beside argument {all_filled.index(each_name) + 1}"
            elif each_name in all_names or after.kwarg:
                continue
            else:
                place = ""
            all_lost.add(each_name)
            yield (
                f"{each_name} by name{place} is gone"
                if each_name
                else "**kwargs is gone"
            )
        if all_needed.isdisjoint(all_lost):
            for each_name in sorted(all_required.difference(all_filled, all_needed)):
                yield f"{each_name} is now required"


def _call_breaks(prior: ast.AST, node: ast.AST) -> Iterator[str]:
    if _use(prior) != _use(node):
        yield f"{_use(prior)} is gone"
    if isinstance(prior, Function) and isinstance(node, Function):
        yield from dict.fromkeys(_signature_breaks(prior.args, node.args))


def _scope_breaks(before: Scope, after: Scope, prefix: str) -> Iterator[Break]:
    node_by_name, prior_by_name = _node_by_name(after), _node_by_name(before)
    all_own_names, all_exports = set(), set()
    for each_statement in before.body:
        all_nodes = [*ast.walk(each_statement)]
        all_ids = {getattr(each, "id", None) for each in all_nodes}
        all_own_names |= all_ids
        if constants.EXPORTS_NAME in all_ids:
            all_exports |= {getattr(each, "value", None) for each in all_nodes}
    for each_name, each_prior in prior_by_name.items():
        node = node_by_name.get(each_name)
        is_reused = each_name in all_own_names - all_exports
        is_reused = is_reused and isinstance(each_prior, ast.alias)
        is_kept_constructor = node and each_name == constants.CONSTRUCTOR_NAME
        if is_reused or (each_name.startswith("_") and not is_kept_constructor):
            continue
        name, _, half = each_name.partition(".")
        if half and (node or not isinstance(node_by_name.get(name), Function)):
            continue
        line = getattr(node or after, "lineno", 1)
        if node is None and "*" not in node_by_name:
            yield line, f"{prefix}{each_name.replace('.', ' ')} is gone"
        elif isinstance(each_prior, ast.ClassDef) and isinstance(node, ast.ClassDef):
            yield from _scope_breaks(each_prior, node, f"{prefix}{each_name}.")
        elif isinstance(each_prior, Definition) and isinstance(node, Readable):
            for each_text in _call_breaks(each_prior, node):
                yield line, f"{prefix}{each_name} {each_text}"


def _command(node: ast.AST | None, command_by_parser: dict[str, str]) -> str | None:
    """Return the subcommand a parser belongs to, empty for the main parser.

    None could be any of them: a parameter, a loop variable, a subcommand that is
    not plain text, or a parser without help, which others take as a parent.
    """
    if isinstance(node, ast.Name | ast.Attribute):
        return command_by_parser.get(ast.unparse(node))
    if not isinstance(node, ast.Call):
        return None
    method = getattr(node.func, "attr", getattr(node.func, "id", ""))
    if method.endswith(constants.PARSER_CLASS):
        return None if constants.NO_HELP in map(ast.unparse, node.keywords) else ""
    if method != constants.ADD_PARSER_METHOD:
        return _command(getattr(node.func, "value", None), command_by_parser)
    is_text = node.args and isinstance(node.args[0], ast.Constant)
    return str(node.args[0].value) if is_text else None


def _options(node: ast.AST, command_by_parser: dict[str, str]) -> Iterator[Option]:
    """Yield the spellings, subcommand and need of each flag, in source order.

    A subcommand comes out too. An unreadable flag is ``-``, a subcommand empty.
    """
    if isinstance(node, Function | ast.Lambda):
        command_by_parser = dict(command_by_parser)
    elif isinstance(node, ast.arg):
        command_by_parser.pop(node.arg, None)
    elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
        command_by_parser.pop(node.id, None)
    method = getattr(getattr(node, "func", None), "attr", None)
    if method in constants.ALL_COMMAND_LINE_METHODS:
        dash = "" if method == constants.ADD_PARSER_METHOD else "-"
        all_texts = [
            str(each.value) if isinstance(each, ast.Constant) else dash
            for each in node.args
        ]
        all_names = tuple(each for each in all_texts if each.startswith(dash))
        is_required = constants.REQUIRED_FLAG in map(ast.unparse, node.keywords)
        if all_names:
            yield Option(all_names, _command(node, command_by_parser), is_required)
    is_assignment = isinstance(node, ast.Assign | ast.AnnAssign)
    command = _command(node.value, command_by_parser) if is_assignment else None
    for each_child in ast.iter_child_nodes(node):
        yield from _options(each_child, command_by_parser)
    if command is not None:
        for each_target in getattr(node, "targets", None) or [node.target]:
            command_by_parser[ast.unparse(each_target)] = command


def _is_supplied(option: Option, all_lost: list[Option], all_gone: set[str]) -> bool:
    """Tell whether each old command line with a flag like this had to pass it."""
    is_supplied_by_command: dict[str | None, bool] = {}
    for each_lost in all_lost:
        if not {*each_lost.all_names}.isdisjoint(option.all_names):
            is_kept = {*each_lost.all_names} - all_gone <= {*option.all_names}
            is_supplied_by_command[each_lost.command] = is_supplied_by_command.get(
                each_lost.command, False
            ) or (each_lost.is_required and is_kept)
    if option.command is None:
        return bool(is_supplied_by_command) and all(is_supplied_by_command.values())
    is_supplied_by_any = is_supplied_by_command.get(None, False)
    return is_supplied_by_command.get(option.command, is_supplied_by_any)


def _option_breaks(before: ast.Module, after: ast.Module) -> Iterator[str]:
    """Yield each flag or subcommand that is gone or newly required.

    One found under an unknown command stands in for any that is lost.
    """
    prior_options, options = (Counter(_options(each, {})) for each in (before, after))
    prior_uses, uses = (
        Counter(
            (each_name, each_option.command)
            for each_option in each_side.elements()
            for each_name in each_option.all_names
        )
        for each_side in (prior_options, options)
    )
    all_added = uses - prior_uses
    all_gone = {}
    for each_name, each_command in prior_uses - uses:
        unread = "-" if each_name.startswith("-") else ""
        all_found = {each[1] for each in all_added if each[0] in {each_name, unread}}
        if each_command is not None:
            all_found &= {each_command, None}
        if each_name != unread and not all_found:
            all_gone[each_name] = f"{each_name} is gone"
    yield from all_gone.values()
    all_new = {each[1] for each in all_added if not each[0].startswith("-")}
    all_lost = [*(prior_options - options)]
    for each_option in options - prior_options:
        command = each_option.command
        is_new = bool(all_new) if command is None else command in all_new
        is_tighter = each_option.is_required and not is_new
        if is_tighter and not _is_supplied(each_option, all_lost, {*all_gone}):
            name = "/".join(each_option.all_names)
            yield f"{constants.UNREAD_FLAG if name == '-' else name} is now required"


def breaks_between(prior_text: str, text: str) -> Iterator[Break]:
    """Yield each change that stops a caller of the prior version.

    Args:
        prior_text: The file as outside callers use it today.
        text: The file after the change.

    Yields:
        The line and text of each removed or incompatible name and flag.
    """
    before, after = ast.parse(prior_text), ast.parse(text)
    both_texts = prior_text + text
    if any(each in both_texts for each in constants.ALL_COMMAND_LINE_METHODS):
        for each_text in _option_breaks(before, after):
            yield 1, each_text
    _inherit_members(before)
    _inherit_members(after)
    yield from _scope_breaks(before, after, "")


def outside_caller_diagnostics(document_set: DocumentSet) -> Iterator[Diagnostic]:
    """Yield one error for each break in a file that outside code uses.

    Args:
        document_set: The change to check.

    Yields:
        An error for the list or a listed file that is deleted or moved, and
        for each public name or flag an old caller loses.
    """
    list_path = PurePosixPath(constants.OUTSIDE_CALLERS_LIST_PATH)
    list_file = document_set.repository_root / list_path
    prior_by_path = {each.path: each.prior_text for each in document_set.documents}
    list_text = prior_by_path.get(list_path)
    if list_path not in prior_by_path and list_file.is_file():
        list_text = list_file.read_text(constants.UTF8_ENCODING)
    all_listed = json.loads(list_text or '{"files": {}}')["files"]
    retired_by_path = {list_path: []} | {
        PurePosixPath(constants.OUTSIDE_CALLERS_PACKAGE_PATH, each_file): each_texts
        for each_file, each_texts in all_listed.items()
    }
    all_gone = {*document_set.deleted_paths, *dict(document_set.renamed_paths)}
    all_breaks = [
        (each_path, 1, f"{each_path.name} is deleted or moved")
        for each_path in sorted(all_gone & retired_by_path.keys())
    ]
    for each_document in document_set.documents:
        path, prior_text = each_document.path, each_document.prior_text
        is_python = path.suffix == constants.PYTHON_SUFFIX
        if is_python and path in retired_by_path and prior_text is not None:
            all_found = breaks_between(prior_text, each_document.text)
            all_breaks.extend((path, *each_break) for each_break in all_found)
    for each_path, each_line, each_text in all_breaks:
        if each_text not in retired_by_path[each_path]:
            yield Diagnostic(
                constants.OUTSIDE_CALLERS_RULE_ID,
                Severity.ERROR,
                constants.OUTSIDE_CALLERS_MESSAGE.format(text=each_text),
                Location(each_path, each_line, 1),
            )
