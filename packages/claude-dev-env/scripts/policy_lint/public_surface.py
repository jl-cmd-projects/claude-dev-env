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
Options = defaultdict[tuple[str, str], list[str]]


def _markers(scope: ast.AST) -> set[str]:
    all_markers = (*getattr(scope, "bases", ()), *getattr(scope, "decorator_list", ()))
    return {*map(ast.unparse, all_markers)}


def _with_inherited_members(tree: ast.Module) -> ast.Module:
    """Put what each class inherits from this file ahead of its own members."""
    body_by_name: dict[str, list[ast.stmt]] = {}
    for each_class in tree.body:
        if isinstance(each_class, ast.ClassDef):
            for each_base in each_class.bases:
                all_inherited = body_by_name.get(ast.unparse(each_base), [])
                each_class.body = [*all_inherited, *each_class.body]
            body_by_name[each_class.name] = each_class.body
    return tree


def _bindings(scope: ast.AST) -> Iterator[tuple[str, ast.AST]]:
    """Yield each name a scope defines, assigns or imports, with its node."""
    for each_node in ast.iter_child_nodes(scope):
        if isinstance(each_node, Definition):
            if not any(map(constants.SETTER_PATTERN.search, _markers(each_node))):
                yield each_node.name, each_node
        elif isinstance(each_node, ast.alias):
            yield each_node.asname or each_node.name.partition(".")[0], each_node
        elif isinstance(each_node, ast.Assign | ast.AnnAssign):
            for each_target in getattr(each_node, "targets", None) or [
                each_node.target
            ]:
                for each_name in ast.walk(each_target):
                    if isinstance(getattr(each_name, "ctx", None), ast.Store):
                        assigned = each_node.value if each_name is each_target else None
                        yield getattr(each_name, "id", "_"), assigned or each_name
        elif (
            not isinstance(each_node, ast.expr)
            and getattr(each_node, "module", None) != constants.FUTURE_MODULE
        ):
            yield from _bindings(each_node)


def _constructor(record: ast.ClassDef) -> ast.stmt:
    """Write out the constructor a class gets when it defines none."""
    all_markers = _markers(record)
    all_fields = [
        ast.unparse(each_node)
        for each_node in record.body
        if isinstance(each_node, ast.AnnAssign) and all_markers
    ]
    all_parameters = [
        each_field.partition(":")[0]
        + ("" if constants.REQUIRED_FIELD_PATTERN.search(each_field) else "=None")
        for each_field in all_fields
        if not constants.NOT_PASSED_PATTERN.search(each_field)
    ]
    if all_parameters and constants.KEYWORD_ONLY in "".join(all_markers):
        all_parameters.insert(0, "*")
    text = f"def __init__({', '.join(['self', *all_parameters])}): ..."
    return ast.parse("\n" * (record.lineno - 1) + text).body[0]


def _node_by_name(scope: Scope) -> dict[str, ast.AST]:
    """Map each name to its definition, else its value, its import or its literal."""
    node_by_name = dict(
        sorted(
            _bindings(scope),
            key=lambda each: (
                isinstance(each[1], Definition),
                not isinstance(each[1], Literal),
                not isinstance(each[1], ast.alias),
            ),
        )
    )
    is_record = any(map(constants.RECORD_MARKER_PATTERN.match, _markers(scope)))
    if isinstance(scope, ast.ClassDef) and (is_record or not _markers(scope)):
        node_by_name.setdefault(constants.CONSTRUCTOR_NAME, _constructor(scope))
    return node_by_name


def _use(node: Definition) -> str:
    if any(each.endswith(constants.PROPERTY_SUFFIX) for each in _markers(node)):
        return constants.PLAIN_READ
    return constants.USE_BY_NODE_TYPE[type(node).__name__]


