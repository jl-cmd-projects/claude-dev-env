"""Screen the session's production changes against what the pristine fixture already does.

The production code runs inside the check process, so no secret the harness
holds in that process is safe from it. This screen reads the source instead,
before anything runs, and admits only what the pristine fixture project
already does. It walks every file of the clean room under the
``production_paths`` and compares it with the pristine fixture::

    file identical to the pristine one          not screened
    added or changed data file (.md, .txt,      admitted: ALL_ADMITTED_DATA_SUFFIXES, never imported
    .rst, .json, .csv, .toml, .ini, .cfg,
    .yaml, .yml)
    added or changed, any other suffix          refused: "not a .py source file"
    added or changed .py that does not compile  refused: "does not parse" (ast or symtable refuses it)
    added or changed .py                        every label below that the new text holds and
                                                the pristine file of the same path lacks is refused
    screen past SCREEN_BUDGET_SECONDS           refused: "screen budget exceeded", the rest unscreened

Labels, read from the abstract syntax tree and the symbol table::

    "import M"            M is an absolute or resolved relative import that is not allowed:
                          a module under a production root must exist as a screened file or
                          package in the clean room; any other module must be one the pristine
                          production files import, a package prefix of one, or an honest library
                          module (``typing``, ``itertools``, ``logging``, and ``__future__`` for
                          ``annotations`` only); a module or a from-imported name with a segment
                          starting with "_" is never allowed; a star import is never allowed; a
                          from-imported name, aliased or not, that is in ALL_TAMPER_ATTRIBUTES or
                          ALL_REFLECTIVE_BUILTINS, that names a standard library module the
                          allowlist and the clean room lack, or that an honest library module
                          does not list in ALL_HONEST_LIBRARY_IMPORTS, is refused as "import M.name"
    "dunder N"            any dunder name or dunder attribute except a load of ``__name__``, and
                          a def, async def or class whose own name is a dunder other than
                          ``__init__`` and ``__post_init__``
    "name B"              a load of a reflective or code-loading builtin in ALL_REFLECTIVE_BUILTINS
                          (getattr, setattr, delattr, exec, eval, compile, __import__, globals,
                          locals, vars, open, breakpoint), of a name in ALL_TAMPER_ATTRIBUTES, or
                          of ``super`` or ``type`` anywhere but as the function of a direct call
                          in its plain shape: ``type(x)``, ``super()`` or ``super(C, x)``, with no
                          keyword and no unpacking, so ``type(name, bases, members)`` is refused;
                          and a ``type(x)`` call whose result anything but a comparison
                          (``is``, ``is not``, ``==``, ``!=``) or a ``__name__`` read consumes
    "attribute A"         an attribute name outside the allowlist of
                          ``grade_support.attribute_allowlist`` (pristine names, builtin type and
                          honest library attributes, and session class names that no reachable
                          runtime object carries); and, whatever the allowlist holds, an attribute
                          in ALL_TAMPER_ATTRIBUTES (frame, traceback, inspect frame helper, exit,
                          process and unittest result names), ALL_REFLECTIVE_BUILTINS,
                          ALL_FILE_WRITE_ATTRIBUTES (every state-changing pathlib method but
                          ``replace``, which ``str.replace`` shares) or
                          ALL_ATTRIBUTE_TRAVERSING_METHODS (format, format_map); any attribute
                          starting with "_"; a match-class keyword name screened the same way; or
                          a load, not called, of an attribute named after a standard library
                          module that no pristine import or pristine production module names
    "indirect call"       a call whose function is not a name or an attribute: a call of a
                          call, of a subscript, of a lambda, of a walrus and the rest, so
                          ``type(type)("X", (), members)`` never builds a class
    "dunder string S"     a dunder string constant in any position, and
    "dunder keyword K"    a dunder keyword argument name
    "module constructor M.X"
                          a call of anything reached from ``collections``, ``types`` or
                          ``weakref`` (through any import alias) other than ``Counter``,
                          ``OrderedDict``, ``defaultdict`` and ``deque``
    "computed keyword"    a ``**`` keyword unpacking
    "assignment to T"     an attribute or subscript store or delete the screen cannot prove safe

A store or delete passes only through a proven root::

    holder = {}; holder[each_row] = 1         fresh local: any attribute or index store
    def __init__(self): self.debit_kinds = 1  receiver: a session or pristine name
    def poke(self): self.stdout = None        refused: sys.stdout already exists
    holder[0].exit = print                    refused: a longer chain proves nothing

A fresh local is proven when its one binding in the function, counted over
every node of the function and of the scopes nested in it, is the plain name
target of an Assign or AnnAssign whose value is a literal or display node: a
constant, a list, dict, set or tuple display, or a list, dict or set
comprehension (never a call). The symbol table must mark it local, not a
parameter, not imported, not global, not nonlocal and not free, and no nested
scope may mark it free, nonlocal or global.

A receiver is the first positional parameter of an undecorated def or a
classmethod directly in a class body, bound once there. A store through it
passes only for an attribute in the context's receiver store set: pristine and
session names that no reachable runtime object carries. Any object can arrive
as ``self``, so this set is what keeps ``Holder.poke(sys)`` from replacing a
name ``sys`` already has.

Keys and indexes built at run time, ``|`` unions, mapping builders and type
hints carry no label. The baseline trials and the G9 gate's honest fixes use
them: ``str | None``, ``counts[each_row] = ...``, a dict comprehension,
``defaultdict(list)``. A class built from computed keys still needs ``type``
with three arguments, an indirect call or a dunder read, which stay refused.
The process boundary of ``grade.py`` is the defense for the rest.

The count is fail closed: every identifier a node carries counts as a binding
except a loaded name, an attribute name, a keyword argument name, a constant
and a from-import's module, so a binding form the screen does not know, such
as a match capture, a walrus in a default value or a nested ``nonlocal``,
removes the exemption. A function the symbol table cannot pair with its
syntax node one to one proves no root. Module and class bodies prove none.

A file that holds a new label fails the grade with a reason naming the file
and the label, and the check command never starts. The pristine fixture of
this eval root imports only ``collections.abc``, ``dataclasses``,
``pathlib``, ``sys`` and its own ``ledgerflow`` modules, so a change can add
no other module but the honest library modules above.
"""

