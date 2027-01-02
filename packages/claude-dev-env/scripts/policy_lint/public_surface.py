"""Report a change that breaks code outside this repository.

::

    outside-callers.json lists scripts/cde_lint.py, and the change turns
    def read(path, *, limit=10)  into  def read(path, limit)   read limit is now required
    def read(path)               into  def _read(path)         read is gone
    add_argument("--base")       into  add_argument("--from")  --base is gone

The list as it stood before the change decides, so one change cannot both
retire a name and remove it. Only names without a leading underscore count.

A Python file is read without running it. These pass unseen: a flag spelled
through a constant, a positional command argument, what a flag accepts, a new
required flag in a loop or helper when the change also adds a subcommand, an
import the file also uses unless ``__all__`` lists it, an attribute set on
``self``, the constructor of a base from another file, and the shape of printed
output. Any other member has to sit in its class or in a base in the same file.
A file in another language is only held in place.
"""

from __future__ import annotations

import ast
import json
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import PurePosixPath
from typing import NamedTuple

from .config import constants
from .model import Diagnostic, DocumentSet, Location, Severity

Function = ast.FunctionDef | ast.AsyncFunctionDef
Definition = Function | ast.ClassDef
Scope = ast.Module | ast.ClassDef
Assignment = ast.Assign | ast.AnnAssign
Literal = ast.Constant | ast.JoinedStr | ast.Tuple | ast.List | ast.Dict | ast.Set
Readable = Definition | Literal
Break = tuple[int, str]


class Shape(NamedTuple):
    """How a function may be called, without the object it is called on."""

    all_places: list[str]
    all_names: set[str]
    all_required: set[str]
    takes_self: bool
    has_more_places: bool
    has_more_names: bool


