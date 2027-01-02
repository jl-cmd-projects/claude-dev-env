"""Report a change that breaks code outside this repository.

::

    outside-callers.json lists scripts/cde_lint.py, and the change turns
    def read(path, *, limit=10)  into  def read(path, limit)   read limit is now required
    def read(path)               into  def _read(path)         read is gone
    add_argument("--base")       into  add_argument("--from")  --base is gone

The list as it stood before the change decides, so one change cannot both
retire a name and remove it. Only names without a leading underscore count.

A Python file is read without running it. These pass unseen: a flag spelled
through a constant, a positional command argument, a new required flag in a
script with subcommands, and the shape of printed output. A file in another
language is only held in place.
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
Import = ast.Import | ast.ImportFrom
Assignment = ast.Assign | ast.AnnAssign


class Break(NamedTuple):
    """One change that stops an old caller."""

    line: int
    text: str


class Signature(NamedTuple):
    """What a caller must pass, and each way a caller may pass it.

    Each way maps to the wider one that also covers it, or to itself.
    """

    all_required: set[str]
    wider_by_way: dict[str, str]


class Option(NamedTuple):
    """A command argument or subcommand, with no name when it is not text."""

    method: str
    name: str


def _statements(scope: ast.AST) -> Iterator[ast.AST]:
    for each_node in ast.iter_child_nodes(scope):
        if isinstance(each_node, ast.stmt | ast.excepthandler | ast.match_case):
            yield each_node
            if not isinstance(each_node, Definition):
                yield from _statements(each_node)


def _bases(scope: ast.AST) -> set[str]:
    return {*map(ast.unparse, getattr(scope, "bases", ()))}


def _markers(scope: ast.AST) -> set[str]:
    return _bases(scope) | {*map(ast.unparse, getattr(scope, "decorator_list", ()))}


def _names(statement: ast.AST) -> list[str]:
    if isinstance(statement, Import):
        if getattr(statement, "module", None) == constants.FUTURE_MODULE:
            return []
        return [
            each_alias.asname or each_alias.name.partition(".")[0]
            for each_alias in statement.names
        ]
    if isinstance(statement, Definition):
        is_setter = any(map(constants.SETTER_PATTERN.search, _markers(statement)))
        return [] if is_setter else [statement.name]
    if not isinstance(statement, Assignment):
        return []
    return [
        each_node.id
        for each_target in getattr(statement, "targets", None) or [statement.target]
        for each_node in ast.walk(each_target)
        if isinstance(each_node, ast.Name) and isinstance(each_node.ctx, ast.Store)
    ]


def _constructor(record: ast.ClassDef) -> ast.stmt:
    """Write out the constructor a class gets when it defines none."""
    all_markers = _markers(record)
    all_texts = [
        ast.unparse(each_node)
        for each_node in record.body
        if isinstance(each_node, ast.AnnAssign) and all_markers
    ]
    all_parameters = [
        each_text.partition(":")[0]
        + ("" if constants.REQUIRED_FIELD_PATTERN.search(each_text) else "=None")
        for each_text in all_texts
        if not constants.NOT_PASSED_PATTERN.search(each_text)
    ]
    if all_parameters and constants.KEYWORD_ONLY in "".join(all_markers):
        all_parameters.insert(0, "*")
    text = f"def __init__({', '.join(['self', *all_parameters])}): ..."
    (constructor,) = ast.parse(text).body
    constructor.lineno = record.lineno
    return constructor


def _node_by_name(scope: ast.Module | ast.ClassDef) -> dict[str, ast.AST]:
    """Map each name to what binds it: a definition, else an assignment or import."""
    node_by_name: dict[str, ast.AST] = {}
    for each_statement in sorted(
        _statements(scope),
        key=lambda each: (isinstance(each, Definition), isinstance(each, Assignment)),
    ):
        node_by_name |= dict.fromkeys(_names(each_statement), each_statement)
    is_record = any(map(constants.RECORD_MARKER_PATTERN.match, _markers(scope)))
    if isinstance(scope, ast.ClassDef) and (is_record or not _markers(scope)):
        node_by_name.setdefault(constants.CONSTRUCTOR_NAME, _constructor(scope))
    return node_by_name


def _signature(node: Function) -> Signature:
    arguments = node.args
    all_positional = [*arguments.posonlyargs, *arguments.args]
    is_bound = {each.arg for each in all_positional[:1]} & constants.ALL_BOUND_NAMES
    all_defaults = [None] * (len(all_positional) - len(arguments.defaults))
    all_defaults += [*arguments.defaults, *arguments.kw_defaults]
    use = constants.PLAIN_CALL
    if isinstance(node, ast.AsyncFunctionDef):
        use = constants.AWAITED_CALL
    if _markers(node) & constants.ALL_PROPERTY_MARKERS:
        use = constants.PLAIN_READ
    all_ways = (
        use,
        arguments.vararg and constants.EXTRA_POSITIONAL,
        arguments.kwarg and constants.EXTRA_KEYWORD,
    )
    wider_by_way = {each_way: each_way for each_way in all_ways if each_way}
    all_required = set()
    for each_number, (each_parameter, each_default) in enumerate(
        zip([*all_positional, *arguments.kwonlyargs], all_defaults, strict=True),
        0 if is_bound else 1,
    ):
        name = each_parameter.arg
        if each_default is None and name != constants.CLASS_PARAMETER:
            all_required.add(name)
        if each_number and each_parameter not in arguments.kwonlyargs:
            way = f"{name} as argument {each_number}"
            wider_by_way[way] = constants.EXTRA_POSITIONAL
        if each_number and each_parameter not in arguments.posonlyargs:
            wider_by_way[f"{name} by name"] = constants.EXTRA_KEYWORD
    return Signature(all_required, wider_by_way)


def _call_breaks(prior: Function, current: Function) -> Iterator[str]:
    all_prior_required, wider_by_way = _signature(prior)
    all_required, all_ways = _signature(current)
    for each_name in sorted(all_required - all_prior_required):
        yield f"{each_name} is now required"
    for each_way, each_wider_way in wider_by_way.items():
        if each_way not in all_ways and each_wider_way not in all_ways:
            yield f"no longer takes {each_way}"


def _scope_breaks(
    before: ast.Module | ast.ClassDef, after: ast.Module | ast.ClassDef, prefix: str
) -> Iterator[Break]:
    node_by_name = _node_by_name(after)
    is_open = "*" in node_by_name or _bases(after) - _bases(before)
    all_read_names = {
        each.id for each in ast.walk(before) if isinstance(each, ast.Name)
    }
    for each_name, each_prior in _node_by_name(before).items():
        is_constructor = each_name == constants.CONSTRUCTOR_NAME
        is_private = each_name.startswith("_") and not is_constructor
        if is_private or (
            isinstance(each_prior, Import) and each_name in all_read_names
        ):
            continue
        node = node_by_name.get(each_name)
        line = getattr(node or after, "lineno", 1)
        full_name = f"{prefix}{each_name}"
        if node is None and not is_open:
            yield Break(line, f"{full_name} is gone")
        elif isinstance(each_prior, Function) and isinstance(node, Function):
            for each_text in _call_breaks(each_prior, node):
                yield Break(line, f"{full_name} {each_text}")
        elif isinstance(each_prior, ast.ClassDef) and isinstance(node, ast.ClassDef):
            yield from _scope_breaks(each_prior, node, f"{full_name}.")


def _option_counts(tree: ast.Module) -> tuple[Counter[Option], Counter[Option]]:
    """Count where each option is added, and where a call may leave it out."""
    all_options: Counter[Option] = Counter()
    all_optional: Counter[Option] = Counter()
    for each_node in ast.walk(tree):
        method = getattr(getattr(each_node, "func", None), "attr", None)
        if method not in constants.ALL_COMMAND_LINE_METHODS:
            continue
        all_added = [
            Option(
                method,
                str(each_name.value) if isinstance(each_name, ast.Constant) else "",
            )
            for each_name in each_node.args
        ]
        all_options.update(all_added)
        if constants.REQUIRED_FLAG not in map(ast.unparse, each_node.keywords):
            all_optional.update(all_added)
    return all_options, all_optional


def _option_breaks(before: ast.Module, after: ast.Module) -> Iterator[Break]:
    all_prior, all_prior_optional = _option_counts(before)
    all_options, all_optional = _option_counts(after)
    all_fewer = all_prior - all_options
    for each_option in all_fewer:
        unread = each_option._replace(name="")
        if each_option.name and all_options[unread] <= all_prior[unread]:
            yield Break(1, f"{each_option.name} is gone")
    all_required = {*(all_prior_optional - all_optional)} - {*all_fewer}
    if constants.ADD_PARSER_METHOD not in {
        each_option.method for each_option in all_options
    }:
        all_required |= all_options.keys() - all_prior.keys() - all_optional.keys()
    for each_option in sorted(all_required):
        yield Break(1, f"{each_option.name} is now required")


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
    yield from _option_breaks(before, after)


def _retired_by_path(document_set: DocumentSet) -> dict[PurePosixPath, list[str]]:
    list_path = PurePosixPath(constants.OUTSIDE_CALLERS_LIST_PATH)
    list_file = document_set.repository_root / list_path
    all_prior = [
        each.prior_text for each in document_set.documents if each.path == list_path
    ]
    if not all_prior and list_file.is_file():
        all_prior = [list_file.read_text(constants.UTF8_ENCODING)]
    if not any(all_prior):
        return {}
    retired_by_file = json.loads(all_prior[0])[constants.OUTSIDE_CALLERS_FILES_KEY]
    return {
        PurePosixPath(constants.OUTSIDE_CALLERS_PACKAGE_PATH, each_file): each_texts
        for each_file, each_texts in retired_by_file.items()
    }


def _listed_breaks(document_set: DocumentSet) -> Iterator[tuple[PurePosixPath, Break]]:
    retired_by_path = _retired_by_path(document_set)
    all_watched = {*retired_by_path, PurePosixPath(constants.OUTSIDE_CALLERS_LIST_PATH)}
    all_moved = {each_old_path for each_old_path, _ in document_set.renamed_paths}
    for each_path in sorted(all_watched & {*document_set.deleted_paths, *all_moved}):
        yield each_path, Break(1, f"{each_path.name} is deleted or moved")
    for each_document in document_set.documents:
        path, prior_text = each_document.path, each_document.prior_text
        is_python = path.suffix == constants.PYTHON_SUFFIX
        if is_python and path in retired_by_path and prior_text is not None:
            yield from (
                (path, each_break)
                for each_break in breaks_between(prior_text, each_document.text)
                if each_break.text not in retired_by_path[path]
            )


def outside_caller_diagnostics(document_set: DocumentSet) -> Iterator[Diagnostic]:
    """Yield one error for each break in a file that outside code uses.

    Args:
        document_set: The change to check.

    Yields:
        An error for the list or a listed file that is deleted or moved, and
        for each public name or flag an old caller loses.
    """
    for each_path, each_break in _listed_breaks(document_set):
        yield Diagnostic(
            constants.OUTSIDE_CALLERS_RULE_ID,
            Severity.ERROR,
            constants.OUTSIDE_CALLERS_MESSAGE.format(text=each_break.text),
            Location(each_path, each_break.line, 1),
        )
