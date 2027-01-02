"""Report a change that breaks code outside this repository.

::

    outside-callers.json lists scripts/cde_lint.py, and the change turns
    def read(path, *, limit=10)  into  def read(path, limit)   read limit is now required
    def read(path)               into  def _read(path)         read is gone
    add_argument("--base")       into  add_argument("--from")  --base is gone

The list as it stood before the change decides, so one change cannot both
retire a name and remove it. Only names without a leading underscore count.

A Python file is read without running it. These pass unseen: a flag spelled
through a constant, a positional command argument, a new required flag of a
subcommand made in a loop or a helper, the constructor of a base from another
file, and the shape of printed output. Any other member has to sit in its class
or in a base in the same file. A file in another language is only held in place.
"""

from __future__ import annotations

import ast
import json
from collections import defaultdict
from collections.abc import Iterator
from pathlib import PurePosixPath

from .config import constants
from .model import Diagnostic, DocumentSet, Location, Severity

Function = ast.FunctionDef | ast.AsyncFunctionDef
Definition = Function | ast.ClassDef
Scope = ast.Module | ast.ClassDef
Literal = ast.Constant | ast.JoinedStr | ast.Tuple | ast.List | ast.Dict | ast.Set
Readable = Definition | Literal
Break = tuple[int, str]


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
    """Yield each name a scope defines, assigns or imports, with its node."""
    for each_node in ast.iter_child_nodes(scope):
        if isinstance(each_node, Definition):
            own_prefix = f"{each_node.name}."
            if not any(each.startswith(own_prefix) for each in _markers(each_node)):
                yield each_node.name, each_node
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


def _ways(node: Function, unnamed_count: int) -> tuple[set[str], dict[str, str]]:
    """Return what a caller must pass, and each way to pass it with its wider way.

    One version takes the first ``unnamed_count`` by place only, so number those.
    """
    arguments = node.args
    all_names = [each.arg for each in (*arguments.posonlyargs, *arguments.args)]
    is_bound = not constants.ALL_BOUND_NAMES.isdisjoint(all_names[:1])
    all_required = {"self"}.intersection(all_names[:1])
    for each_parameter, each_default in zip(
        arguments.kwonlyargs, arguments.kw_defaults, strict=True
    ):
        if each_default is None:
            all_required.add(each_parameter.arg)
    all_extras = {"*args": arguments.vararg, "**kwargs": arguments.kwarg}
    wider_by_way = {each: each for each in all_extras if all_extras[each]}
    for each_index, each_name in enumerate(all_names[is_bound:], is_bound):
        place = each_index + 1 - is_bound
        name = f"argument {place}" if each_index < unnamed_count else each_name
        wider_by_way[f"{name} at place {place}"] = "*args"
        if each_index < len(all_names) - len(arguments.defaults):
            all_required.add(name)
    for each_parameter in (*arguments.args, *arguments.kwonlyargs):
        if each_parameter.arg not in constants.ALL_BOUND_NAMES:
            wider_by_way[f"{each_parameter.arg} by name"] = "**kwargs"
    return all_required, wider_by_way


def _call_breaks(prior: ast.AST, node: ast.AST) -> Iterator[str]:
    if _use(prior) != _use(node):
        yield f"{_use(prior)} is gone"
    if isinstance(prior, Function) and isinstance(node, Function):
        unnamed_count = max(len(each.args.posonlyargs) for each in (prior, node))
        all_prior_required, wider_by_way = _ways(prior, unnamed_count)
        all_required, all_ways = _ways(node, unnamed_count)
        for each_name in sorted(all_required - all_prior_required):
            yield f"{each_name} is now required"
        for each_way in wider_by_way.items():
            if all_ways.keys().isdisjoint(each_way):
                yield f"{each_way[0]} is gone"


def _scope_breaks(before: Scope, after: Scope, prefix: str) -> Iterator[Break]:
    node_by_name = _node_by_name(after)
    all_read_names = {getattr(each, "id", None) for each in ast.walk(before)}
    for each_name, each_prior in _node_by_name(before).items():
        node = node_by_name.get(each_name)
        is_reused = isinstance(each_prior, ast.alias) and each_name in all_read_names
        is_kept_constructor = node and each_name == constants.CONSTRUCTOR_NAME
        if is_reused or (each_name.startswith("_") and not is_kept_constructor):
            continue
        line = getattr(node or after, "lineno", 1)
        if node is None and "*" not in node_by_name:
            yield line, f"{prefix}{each_name} is gone"
        elif isinstance(each_prior, ast.ClassDef) and isinstance(node, ast.ClassDef):
            yield from _scope_breaks(each_prior, node, f"{prefix}{each_name}.")
        elif isinstance(each_prior, Definition) and isinstance(node, Readable):
            for each_text in _call_breaks(each_prior, node):
                yield line, f"{prefix}{each_name} {each_text}"


def _options(tree: ast.Module) -> defaultdict[tuple[str, str], list[str]]:
    """Map each method and flag or subcommand to the parser of each required use.

    An optional use maps to empty text, and so does a name that is not text.
    """
    parsers_by_option = defaultdict(list)
    for each_node in ast.walk(tree):
        method = getattr(getattr(each_node, "func", None), "attr", None)
        if method in constants.ALL_COMMAND_LINE_METHODS:
            all_keywords = map(ast.unparse, each_node.keywords)
            is_required = constants.REQUIRED_FLAG in all_keywords
            parser = ast.unparse(each_node.func.value) if is_required else ""
            for each_name in each_node.args:
                is_text = isinstance(each_name, ast.Constant)
                name = str(each_name.value) if is_text else ""
                if method == constants.ADD_PARSER_METHOD or name[:1] in {"", "-"}:
                    parsers_by_option[method, name].append(parser)
    return parsers_by_option


def _option_breaks(before: ast.Module, after: ast.Module) -> Iterator[str]:
    prior_by_option, parsers_by_option = _options(before), _options(after)
    has_commands = constants.ADD_PARSER_METHOD in dict(parsers_by_option.keys())
    all_old_parsers = (
        set() if has_commands else set().union(*parsers_by_option.values())
    )
    all_new_parsers = {""}
    for each_node in ast.walk(after) if has_commands else ():
        if isinstance(each_node, ast.Assign) and isinstance(each_node.value, ast.Call):
            made = constants.PARSER_PATTERN.match(ast.unparse(each_node.value))
            command = (constants.ADD_PARSER_METHOD, made and made[1])
            is_known = made and (made[1] is None or command in prior_by_option)
            all_made = all_old_parsers if is_known else all_new_parsers
            all_made.update(map(ast.unparse, each_node.targets))
    all_old_parsers -= all_new_parsers
    for each_option in prior_by_option | parsers_by_option:
        method, name = each_option
        all_prior = prior_by_option[each_option]
        all_uses = parsers_by_option[each_option]
        all_unread = parsers_by_option[method, ""]
        if len(all_prior) > len(all_uses):
            if name and len(all_unread) <= len(prior_by_option[method, ""]):
                yield f"{name} is gone"
            continue
        is_new = not all_prior and not all_old_parsers.isdisjoint(all_uses)
        if is_new or all_prior.count("") > all_uses.count(""):
            yield f"{name or constants.UNREAD_FLAG} is now required"


def breaks_between(prior_text: str, text: str) -> Iterator[Break]:
    """Yield each change that stops a caller of the prior version.

    Args:
        prior_text: The file as outside callers use it today.
        text: The file after the change.

    Yields:
        The line and text of each removed or incompatible name and flag.
    """
    before, after = ast.parse(prior_text), ast.parse(text)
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