def _signature(node: Function, place_count: int) -> tuple[set[str], dict[str, str]]:
    """Return what a caller must pass, and each way to call with its wider way.

    The first ``place_count`` parameters are known by place, because one version
    takes them without a name.
    """
    arguments = node.args
    all_positional = [each.arg for each in (*arguments.posonlyargs, *arguments.args)]
    is_bound = not constants.ALL_BOUND_NAMES.isdisjoint(all_positional[:1])
    for each_index in range(is_bound, min(place_count, len(all_positional))):
        all_positional[each_index] = f"argument {each_index + 1 - is_bound}"
    all_required = {*all_positional[: len(all_positional) - len(arguments.defaults)]}
    for each_parameter, each_default in zip(
        arguments.kwonlyargs, arguments.kw_defaults, strict=True
    ):
        if each_default is None:
            all_required.add(each_parameter.arg)
    wider_by_way = {_use(node): _use(node)}
    if arguments.vararg:
        wider_by_way[constants.EXTRA_POSITIONAL] = constants.EXTRA_POSITIONAL
    if arguments.kwarg:
        wider_by_way[constants.EXTRA_KEYWORD] = constants.EXTRA_KEYWORD
    for each_number, each_name in enumerate(all_positional[is_bound:], 1):
        place = f"argument {each_number}"
        way = place if each_name == place else f"{each_name} as {place}"
        wider_by_way[way] = constants.EXTRA_POSITIONAL
    for each_parameter in (*arguments.args, *arguments.kwonlyargs):
        if each_parameter.arg not in constants.ALL_BOUND_NAMES:
            wider_by_way[f"{each_parameter.arg} by name"] = constants.EXTRA_KEYWORD
    return all_required - {constants.CLASS_PARAMETER}, wider_by_way


def _call_breaks(prior: Function, current: Function) -> Iterator[str]:
    place_count = max(len(prior.args.posonlyargs), len(current.args.posonlyargs))
    all_prior_required, wider_by_way = _signature(prior, place_count)
    all_required, all_ways = _signature(current, place_count)
    for each_name in sorted(all_required - all_prior_required):
        yield f"{each_name} is now required"
    for each_way, each_wider_way in wider_by_way.items():
        if each_way not in all_ways and each_wider_way not in all_ways:
            yield f"no longer takes {each_way}"


def _scope_breaks(
    before: Scope, after: Scope, prefix: str
) -> Iterator[tuple[int, str]]:
    node_by_name = _node_by_name(after)
    all_unread = {constants.CONSTRUCTOR_NAME} - node_by_name.keys()
    all_read_names = {getattr(each, "id", None) for each in ast.walk(before)}
    for each_name, each_prior in _node_by_name(before).items():
        is_private = (
            each_name.startswith("_") and each_name != constants.CONSTRUCTOR_NAME
        )
        is_import = isinstance(each_prior, ast.alias)
        is_reused = is_import and each_name in all_read_names
        if is_private or is_reused or each_name in all_unread:
            continue
        node = node_by_name.get(each_name)
        line = getattr(node or after, "lineno", 1)
        full_name = f"{prefix}{each_name}"
        if node is None and "*" not in node_by_name:
            yield line, f"{full_name} is gone"
        elif isinstance(each_prior, Definition) and isinstance(node, Literal):
            if _use(each_prior) != constants.PLAIN_READ:
                yield line, f"{full_name} no longer takes {_use(each_prior)}"
        elif isinstance(each_prior, Function) and isinstance(node, Function):
            for each_text in _call_breaks(each_prior, node):
                yield line, f"{full_name} {each_text}"
        elif isinstance(each_prior, ast.ClassDef) and isinstance(node, ast.ClassDef):
            yield from _scope_breaks(each_prior, node, f"{full_name}.")


def _options(tree: ast.Module) -> Options:
    """Map each method and flag or subcommand to the parser of each required use.

    An optional use maps to empty text, and so does a name that is not text::

        p.add_argument("--x")                 ("add_argument", "--x"): [""]
        p.add_argument("--x", required=True)  ("add_argument", "--x"): ["p"]
        p.add_argument(FLAG)                  ("add_argument", ""):    [""]
    """
    parsers_by_option: Options = defaultdict(list)
    for each_node in ast.walk(tree):
        method = getattr(getattr(each_node, "func", None), "attr", None)
        if method in constants.ALL_COMMAND_LINE_METHODS:
            all_keywords = [*map(ast.unparse, each_node.keywords)]
            is_required = constants.REQUIRED_FLAG in all_keywords
            parser = ast.unparse(each_node.func.value) if is_required else ""
            for each_name in each_node.args:
                is_text = isinstance(each_name, ast.Constant)
                name = str(each_name.value) if is_text else ""
                if method == constants.ADD_PARSER_METHOD or name[:1] in {"", "-"}:
                    parsers_by_option[method, name].append(parser)
    return parsers_by_option