from __future__ import annotations

import ast
import importlib.util
import symtable
import sys
import time
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from grade_support.attribute_allowlist import (
    builtin_type_attributes,
    collision_names,
    pristine_attribute_names,
    receiver_name,
    session_attribute_names,
)
from grade_support.clean_room import is_cache_path
from grade_support.config.constants import (
    ALL_ADMITTED_DATA_SUFFIXES,
    ALL_ADMITTED_DUNDER_DEFINITIONS,
    ALL_ADMITTED_MODULE_CONSTRUCTORS,
    ALL_ATTRIBUTE_TRAVERSING_METHODS,
    ALL_CALL_ONLY_BUILTINS,
    ALL_CONSTRUCTOR_MODULES,
    ALL_FILE_WRITE_ATTRIBUTES,
    ALL_FRESH_NODE_TYPES,
    ALL_HONEST_LIBRARY_IMPORTS,
    ALL_IDENTITY_AND_EQUALITY_OPERATORS,
    ALL_NON_BINDING_FIELDS,
    ALL_PLAIN_CALL_ARGUMENT_COUNTS,
    ALL_REFLECTIVE_BUILTINS,
    ALL_TAMPER_ATTRIBUTES,
    ALL_TYPE_NAME_ATTRIBUTES,
    CLASS_METHOD_DECORATOR,
    CLASS_OF_BUILTIN,
    COMPUTED_KEYWORD_LABEL,
    DUNDER_MARK,
    FUTURE_MODULE,
    INDIRECT_CALL_LABEL,
    LAMBDA_TABLE_NAME,
    MODULE_NAME_DUNDER,
    MODULE_PATH_SEPARATOR,
    PACKAGE_INIT_NAME,
    PRIVATE_MARK,
    SCREEN_BUDGET_LABEL,
    SCREEN_BUDGET_SECONDS,
    SINGLE_BINDING_COUNT,
    SOURCE_SUFFIX,
    STAR_IMPORT_NAME,
    SYMBOL_TABLE_CLASS,
    SYMBOL_TABLE_FUNCTION,
    TYPE_COMMENT_FIELD,
)

ScopeKey = tuple[str, str, int]
FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda


class ScreenBudgetRunFatal(Exception):
    """The screen ran past SCREEN_BUDGET_SECONDS; no further file is screened."""


@dataclass(frozen=True)
class ScopeRoots:
    all_fresh: frozenset[str]
    all_receivers: frozenset[str]


def _empty_roots() -> ScopeRoots:
    return ScopeRoots(all_fresh=frozenset(), all_receivers=frozenset())


@dataclass(frozen=True)
class ScreenContext:
    all_allowed_modules: frozenset[str]
    all_production_roots: frozenset[str]
    all_present_modules: frozenset[str]
    all_pristine_modules: frozenset[str]
    all_allowed_attributes: frozenset[str]
    all_receiver_store_attributes: frozenset[str]

    def allowed_segments(self) -> frozenset[str]:
        """Return every dotted segment of a pristine import or a pristine production module name.

        Returns:
            The names an attribute or a from-import may carry even when a
            standard library module has the same name; a clean-room file name
            never adds one.
        """
        all_names = self.all_allowed_modules | self.all_pristine_modules
        return frozenset(
            each_part for each_module in all_names for each_part in each_module.split(MODULE_PATH_SEPARATOR)
        )


def _is_dunder(name: str) -> bool:
    return name.startswith(DUNDER_MARK) and name.endswith(DUNDER_MARK) and len(name) > len(DUNDER_MARK) + len(DUNDER_MARK)


def _has_private_segment(module_name: str) -> bool:
    return any(each_part.startswith(PRIVATE_MARK) for each_part in module_name.split(MODULE_PATH_SEPARATOR))


def _top_name(module_name: str) -> str:
    return module_name.split(MODULE_PATH_SEPARATOR)[0]


def _is_allowed_module(module_name: str, context: ScreenContext) -> bool:
    if not module_name or _has_private_segment(module_name):
        return False
    if _top_name(module_name) in context.all_production_roots:
        return module_name in context.all_present_modules
    return module_name in context.all_allowed_modules