class Option(NamedTuple):
    """One flag or subcommand, under every spelling it is registered with.

    ``command`` is empty on the main parser, and None when the parser is a
    parameter or a loop variable, so it could be any of them.
    """

    method: str
    all_names: list[str]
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

    The writing half of a property comes out as ``name setter``.
    """
    for each_node in ast.iter_child_nodes(scope):
        if isinstance(each_node, Definition):
            own_prefix = f"{each_node.name}."
            all_halves = (
                each for each in _markers(each_node) if each.startswith(own_prefix)
            )
            yield next(all_halves, each_node.name).replace(".", " "), each_node
        elif isinstance(each_node, ast.alias):
            yield each_node.asname or each_node.name.partition(".")[0], each_node
        elif isinstance(each_node, Assignment):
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


def _shape(node: Function) -> Shape:
    """Read how a function may be called. ``argument 1`` can be filled by place only."""
    arguments = node.args
    all_places = [each.arg for each in (*arguments.posonlyargs, *arguments.args)]
    all_defaults = [None] * (
        len(all_places) - len(arguments.defaults)
    ) + arguments.defaults
    is_bound = not constants.ALL_BOUND_NAMES.isdisjoint(all_places[:1])
    takes_self = all_places[:1] == ["self"]
    for each_index in range(is_bound, len(arguments.posonlyargs)):
        all_places[each_index] = f"argument {each_index + 1 - is_bound}"
    default_by_name = dict(zip(all_places, all_defaults, strict=True))
    for each_argument, each_default in zip(
        arguments.kwonlyargs, arguments.kw_defaults, strict=True
    ):
        default_by_name[each_argument.arg] = each_default
    all_passable = [*default_by_name][is_bound:]
    return Shape(
        all_places=all_places[is_bound:],
        all_names={each for each in all_passable if each.isidentifier()},
        all_required={each for each in all_passable if default_by_name[each] is None},
        takes_self=takes_self,
        has_more_places=arguments.vararg is not None,
        has_more_names=arguments.kwarg is not None,
    )


def _refusals(
    after: Shape, before: Shape, count: int, all_named: set[str]
) -> list[str]:
    """Say why a call is refused, or which place now feeds another name.

    The call fills ``count`` places and passes ``all_named`` by name, where empty
    text is a name that neither version has.
    """
    all_filled = after.all_places[:count]
    all_lost = []
    for each_index in range(count):
        was, now = (
            each.all_places[each_index]
            if each_index < len(each.all_places)
            else "*args"
            for each in (before, after)
        )
        is_renamed = was != now and was in before.all_names and now in after.all_names
        if is_renamed or (now == "*args" and not after.has_more_places):
            place = "" if was == "*args" else f" at place {each_index + 1}"
            all_lost.append(f"{was}{place} is gone")
    if all_lost:
        return all_lost
    for each_name in sorted(all_named):
        if each_name in after.all_names.intersection(all_filled):
            place = all_filled.index(each_name) + 1
            all_lost.append(f"{each_name} by name beside argument {place} is gone")
        elif each_name not in after.all_names and not after.has_more_names:
            all_lost.append(
                f"{each_name} by name is gone" if each_name else "**kwargs is gone"
            )
    all_given = {*all_filled, *(all_named & after.all_names)}
    all_missing = sorted(after.all_required - all_given)
    return all_lost or [f"{each_name} is now required" for each_name in all_missing]


def _call_breaks(prior: ast.AST, node: ast.AST) -> Iterator[str]:
    """Yield why Python refuses a call now that suits the prior version."""
    if _use(prior) != _use(node):
        yield f"{_use(prior)} is gone"
    if isinstance(prior, Function) and isinstance(node, Function):
        before, after = _shape(prior), _shape(node)
        if after.takes_self and not before.takes_self:
            yield "self is now required"
        most_places = max(len(before.all_places), len(after.all_places)) + 1
        all_texts = []
        for each_count in range(most_places + 1) if before != after else ():
            all_needed = before.all_required.difference(before.all_places[:each_count])
            for each_name in (None, "", *sorted(before.all_names | after.all_names)):
                all_named = all_needed | ({each_name} - {None})
                if not _refusals(before, before, each_count, all_named):
                    all_texts += _refusals(after, before, each_count, all_named)
        yield from dict.fromkeys(all_texts)


def _scope_breaks(before: Scope, after: Scope, prefix: str) -> Iterator[Break]:
    node_by_name = _node_by_name(after)
    prior_by_name = _node_by_name(before)
    all_own_names = {getattr(each, "id", None) for each in ast.walk(before)}
    all_exports = ast.walk(prior_by_name.get(constants.EXPORTS_NAME, ast.Module()))
    all_own_names -= {getattr(each, "value", None) for each in all_exports}
    for each_name, each_prior in prior_by_name.items():
        node = node_by_name.get(each_name)
        is_reused = isinstance(each_prior, ast.alias) and each_name in all_own_names
        is_kept_constructor = node and each_name == constants.CONSTRUCTOR_NAME
        is_private = each_name.startswith("_") and not is_kept_constructor
        name, _, half = each_name.partition(" ")
        is_kept_half = node or not isinstance(node_by_name.get(name), Function)
        if is_reused or is_private or (half and is_kept_half):
            continue
        line = getattr(node or after, "lineno", 1)
        if node is None and "*" not in node_by_name:
            yield line, f"{prefix}{each_name} is gone"
        elif isinstance(each_prior, ast.ClassDef) and isinstance(node, ast.ClassDef):
            yield from _scope_breaks(each_prior, node, f"{prefix}{each_name}.")
        elif isinstance(each_prior, Definition) and isinstance(node, Readable):
            for each_text in _call_breaks(each_prior, node):
                yield line, f"{prefix}{each_name} {each_text}"


def _command(node: ast.AST | None, command_by_parser: dict[str, str]) -> str | None:
    """Return the subcommand that a parser, or a group of its flags, belongs to."""
    if not isinstance(node, ast.Call):
        is_parser = isinstance(node, ast.Name | ast.Attribute)
        return command_by_parser.get(ast.unparse(node)) if is_parser else None
    method = getattr(node.func, "attr", None)
    if (method or getattr(node.func, "id", "")).endswith(constants.PARSER_CLASS):
        return ""
    parent = _command(node.func.value, command_by_parser) if method else None
    if method != constants.ADD_PARSER_METHOD:
        return parent
    name = ast.unparse(node.args[0]) if node.args else ""
    is_loop_variable = name.isidentifier() and name.islower()
    return None if is_loop_variable else f"{parent or ''} {name}"


def _options(node: ast.AST, command_by_parser: dict[str, str]) -> Iterator[Option]:
    """Yield each flag and subcommand in source order. An unreadable name is empty."""
    if isinstance(node, Function):
        all_arguments = [
            each for each in ast.walk(node.args) if isinstance(each, ast.arg)
        ]
        all_hidden = {each.arg for each in all_arguments}
        command_by_parser = {
            each_parser: each_command
            for each_parser, each_command in command_by_parser.items()
            if each_parser not in all_hidden
        }
    elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
        command_by_parser.pop(node.id, None)
    method = getattr(getattr(node, "func", None), "attr", None)
    if method in constants.ALL_COMMAND_LINE_METHODS:
        all_names = [
            str(each.value) if isinstance(each, ast.Constant) else ""
            for each in node.args
        ]
        if method != constants.ADD_PARSER_METHOD:
            all_names = [each for each in all_names if each[:1] in {"", "-"}]
        is_required = constants.REQUIRED_FLAG in map(ast.unparse, node.keywords)
        if all_names:
            command = _command(node, command_by_parser)
            yield Option(method, all_names, command, is_required)
    made = getattr(node, "value", None) if isinstance(node, Assignment) else None
    command = _command(made, command_by_parser)
    for each_child in ast.iter_child_nodes(node):
        yield from _options(each_child, command_by_parser)
    if command is not None:
        for each_target in getattr(node, "targets", None) or [node.target]:
            command_by_parser[ast.unparse(each_target)] = command


def _commands_by_name(
    all_options: list[Option],
) -> defaultdict[tuple[str, str], Counter[str | None]]:
    commands_by_name = defaultdict(Counter)
    for each_option in all_options:
        for each_name in each_option.all_names:
            commands_by_name[each_option.method, each_name][each_option.command] += 1
    return commands_by_name


def _is_supplied(option: Option, all_prior: list[Option], all_gone: set[str]) -> bool:
    """Tell whether every old call already passes a required flag in some spelling."""
    for each_prior in all_prior:
        all_kept = {*each_prior.all_names} - (all_gone - {*option.all_names})
        is_same = each_prior.command in {option.command, None} or option.command is None
        if (
            each_prior.is_required
            and is_same
            and all_kept
            and all_kept <= {*option.all_names}
        ):
            return True
    return False


def _option_breaks(before: ast.Module, after: ast.Module) -> Iterator[str]:
    """Yield each flag or subcommand that is gone or newly required.

    One found under an unknown command stands in for any that is lost.
    """
    all_prior, all_options = list(_options(before, {})), list(_options(after, {}))
    prior_by_name, commands_by_name = map(_commands_by_name, (all_prior, all_options))
    all_gone = {}
    for (each_method, each_name), each_prior in prior_by_name.items():
        unread = each_method, ""
        found = commands_by_name[unread] - prior_by_name.get(unread, Counter())
        found += commands_by_name[each_method, each_name] - each_prior
        for each_command in each_prior - commands_by_name[each_method, each_name]:
            all_places = {*found} if each_command is None else {each_command, None}
            if each_name and all_places.isdisjoint(found):
                all_gone[each_name] = f"{each_name} is gone"
    yield from all_gone.values()
    all_old_commands, all_commands = (
        {
            each.command
            for each in each_side
            if each.method == constants.ADD_PARSER_METHOD
        }
        for each_side in (all_prior, all_options)
    )
    all_new = all_commands - all_old_commands
    for each_option in all_options:
        command = each_option.command
        is_new = bool(all_new) if command is None else command in all_new
        is_tighter = each_option.is_required and not is_new
        if is_tighter and not _is_supplied(each_option, all_prior, {*all_gone}):
            name = "/".join(each_option.all_names) or constants.UNREAD_FLAG
            yield f"{name} is now required"


def breaks_between(prior_text: str, text: str) -> Iterator[Break]:
    """Yield each change that stops a caller of the prior version.

    Args:
        prior_text: The file as outside callers use it today.
        text: The file after the change.

    Yields:
        The line and text of each removed or incompatible name and flag.
    """
    before, after = ast.parse(prior_text), ast.parse(text)
    if any(each in prior_text + text for each in constants.ALL_COMMAND_LINE_METHODS):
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