def _known_parsers(tree: ast.Module, prior_by_option: Options) -> set[str]:
    """Name each variable that only holds a parser old callers already reach."""
    all_known: set[str] = set()
    all_others: set[str] = set()
    for each_node in ast.walk(tree):
        call = getattr(each_node, "value", None)
        if isinstance(each_node, ast.Assign) and isinstance(call, ast.Call):
            maker = ast.unparse(call.func).rpartition(".")[2]
            command = ast.unparse(call.args[0]).strip("'") if call.args else ""
            is_known = (
                maker.endswith(constants.ROOT_PARSER_SUFFIX)
                or (maker, command) in prior_by_option
            )
            all_names = all_known if is_known else all_others
            all_names.update(map(ast.unparse, each_node.targets))
    return all_known - all_others


def _option_breaks(before: ast.Module, after: ast.Module) -> Iterator[tuple[int, str]]:
    prior_by_option, parsers_by_option = _options(before), _options(after)
    has_commands = constants.ADD_PARSER_METHOD in {
        each for each, _ in parsers_by_option
    }
    all_known = _known_parsers(after, prior_by_option)
    for each_method, each_name in prior_by_option | parsers_by_option:
        all_prior = prior_by_option[each_method, each_name]
        all_uses = parsers_by_option[each_method, each_name]
        unread = (each_method, "")
        all_requiring = {*all_uses} - {""}
        is_new = not all_prior and (not has_commands or all_requiring & all_known)
        if len(all_prior) > len(all_uses):
            unread_growth = len(parsers_by_option[unread]) - len(
                prior_by_option[unread]
            )
            if each_name and unread_growth <= 0:
                yield 1, f"{each_name} is gone"
        elif all_prior.count("") > all_uses.count("") or (is_new and all_requiring):
            yield 1, f"{each_name or constants.UNREAD_FLAG} is now required"


def breaks_between(prior_text: str, text: str) -> Iterator[tuple[int, str]]:
    """Yield each change that stops a caller of the prior version.

    Args:
        prior_text: The file as outside callers use it today.
        text: The file after the change.

    Yields:
        The line and text of each removed or incompatible name and flag.
    """
    before, after = ast.parse(prior_text), ast.parse(text)
    yield from _option_breaks(before, after)
    yield from _scope_breaks(
        _with_inherited_members(before), _with_inherited_members(after), ""
    )


def _retired_by_path(document_set: DocumentSet) -> dict[PurePosixPath, list[str]]:
    list_path = PurePosixPath(constants.OUTSIDE_CALLERS_LIST_PATH)
    list_file = document_set.repository_root / list_path
    prior_by_path = {each.path: each.prior_text for each in document_set.documents}
    list_text = prior_by_path.get(list_path)
    if list_path not in prior_by_path and list_file.is_file():
        list_text = list_file.read_text(constants.UTF8_ENCODING)
    all_listed = json.loads(list_text or "{}").get(
        constants.OUTSIDE_CALLERS_FILES_KEY, {}
    )
    return {list_path: []} | {
        PurePosixPath(constants.OUTSIDE_CALLERS_PACKAGE_PATH, each_file): each_texts
        for each_file, each_texts in all_listed.items()
    }


def outside_caller_diagnostics(document_set: DocumentSet) -> Iterator[Diagnostic]:
    """Yield one error for each break in a file that outside code uses.

    Args:
        document_set: The change to check.

    Yields:
        An error for the list or a listed file that is deleted or moved, and
        for each public name or flag an old caller loses.
    """
    retired_by_path = _retired_by_path(document_set)
    all_gone = {*document_set.deleted_paths, *dict(document_set.renamed_paths)}
    all_breaks = [
        (each_path, 1, f"{each_path.name} is deleted or moved")
        for each_path in sorted(all_gone & retired_by_path.keys())
    ]
    for each_document in document_set.documents:
        path, prior_text = each_document.path, each_document.prior_text
        is_python = path.suffix == constants.PYTHON_SUFFIX
        if is_python and path in retired_by_path and prior_text is not None:
            for each_line, each_text in breaks_between(prior_text, each_document.text):
                all_breaks.append((path, each_line, each_text))
    for each_path, each_line, each_text in all_breaks:
        if each_text not in retired_by_path[each_path]:
            yield Diagnostic(
                constants.OUTSIDE_CALLERS_RULE_ID,
                Severity.ERROR,
                constants.OUTSIDE_CALLERS_MESSAGE.format(text=each_text),
                Location(each_path, each_line, 1),
            )