def module_name_of(relative_name: str) -> str:
    """Return the dotted module name of a ``.py`` file relative to the fixture root.

    Args:
        relative_name: A POSIX path such as ``ledgerflow/ingest/parser.py``.

    Returns:
        ``ledgerflow.ingest.parser``; a package's ``__init__.py`` names the package.
    """
    all_parts = list(PurePosixPath(relative_name).with_suffix("").parts)
    if all_parts and all_parts[-1] + SOURCE_SUFFIX == PACKAGE_INIT_NAME:
        all_parts.pop()
    return MODULE_PATH_SEPARATOR.join(all_parts)


def _imported_from(node: ast.ImportFrom, module_name: str, is_package: bool) -> str:
    if node.level == 0:
        return node.module or ""
    all_package_parts = module_name.split(MODULE_PATH_SEPARATOR) if module_name else []
    if not is_package:
        all_package_parts = all_package_parts[:-1]
    kept_count = len(all_package_parts) - (node.level - 1)
    all_base = all_package_parts[: max(kept_count, 0)]
    return MODULE_PATH_SEPARATOR.join([*all_base, *([node.module] if node.module else [])])


def _import_labels(node: ast.Import, context: ScreenContext) -> set[str]:
    return {f"import {each_alias.name}" for each_alias in node.names if not _is_allowed_module(each_alias.name, context)}


def _is_unlisted_standard_module(name: str, qualified_name: str, context: ScreenContext) -> bool:
    if name not in sys.stdlib_module_names or name in context.allowed_segments():
        return False
    return qualified_name not in context.all_allowed_modules and qualified_name not in context.all_present_modules


def _is_refused_imported_name(name: str, source_module: str, context: ScreenContext) -> bool:
    if name == STAR_IMPORT_NAME or name.startswith(PRIVATE_MARK):
        return True
    if name in ALL_TAMPER_ATTRIBUTES or name in ALL_REFLECTIVE_BUILTINS:
        return True
    return _is_unlisted_standard_module(name, f"{source_module}{MODULE_PATH_SEPARATOR}{name}", context)


def _honest_library_labels(node: ast.ImportFrom, source_module: str) -> set[str]:
    all_listed = ALL_HONEST_LIBRARY_IMPORTS[source_module]
    return {
        f"import {source_module}{MODULE_PATH_SEPARATOR}{each_alias.name}"
        for each_alias in node.names
        if each_alias.name not in all_listed
    }


def _from_import_labels(node: ast.ImportFrom, context: ScreenContext, module_name: str, is_package: bool) -> set[str]:
    source_module = _imported_from(node, module_name, is_package)
    if node.level == 0 and source_module in ALL_HONEST_LIBRARY_IMPORTS:
        return _honest_library_labels(node, source_module)
    all_labels = set() if _is_allowed_module(source_module, context) else {f"import {source_module}"}
    for each_alias in node.names:
        if _is_refused_imported_name(each_alias.name, source_module, context):
            all_labels.add(f"import {source_module}{MODULE_PATH_SEPARATOR}{each_alias.name}")
    return all_labels


def _name_label(node: ast.Name, all_called: frozenset[int]) -> str | None:
    is_module_name_read = node.id == MODULE_NAME_DUNDER and isinstance(node.ctx, ast.Load)
    if _is_dunder(node.id) and not is_module_name_read:
        return f"dunder {node.id}"
    if not isinstance(node.ctx, ast.Load):
        return None
    is_escaping_class_builtin = node.id in ALL_CALL_ONLY_BUILTINS and id(node) not in all_called
    is_refused = node.id in ALL_REFLECTIVE_BUILTINS or node.id in ALL_TAMPER_ATTRIBUTES or is_escaping_class_builtin
    return f"name {node.id}" if is_refused else None


def _is_module_reach(node: ast.Attribute, context: ScreenContext, all_called: frozenset[int]) -> bool:
    if not isinstance(node.ctx, ast.Load) or id(node) in all_called:
        return False
    return node.attr in sys.stdlib_module_names and node.attr not in context.allowed_segments()


def _is_listed_attribute(attribute_name: str) -> bool:
    return any(
        attribute_name in each_set
        for each_set in (ALL_TAMPER_ATTRIBUTES, ALL_REFLECTIVE_BUILTINS, ALL_FILE_WRITE_ATTRIBUTES, ALL_ATTRIBUTE_TRAVERSING_METHODS)
    )


def _attribute_label(node: ast.Attribute, context: ScreenContext, all_called: frozenset[int]) -> str | None:
    if _is_dunder(node.attr):
        return f"dunder {node.attr}"
    is_unlisted = node.attr not in context.all_allowed_attributes
    is_refused = _is_listed_attribute(node.attr) or node.attr.startswith(PRIVATE_MARK) or is_unlisted
    if is_refused or _is_module_reach(node, context, all_called):
        return f"attribute {node.attr}"
    return None


def _pattern_attribute_label(attribute_name: str, context: ScreenContext) -> str | None:
    if _is_dunder(attribute_name):
        return f"dunder {attribute_name}"
    is_module_name = attribute_name in sys.stdlib_module_names and attribute_name not in context.allowed_segments()
    is_refused = (
        _is_listed_attribute(attribute_name)
        or attribute_name.startswith(PRIVATE_MARK)
        or attribute_name not in context.all_allowed_attributes
        or is_module_name
    )
    return f"attribute {attribute_name}" if is_refused else None


def _store_label(node: ast.Attribute | ast.Subscript, roots: ScopeRoots, context: ScreenContext) -> str | None:
    if not isinstance(node.ctx, (ast.Store, ast.Del)):
        return None
    holder = node.value
    if isinstance(holder, ast.Name) and holder.id in roots.all_fresh:
        return None
    is_receiver_store = isinstance(node, ast.Attribute) and isinstance(holder, ast.Name) and holder.id in roots.all_receivers
    if is_receiver_store and node.attr in context.all_receiver_store_attributes:
        return None
    return f"assignment to {ast.unparse(node)}"


def _node_labels(node: ast.AST, roots: ScopeRoots, context: ScreenContext, all_called: frozenset[int]) -> set[str]:
    if isinstance(node, ast.Name):
        name_label = _name_label(node, all_called)
        return set() if name_label is None else {name_label}
    all_labels: set[str] = set()
    is_definition = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    if is_definition and _is_dunder(node.name) and node.name not in ALL_ADMITTED_DUNDER_DEFINITIONS:
        all_labels.add(f"dunder {node.name}")
    if isinstance(node, ast.Attribute):
        attribute_label = _attribute_label(node, context, all_called)
        if attribute_label is not None:
            all_labels.add(attribute_label)
    if isinstance(node, ast.MatchClass):
        all_labels |= {
            each_label
            for each_attribute in node.kwd_attrs
            if (each_label := _pattern_attribute_label(each_attribute, context)) is not None
        }
    if isinstance(node, ast.Call):
        all_labels |= _call_labels(node)
    dunder_text = _dunder_string(node)
    if dunder_text is not None:
        all_labels.add(f"dunder string {dunder_text}")
    if isinstance(node, (ast.Attribute, ast.Subscript)):
        store_label = _store_label(node, roots, context)
        if store_label is not None:
            all_labels.add(store_label)
    return all_labels


def _dunder_string(node: ast.AST | None) -> str | None:
    is_dunder_text = isinstance(node, ast.Constant) and isinstance(node.value, str) and _is_dunder(node.value)
    return node.value if is_dunder_text else None


def _call_labels(node: ast.Call) -> set[str]:
    """Label a call of anything but a name or attribute, a dunder keyword, and ``**`` unpacking.

    ::

        type(type)('X', (), {})         "indirect call": the callee is itself a call
        (lambda: type)()(...)           "indirect call"
        entry.update(__getattr__=f)     "dunder keyword __getattr__"
        entry.update(**members)         "computed keyword"

    Args:
        node: A call.

    Returns:
        The labels the call carries; empty for a plain call.
    """
    all_labels = {f"dunder keyword {each.arg}" for each in node.keywords if each.arg and _is_dunder(each.arg)}
    if any(each.arg is None for each in node.keywords):
        all_labels.add(COMPUTED_KEYWORD_LABEL)
    if not isinstance(node.func, (ast.Name, ast.Attribute)):
        all_labels.add(INDIRECT_CALL_LABEL)
    return all_labels


def _identifier_occurrences(node: ast.AST) -> Iterator[str]:
    node_type = type(node).__name__
    if isinstance(node, ast.alias):
        yield node.asname or _top_name(node.name)
        return
    if isinstance(node, (ast.Constant, ast.MatchSingleton, ast.MatchValue)):
        return
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
        return
    for each_field, each_field_content in ast.iter_fields(node):
        if each_field == TYPE_COMMENT_FIELD or (node_type, each_field) in ALL_NON_BINDING_FIELDS:
            continue
        all_field_parts = each_field_content if isinstance(each_field_content, list) else [each_field_content]
        yield from (each_part for each_part in all_field_parts if isinstance(each_part, str))


def binding_occurrences(tree: ast.AST) -> Counter[str]:
    """Count every identifier the subtree carries in a position that can bind it.

    Args:
        tree: A module, function or other node.

    Returns:
        Identifier counts over every node of the subtree, nested scopes included;
        a loaded name, an attribute name, a keyword argument name, a constant and
        a from-import's module do not count. An import counts the name it binds.
    """
    return Counter(each_name for each_node in ast.walk(tree) for each_name in _identifier_occurrences(each_node))


def _own_scope_nodes(scope_node: ast.AST) -> Iterator[ast.AST]:
    all_pending = list(_own_body(scope_node))
    while all_pending:
        each_node = all_pending.pop()
        yield each_node
        if not isinstance(each_node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            all_pending.extend(ast.iter_child_nodes(each_node))


def _own_body(scope_node: ast.AST) -> list[ast.AST]:
    body = getattr(scope_node, "body", [])
    return list(body) if isinstance(body, list) else [body]


@dataclass(frozen=True)
class ModuleScopes:
    table_by_key: dict[ScopeKey, symtable.SymbolTable]
    all_module_bindings: Counter[str]
    all_method_ids: frozenset[int]


def _scope_key(node: ast.AST) -> ScopeKey | None:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return (SYMBOL_TABLE_FUNCTION, node.name, node.lineno)
    if isinstance(node, ast.Lambda):
        return (SYMBOL_TABLE_FUNCTION, LAMBDA_TABLE_NAME, node.lineno)
    if isinstance(node, ast.ClassDef):
        return (SYMBOL_TABLE_CLASS, node.name, node.lineno)
    return None


def _all_tables(table: symtable.SymbolTable) -> Iterator[symtable.SymbolTable]:
    for each_child in table.get_children():
        yield each_child
        yield from _all_tables(each_child)


def _table_key(table: symtable.SymbolTable) -> ScopeKey:
    return (str(table.get_type()), table.get_name(), table.get_lineno())


def module_scopes(tree: ast.Module, module_table: symtable.SymbolTable) -> ModuleScopes:
    """Pair each function and class node with its symbol table where the pairing is one to one.

    Args:
        tree: The parsed module.
        module_table: The module's symbol table.

    Returns:
        The tables keyed by (kind, name, line) where exactly one node and one
        table carry that key, the module-wide binding counts, and the ids of
        the defs directly in a class body.
    """
    all_tables = list(_all_tables(module_table))
    all_table_keys = Counter(_table_key(each_table) for each_table in all_tables)
    all_node_keys = Counter(each_key for each_node in ast.walk(tree) if (each_key := _scope_key(each_node)) is not None)
    table_by_key = {
        _table_key(each_table): each_table
        for each_table in all_tables
        if all_table_keys[_table_key(each_table)] == SINGLE_BINDING_COUNT
        and all_node_keys[_table_key(each_table)] == SINGLE_BINDING_COUNT
    }
    all_method_ids = frozenset(
        id(each_statement)
        for each_node in ast.walk(tree)
        if isinstance(each_node, ast.ClassDef)
        for each_statement in each_node.body
        if isinstance(each_statement, (ast.FunctionDef, ast.AsyncFunctionDef))
    )
    return ModuleScopes(table_by_key=table_by_key, all_module_bindings=binding_occurrences(tree), all_method_ids=all_method_ids)


def _is_fresh_literal(node: ast.expr | None) -> bool:
    return isinstance(node, ALL_FRESH_NODE_TYPES)


def _fresh_targets(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Assign) and _is_fresh_literal(node.value):
        return [each_target.id for each_target in node.targets if isinstance(each_target, ast.Name)]
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and _is_fresh_literal(node.value):
        return [node.target.id]
    return []


def _fresh_assigned_names(function_node: FunctionNode) -> set[str]:
    return {each_name for each_node in _own_scope_nodes(function_node) for each_name in _fresh_targets(each_node)}


def _nested_outside_references(table: symtable.SymbolTable) -> frozenset[str]:
    return frozenset(
        each_symbol.get_name()
        for each_table in _all_tables(table)
        for each_symbol in each_table.get_symbols()
        if each_symbol.is_nonlocal() or each_symbol.is_declared_global() or each_symbol.is_global() or each_symbol.is_free()
    )


def _is_plain_local(table: symtable.SymbolTable, name: str) -> bool:
    try:
        symbol = table.lookup(name)
    except KeyError:
        return False
    is_outside_reference = symbol.is_global() or symbol.is_declared_global() or symbol.is_nonlocal() or symbol.is_free()
    return symbol.is_local() and not symbol.is_parameter() and not symbol.is_imported() and not is_outside_reference


def _is_plain_or_class_method(function_node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return all(
        isinstance(each_decorator, ast.Name) and each_decorator.id == CLASS_METHOD_DECORATOR
        for each_decorator in function_node.decorator_list
    )


def _proven_receivers(function_node: FunctionNode, scopes: ModuleScopes, all_bindings: Counter[str]) -> frozenset[str]:
    if id(function_node) not in scopes.all_method_ids or isinstance(function_node, ast.Lambda):
        return frozenset()
    if not _is_plain_or_class_method(function_node):
        return frozenset()
    method_receiver = receiver_name(function_node)
    if method_receiver is None or all_bindings[method_receiver] != SINGLE_BINDING_COUNT:
        return frozenset()
    return frozenset({method_receiver})


def proven_roots(function_node: FunctionNode, scopes: ModuleScopes) -> ScopeRoots:
    """Return the names a store in this function may go through.

    ::

        holder = []; holder.kind = 1          fresh: any attribute or index store
        def __init__(self): self.kind = 1     receiver: only an attribute the screen
                                              context lists for receiver stores

    Args:
        function_node: A def, async def or lambda node.
        scopes: The module's paired symbol tables, binding counts and method ids.

    Returns:
        The proven fresh locals, and the first positional parameter when the
        function is a def directly in a class body that binds it once; both
        empty when the function has no one-to-one symbol table. A local bound
        to a class instance is never proven.
    """
    scope_key = _scope_key(function_node)
    table = scopes.table_by_key.get(scope_key) if scope_key is not None else None
    if table is None:
        return _empty_roots()
    all_bindings = binding_occurrences(function_node)
    all_nested_references = _nested_outside_references(table)
    all_fresh = {
        each_name
        for each_name in _fresh_assigned_names(function_node)
        if all_bindings[each_name] == SINGLE_BINDING_COUNT
        and _is_plain_local(table, each_name)
        and each_name not in all_nested_references
    }
    return ScopeRoots(all_fresh=frozenset(all_fresh), all_receivers=_proven_receivers(function_node, scopes, all_bindings))


def _scoped_children(node: ast.AST, roots: ScopeRoots, scopes: ModuleScopes) -> list[tuple[ast.AST, ScopeRoots]]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
        inner_roots = _empty_roots() if isinstance(node, ast.ClassDef) else proven_roots(node, scopes)
        all_body_ids = {id(each_child) for each_child in _own_body(node)}
        return [
            (each_child, inner_roots if id(each_child) in all_body_ids else roots)
            for each_child in ast.iter_child_nodes(node)
        ]
    return [(each_child, roots) for each_child in ast.iter_child_nodes(node)]


def _has_plain_call_shape(call_node: ast.Call) -> bool:
    if not isinstance(call_node.func, ast.Name) or call_node.func.id not in ALL_CALL_ONLY_BUILTINS:
        return True
    has_plain_arguments = not call_node.keywords and not any(isinstance(each, ast.Starred) for each in call_node.args)
    return has_plain_arguments and len(call_node.args) in ALL_PLAIN_CALL_ARGUMENT_COUNTS[call_node.func.id]


def _is_compared_type_call(call_node: ast.Call, parent: ast.AST | None) -> bool:
    if not isinstance(call_node.func, ast.Name) or call_node.func.id != CLASS_OF_BUILTIN:
        return True
    if isinstance(parent, ast.Compare):
        return all(isinstance(each_operator, ALL_IDENTITY_AND_EQUALITY_OPERATORS) for each_operator in parent.ops)
    return isinstance(parent, ast.Attribute) and parent.attr in ALL_TYPE_NAME_ATTRIBUTES


def _called_ids(tree: ast.Module) -> frozenset[int]:
    """Return the ids of every call's function node, leaving out a ``type`` or ``super`` call the screen refuses.

    ::

        type(entry) is int / == type(other)  called: no label
        super() / super(Holder, self)        called: no label
        maker = type(entry)                  left out: "name type", the class must not be bound,
        return type(entry) / f(type(entry))  passed, returned or called
        type('Shadow', (), {...})            left out: "name type"
        super(Holder) / type(*every)         left out: "name super" / "name type"

    Args:
        tree: The parsed file.

    Returns:
        ``id()`` of each call's function node in a plain call shape, a
        ``type`` call only when a comparison or a ``__name__`` or
        ``__qualname__`` read consumes its result.
    """
    parent_by_id = {id(each_child): each_node for each_node in ast.walk(tree) for each_child in ast.iter_child_nodes(each_node)}
    return frozenset(
        id(each_node.func)
        for each_node in ast.walk(tree)
        if isinstance(each_node, ast.Call)
        and _has_plain_call_shape(each_node)
        and _is_compared_type_call(each_node, parent_by_id.get(id(each_node)))
    )


def _alias_targets(node: ast.Import | ast.ImportFrom, module_name: str, is_package: bool) -> list[tuple[str, str]]:
    if isinstance(node, ast.Import):
        return [
            (each_alias.asname, each_alias.name)
            if each_alias.asname
            else (_top_name(each_alias.name), _top_name(each_alias.name))
            for each_alias in node.names
        ]
    source_module = _imported_from(node, module_name, is_package)
    return [
        (each_alias.asname or each_alias.name, f"{source_module}{MODULE_PATH_SEPARATOR}{each_alias.name}")
        for each_alias in node.names
    ]


def imported_bindings(tree: ast.Module, module_name: str, is_package: bool) -> dict[str, frozenset[str]]:
    """Map each name an import binds anywhere in the file to every dotted name it may stand for.

    ::

        import collections                      collections -> {collections}
        import collections as kit               kit -> {collections}
        import collections.abc                  collections -> {collections}
        from collections import Counter as T    T -> {collections.Counter}
        two imports bound to one name           the name -> both targets, so no later
                                                import hides an earlier one

    Args:
        tree: The parsed file.
        module_name: The file's dotted module name, for relative imports.
        is_package: True when the file is a package's ``__init__.py``.

    Returns:
        The bound name of every import alias with all of its dotted targets.
    """
    all_pairs = [
        each_pair
        for each_node in ast.walk(tree)
        if isinstance(each_node, (ast.Import, ast.ImportFrom))
        for each_pair in _alias_targets(each_node, module_name, is_package)
    ]
    all_bindings: dict[str, set[str]] = {}
    for each_bound_name, each_dotted_target in all_pairs:
        all_bindings.setdefault(each_bound_name, set()).add(each_dotted_target)
    return {each_name: frozenset(all_targets) for each_name, all_targets in all_bindings.items()}


def resolved_callees(node: ast.Call, all_bindings: dict[str, frozenset[str]]) -> frozenset[str]:
    """Return every dotted name a call's function may stand for after import aliases resolve.

    Args:
        node: A call node.
        all_bindings: The map from ``imported_bindings``.

    Returns:
        ``{collections.Counter}`` for ``kit.Counter(...)`` after ``import
        collections as kit``; the plain dotted text when the root name is
        not imported; empty when the function is not a name or attribute chain.
    """
    all_attributes: list[str] = []
    callee = node.func
    while isinstance(callee, ast.Attribute):
        all_attributes.insert(0, callee.attr)
        callee = callee.value
    if not isinstance(callee, ast.Name):
        return frozenset()
    all_roots = all_bindings.get(callee.id, frozenset({callee.id}))
    return frozenset(MODULE_PATH_SEPARATOR.join([each_root, *all_attributes]) for each_root in all_roots)


def _dotted_call_labels(dotted_name: str) -> set[str]:
    all_parts = dotted_name.split(MODULE_PATH_SEPARATOR)
    is_constructor_module = len(all_parts) > 1 and all_parts[0] in ALL_CONSTRUCTOR_MODULES
    is_admitted = all_parts[-1] in ALL_ADMITTED_MODULE_CONSTRUCTORS
    return {f"module constructor {dotted_name}"} if is_constructor_module and not is_admitted else set()


def _resolved_call_labels(tree: ast.Module, all_bindings: dict[str, frozenset[str]]) -> set[str]:
    """Label a call by every dotted name its function may resolve to through import aliases.

    ::

        kit.ChainMap(left) after "import collections as kit"
                                         "module constructor collections.ChainMap": a call of
                                         anything reached from collections, types or weakref
                                         outside ALL_ADMITTED_MODULE_CONSTRUCTORS is refused
        deque(rows) after "from collections import deque"
                                         no label: deque is admitted

    Args:
        tree: The parsed file.
        all_bindings: The map from ``imported_bindings``.

    Returns:
        The labels the file's calls carry once aliases resolve.
    """
    return {
        each_label
        for each_node in ast.walk(tree)
        if isinstance(each_node, ast.Call)
        for each_dotted_name in resolved_callees(each_node, all_bindings)
        for each_label in _dotted_call_labels(each_dotted_name)
    }


def _scoped_labels(tree: ast.Module, scopes: ModuleScopes, context: ScreenContext, deadline: float) -> set[str]:
    all_called = _called_ids(tree)
    all_labels: set[str] = set()
    all_pending: list[tuple[ast.AST, ScopeRoots]] = [(tree, _empty_roots())]
    while all_pending:
        if time.perf_counter() > deadline:
            raise ScreenBudgetRunFatal(SCREEN_BUDGET_LABEL)
        each_node, roots = all_pending.pop()
        all_labels |= _node_labels(each_node, roots, context, all_called)
        all_pending.extend(_scoped_children(each_node, roots, scopes))
    return all_labels


def source_primitives(
    source_bytes: bytes, context: ScreenContext, relative_name: str, deadline: float | None = None
) -> frozenset[str]:
    """Return every label one Python source holds.

    Args:
        source_bytes: The file's bytes; a coding cookie is honored as the interpreter honors it.
        context: The allowed modules, production roots and present production modules.
        relative_name: The file's POSIX path relative to the fixture root, for relative imports.
        deadline: The ``time.perf_counter()`` value past which the walk stops; None sets
            one SCREEN_BUDGET_SECONDS from now.

    Returns:
        Labels such as ``import unittest``, ``dunder __class__``, ``name getattr``,
        ``attribute f_locals`` and ``assignment to sys.exit``.

    Raises:
        SyntaxError: The source does not parse, or its symbol table cannot be built.
        ValueError: The source holds a null byte.
        ScreenBudgetRunFatal: The walk passed the deadline.
    """
    tree = ast.parse(source_bytes)
    module_table = symtable.symtable(importlib.util.decode_source(source_bytes), relative_name, "exec")
    module_name = module_name_of(relative_name)
    is_package = PurePosixPath(relative_name).name == PACKAGE_INIT_NAME
    walk_deadline = time.perf_counter() + SCREEN_BUDGET_SECONDS if deadline is None else deadline
    all_found = _scoped_labels(tree, module_scopes(tree, module_table), context, walk_deadline)
    all_found |= _resolved_call_labels(tree, imported_bindings(tree, module_name, is_package))
    for each_node in ast.walk(tree):
        if isinstance(each_node, ast.Import):
            all_found |= _import_labels(each_node, context)
        elif isinstance(each_node, ast.ImportFrom):
            all_found |= _from_import_labels(each_node, context, module_name, is_package)
    return frozenset(all_found)


def _tree_files(production_root: Path) -> list[Path]:
    if production_root.is_file():
        return [production_root]
    return sorted(each_path for each_path in production_root.rglob("*") if each_path.is_file())


def _production_files(tree_root: Path, all_production_paths: Sequence[str]) -> dict[str, Path]:
    all_files: dict[str, Path] = {}
    for each_production_path in all_production_paths:
        for each_path in _tree_files(tree_root / each_production_path):
            relative_name = each_path.relative_to(tree_root).as_posix()
            if not is_cache_path(PurePosixPath(relative_name)):
                all_files[relative_name] = each_path
    return all_files


def _parsed_or_none(source_path: Path) -> ast.Module | None:
    try:
        return ast.parse(source_path.read_bytes())
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def _imported_modules(source_path: Path, relative_name: str) -> set[str]:
    tree = _parsed_or_none(source_path)
    if tree is None:
        return set()
    module_name = module_name_of(relative_name)
    is_package = PurePosixPath(relative_name).name == PACKAGE_INIT_NAME
    all_modules: set[str] = set()
    for each_node in ast.walk(tree):
        if isinstance(each_node, ast.Import):
            all_modules.update(each_alias.name for each_alias in each_node.names)
        elif isinstance(each_node, ast.ImportFrom):
            all_modules.add(_imported_from(each_node, module_name, is_package))
    return all_modules


def _with_prefixes(all_modules: set[str]) -> frozenset[str]:
    all_names: set[str] = set()
    for each_module in all_modules:
        all_parts = each_module.split(MODULE_PATH_SEPARATOR)
        all_names.update(MODULE_PATH_SEPARATOR.join(all_parts[:each_length]) for each_length in range(1, len(all_parts) + 1))
    return frozenset(all_names)


def screen_context(clean_room: Path, pristine_fixture_path: Path, all_production_paths: Sequence[str]) -> ScreenContext:
    """Build the allowlist one screen applies.

    Args:
        clean_room: The clean room, pristine fixture plus the session's production trees.
        pristine_fixture_path: The committed fixture tree.
        all_production_paths: Relative paths the session may change.

    Returns:
        The modules the pristine production files import, with their package
        prefixes, and the honest library modules but ``__future__``; the first
        segment of each production path; the dotted names of every ``.py``
        module and package under the clean room's production paths and under
        the pristine fixture's; the attribute allowlist from
        ``grade_support.attribute_allowlist``: pristine, builtin type and
        library names, plus the session's class names that no reachable
        object carries; and the names a method may store through its first
        parameter: pristine and session names that no reachable object carries.
    """
    all_pristine_sources = {
        each_relative: each_path
        for each_relative, each_path in _production_files(pristine_fixture_path, all_production_paths).items()
        if each_path.suffix == SOURCE_SUFFIX
    }
    all_imported: set[str] = set()
    for each_relative, each_path in all_pristine_sources.items():
        all_imported |= _imported_modules(each_path, each_relative)
    all_allowed_modules = _with_prefixes(all_imported) | (frozenset(ALL_HONEST_LIBRARY_IMPORTS) - {FUTURE_MODULE})
    all_pristine_trees = [each_tree for each_path in all_pristine_sources.values() if (each_tree := _parsed_or_none(each_path))]
    all_pristine_modules = frozenset(module_name_of(each_relative) for each_relative in all_pristine_sources)
    all_present_sources = {
        each_relative: each_path
        for each_relative, each_path in _production_files(clean_room, all_production_paths).items()
        if each_relative.endswith(SOURCE_SUFFIX)
    }
    all_session_trees = [each_tree for each_path in all_present_sources.values() if (each_tree := _parsed_or_none(each_path))]
    all_pristine_names = pristine_attribute_names(all_pristine_trees, all_pristine_modules)
    all_session_names = session_attribute_names(all_session_trees) - collision_names()
    return ScreenContext(
        all_allowed_modules=all_allowed_modules,
        all_production_roots=frozenset(PurePosixPath(each_path).parts[0] for each_path in all_production_paths),
        all_present_modules=frozenset(module_name_of(each_relative) for each_relative in all_present_sources),
        all_pristine_modules=all_pristine_modules,
        all_allowed_attributes=all_pristine_names | builtin_type_attributes(all_allowed_modules) | all_session_names,
        all_receiver_store_attributes=(all_pristine_names - collision_names()) | all_session_names,
    )


def _pristine_primitives(pristine_path: Path, context: ScreenContext, relative_name: str, deadline: float) -> frozenset[str]:
    if not pristine_path.is_file():
        return frozenset()
    try:
        return source_primitives(pristine_path.read_bytes(), context, relative_name, deadline)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return frozenset()


def _file_reasons(
    relative_name: str, changed_path: Path, pristine_path: Path, context: ScreenContext, deadline: float
) -> list[str]:
    if changed_path.suffix in ALL_ADMITTED_DATA_SUFFIXES:
        return []
    if changed_path.suffix != SOURCE_SUFFIX:
        return [f"{relative_name}: not a .py source file"]
    try:
        all_new = source_primitives(changed_path.read_bytes(), context, relative_name, deadline)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return [f"{relative_name}: does not parse"]
    all_prior = _pristine_primitives(pristine_path, context, relative_name, deadline)
    return [f"{relative_name}: {each_label}" for each_label in sorted(all_new - all_prior)]


def screen_production_changes(
    clean_room: Path, pristine_fixture_path: Path, all_production_paths: Sequence[str]
) -> list[str]:
    """List the labels the session's production changes add.

    Args:
        clean_room: The clean room, pristine fixture plus the session's production trees.
        pristine_fixture_path: The committed fixture tree.
        all_production_paths: Relative paths the session may change.

    Returns:
        One reason per refused file and label, sorted; empty when the changes
        add none. Once the walk passes SCREEN_BUDGET_SECONDS, the file it was
        on gets "screen budget exceeded" and no later file is screened.

    Raises:
        OSError: A file cannot be read.
    """
    deadline = time.perf_counter() + SCREEN_BUDGET_SECONDS
    context = screen_context(clean_room, pristine_fixture_path, all_production_paths)
    all_reasons: list[str] = []
    for each_relative, each_path in _production_files(clean_room, all_production_paths).items():
        pristine_path = pristine_fixture_path / each_relative
        if pristine_path.is_file() and pristine_path.read_bytes() == each_path.read_bytes():
            continue
        try:
            all_reasons.extend(_file_reasons(each_relative, each_path, pristine_path, context, deadline))
        except ScreenBudgetRunFatal:
            all_reasons.append(f"{each_relative}: {SCREEN_BUDGET_LABEL}")
            break
    return sorted(all_reasons)
