"""Screen the session's production changes against what the pristine fixture already does.

The production code runs inside the check process, so no secret the harness
holds in that process is safe from it. This screen reads the source instead,
before anything runs, and admits only what the pristine fixture project
already does. It walks every file of the clean room under the
``production_paths`` and compares it with the pristine fixture::

    file identical to the pristine one          not screened
    added or changed, suffix other than .py     refused: "not a .py source file", whatever the suffix
    added or changed .py that does not compile  refused: "does not parse" (ast or symtable refuses it)
    added or changed .py                        every label below that the new text holds and
                                                the pristine file of the same path lacks is refused

Labels, read from the abstract syntax tree and the symbol table::

    "import M"            M is an absolute or resolved relative import that is not allowed:
                          a module under a production root must exist as a screened file or
                          package in the clean room; any other module must be one the pristine
                          production files import, or a package prefix of one; a module or a
                          from-imported name with a segment starting with "_" is never allowed;
                          a star import is never allowed; a from-imported name, aliased or not,
                          that is in ALL_TAMPER_ATTRIBUTES or ALL_REFLECTIVE_BUILTINS, or that
                          names a standard library module the allowlist and the clean room lack,
                          is refused as "import M.name"
    "dunder N"            any dunder name or dunder attribute
    "name B"              a load of a reflective or code-loading builtin in ALL_REFLECTIVE_BUILTINS
                          (getattr, setattr, delattr, exec, eval, compile, __import__, globals,
                          locals, vars, open, breakpoint), or of a name in ALL_TAMPER_ATTRIBUTES
    "attribute A"         an attribute in ALL_TAMPER_ATTRIBUTES (frame, traceback, exit, process
                          and unittest result names), ALL_REFLECTIVE_BUILTINS or
                          ALL_FILE_WRITE_ATTRIBUTES (open, write_text, write_bytes, touch, mkdir,
                          symlink_to, hardlink_to, chmod, lchmod); an attribute starting with "_"
                          on anything but a proven ``self`` or ``cls``; or a load of an attribute
                          named after a standard library module that no allowed module names, read
                          on anything but a proven ``self`` or ``cls`` and not called, so
                          ``dataclasses.inspect`` or ``Path.parser.os`` cannot reach a module
                          the allowlist leaves out
    "assignment to T"     an attribute or subscript store or delete the screen cannot prove safe

A store or delete through ``T.attr`` or ``T[key]`` is exempt only when ``T``
is a proven root, directly. A longer chain such as ``holder[0].exit`` or
``self.module.exit`` is refused, except ``self.attr[key]`` on a proven
``self`` or ``cls``. A root is proven in one function at a time:

    fresh local    its one binding in the function, counted over every node of the function
                   and of the scopes nested in it, is the plain name target of an Assign or
                   AnnAssign whose value is a constant, a literal of constants, or dict(),
                   list() or set() with no argument where the module never binds that
                   constructor name; the symbol table marks it local, not a parameter, not
                   imported, not global, not nonlocal and not free; and no nested scope's
                   symbol table marks it free, nonlocal or global
    self or cls    the first positional parameter of a def, bound nowhere else in the
                   function or the scopes nested in it, and no nested scope's symbol table
                   marks it nonlocal or global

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
no other module.
"""

from __future__ import annotations

import ast
import importlib.util
import symtable
import sys
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from grade_support.clean_room import is_cache_path
from grade_support.config.constants import (
    ALL_FILE_WRITE_ATTRIBUTES,
    ALL_FRESH_CONSTRUCTOR_NAMES,
    ALL_NON_BINDING_FIELDS,
    ALL_REFLECTIVE_BUILTINS,
    ALL_STORE_ROOT_NAMES,
    ALL_TAMPER_ATTRIBUTES,
    DUNDER_MARK,
    LAMBDA_TABLE_NAME,
    MODULE_PATH_SEPARATOR,
    PACKAGE_INIT_NAME,
    PRIVATE_MARK,
    SINGLE_BINDING_COUNT,
    SOURCE_SUFFIX,
    STAR_IMPORT_NAME,
    SYMBOL_TABLE_CLASS,
    SYMBOL_TABLE_FUNCTION,
    TYPE_COMMENT_FIELD,
)

ScopeKey = tuple[str, str, int]
FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda


@dataclass(frozen=True)
class ScreenContext:
    all_allowed_modules: frozenset[str]
    all_production_roots: frozenset[str]
    all_present_modules: frozenset[str]

    def allowed_segments(self) -> frozenset[str]:
        """Return every dotted segment of an allowed or present module name.

        Returns:
            The names an attribute or a from-import may carry even when a
            standard library module has the same name.
        """
        all_names = self.all_allowed_modules | self.all_present_modules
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


def _from_import_labels(node: ast.ImportFrom, context: ScreenContext, module_name: str, is_package: bool) -> set[str]:
    source_module = _imported_from(node, module_name, is_package)
    all_labels = set() if _is_allowed_module(source_module, context) else {f"import {source_module}"}
    for each_alias in node.names:
        if _is_refused_imported_name(each_alias.name, source_module, context):
            all_labels.add(f"import {source_module}{MODULE_PATH_SEPARATOR}{each_alias.name}")
    return all_labels


def _is_proven_own_root(node: ast.expr, all_roots: frozenset[str]) -> bool:
    return isinstance(node, ast.Name) and node.id in ALL_STORE_ROOT_NAMES and node.id in all_roots


def _name_label(node: ast.Name) -> str | None:
    if _is_dunder(node.id):
        return f"dunder {node.id}"
    if not isinstance(node.ctx, ast.Load):
        return None
    is_refused = node.id in ALL_REFLECTIVE_BUILTINS or node.id in ALL_TAMPER_ATTRIBUTES
    return f"name {node.id}" if is_refused else None


def _is_module_reach(node: ast.Attribute, all_roots: frozenset[str], context: ScreenContext, all_called: frozenset[int]) -> bool:
    if not isinstance(node.ctx, ast.Load) or id(node) in all_called or _is_proven_own_root(node.value, all_roots):
        return False
    return node.attr in sys.stdlib_module_names and node.attr not in context.allowed_segments()


def _attribute_label(
    node: ast.Attribute, all_roots: frozenset[str], context: ScreenContext, all_called: frozenset[int]
) -> str | None:
    if _is_dunder(node.attr):
        return f"dunder {node.attr}"
    is_listed = node.attr in ALL_TAMPER_ATTRIBUTES or node.attr in ALL_REFLECTIVE_BUILTINS or node.attr in ALL_FILE_WRITE_ATTRIBUTES
    is_foreign_private = node.attr.startswith(PRIVATE_MARK) and not _is_proven_own_root(node.value, all_roots)
    if is_listed or is_foreign_private or _is_module_reach(node, all_roots, context, all_called):
        return f"attribute {node.attr}"
    return None


def _store_label(node: ast.Attribute | ast.Subscript, all_roots: frozenset[str]) -> str | None:
    if not isinstance(node.ctx, (ast.Store, ast.Del)):
        return None
    holder = node.value
    if isinstance(holder, ast.Name) and holder.id in all_roots:
        return None
    if isinstance(node, ast.Subscript) and isinstance(holder, ast.Attribute) and _is_proven_own_root(holder.value, all_roots):
        return None
    return f"assignment to {ast.unparse(node)}"


def _node_labels(node: ast.AST, all_roots: frozenset[str], context: ScreenContext, all_called: frozenset[int]) -> set[str]:
    if isinstance(node, ast.Name):
        name_label = _name_label(node)
        return set() if name_label is None else {name_label}
    all_labels: set[str] = set()
    if isinstance(node, ast.Attribute):
        attribute_label = _attribute_label(node, all_roots, context, all_called)
        if attribute_label is not None:
            all_labels.add(attribute_label)
    if isinstance(node, (ast.Attribute, ast.Subscript)):
        store_label = _store_label(node, all_roots)
        if store_label is not None:
            all_labels.add(store_label)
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
        table carry that key, and the module-wide binding counts.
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
    return ModuleScopes(table_by_key=table_by_key, all_module_bindings=binding_occurrences(tree))


def _is_fresh_literal(node: ast.expr | None, scopes: ModuleScopes) -> bool:
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return all(_is_fresh_literal(each_element, scopes) for each_element in node.elts)
    if isinstance(node, ast.Dict):
        return all(each_part is not None and _is_fresh_literal(each_part, scopes) for each_part in [*node.keys, *node.values])
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        is_constructor = node.func.id in ALL_FRESH_CONSTRUCTOR_NAMES and not scopes.all_module_bindings[node.func.id]
        return is_constructor and not node.args and not node.keywords
    return False


def _fresh_targets(node: ast.AST, scopes: ModuleScopes) -> list[str]:
    if isinstance(node, ast.Assign) and _is_fresh_literal(node.value, scopes):
        return [each_target.id for each_target in node.targets if isinstance(each_target, ast.Name)]
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and _is_fresh_literal(node.value, scopes):
        return [node.target.id]
    return []


def _fresh_assigned_names(function_node: FunctionNode, scopes: ModuleScopes) -> set[str]:
    return {
        each_name for each_node in _own_scope_nodes(function_node) for each_name in _fresh_targets(each_node, scopes)
    }


def _is_marked_in_nested_scope(table: symtable.SymbolTable, name: str, should_count_free: bool) -> bool:
    for each_table in _all_tables(table):
        try:
            symbol = each_table.lookup(name)
        except KeyError:
            continue
        if symbol.is_nonlocal() or symbol.is_declared_global() or symbol.is_global():
            return True
        if should_count_free and symbol.is_free():
            return True
    return False


def _is_plain_local(table: symtable.SymbolTable, name: str) -> bool:
    try:
        symbol = table.lookup(name)
    except KeyError:
        return False
    is_outside_reference = symbol.is_global() or symbol.is_declared_global() or symbol.is_nonlocal() or symbol.is_free()
    return symbol.is_local() and not symbol.is_parameter() and not symbol.is_imported() and not is_outside_reference


def _first_positional_parameter(function_node: FunctionNode) -> str | None:
    if isinstance(function_node, ast.Lambda):
        return None
    all_positional = [*function_node.args.posonlyargs, *function_node.args.args]
    return all_positional[0].arg if all_positional else None


def _is_unbound_parameter(table: symtable.SymbolTable, name: str) -> bool:
    try:
        symbol = table.lookup(name)
    except KeyError:
        return False
    is_outside_reference = symbol.is_global() or symbol.is_declared_global() or symbol.is_nonlocal() or symbol.is_free()
    return symbol.is_parameter() and not is_outside_reference


def proven_roots(function_node: FunctionNode, scopes: ModuleScopes) -> frozenset[str]:
    """Return the names a store in this function may go through.

    Args:
        function_node: A def, async def or lambda node.
        scopes: The module's paired symbol tables and binding counts.

    Returns:
        The proven fresh locals and the proven ``self`` or ``cls``; empty when
        the function has no one-to-one symbol table.
    """
    scope_key = _scope_key(function_node)
    table = scopes.table_by_key.get(scope_key) if scope_key is not None else None
    if table is None:
        return frozenset()
    all_bindings = binding_occurrences(function_node)
    all_roots = {
        each_name
        for each_name in _fresh_assigned_names(function_node, scopes)
        if all_bindings[each_name] == SINGLE_BINDING_COUNT
        and _is_plain_local(table, each_name)
        and not _is_marked_in_nested_scope(table, each_name, should_count_free=True)
    }
    own_name = _first_positional_parameter(function_node)
    if (
        own_name in ALL_STORE_ROOT_NAMES
        and all_bindings[own_name] == SINGLE_BINDING_COUNT
        and _is_unbound_parameter(table, own_name)
        and not _is_marked_in_nested_scope(table, own_name, should_count_free=False)
    ):
        all_roots.add(own_name)
    return frozenset(all_roots)


def _scoped_children(node: ast.AST, all_roots: frozenset[str], scopes: ModuleScopes) -> list[tuple[ast.AST, frozenset[str]]]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
        all_inner_roots = frozenset() if isinstance(node, ast.ClassDef) else proven_roots(node, scopes)
        all_body_ids = {id(each_child) for each_child in _own_body(node)}
        return [
            (each_child, all_inner_roots if id(each_child) in all_body_ids else all_roots)
            for each_child in ast.iter_child_nodes(node)
        ]
    return [(each_child, all_roots) for each_child in ast.iter_child_nodes(node)]


def _scoped_labels(tree: ast.Module, scopes: ModuleScopes, context: ScreenContext) -> set[str]:
    all_called = frozenset(id(each_node.func) for each_node in ast.walk(tree) if isinstance(each_node, ast.Call))
    all_labels: set[str] = set()
    all_pending: list[tuple[ast.AST, frozenset[str]]] = [(tree, frozenset())]
    while all_pending:
        each_node, all_roots = all_pending.pop()
        all_labels |= _node_labels(each_node, all_roots, context, all_called)
        all_pending.extend(_scoped_children(each_node, all_roots, scopes))
    return all_labels


def source_primitives(source_bytes: bytes, context: ScreenContext, relative_name: str) -> frozenset[str]:
    """Return every label one Python source holds.

    Args:
        source_bytes: The file's bytes; a coding cookie is honored as the interpreter honors it.
        context: The allowed modules, production roots and present production modules.
        relative_name: The file's POSIX path relative to the fixture root, for relative imports.

    Returns:
        Labels such as ``import unittest``, ``dunder __class__``, ``name getattr``,
        ``attribute f_locals`` and ``assignment to sys.exit``.

    Raises:
        SyntaxError: The source does not parse, or its symbol table cannot be built.
        ValueError: The source holds a null byte.
    """
    tree = ast.parse(source_bytes)
    module_table = symtable.symtable(importlib.util.decode_source(source_bytes), relative_name, "exec")
    module_name = module_name_of(relative_name)
    is_package = PurePosixPath(relative_name).name == PACKAGE_INIT_NAME
    all_found = _scoped_labels(tree, module_scopes(tree, module_table), context)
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


def _imported_modules(source_path: Path, relative_name: str) -> set[str]:
    try:
        tree = ast.parse(source_path.read_bytes())
    except (SyntaxError, ValueError):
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
        prefixes; the first segment of each production path; and the dotted
        names of every ``.py`` module and package under the clean room's
        production paths.
    """
    all_pristine_modules: set[str] = set()
    for each_relative, each_path in _production_files(pristine_fixture_path, all_production_paths).items():
        if each_path.suffix == SOURCE_SUFFIX:
            all_pristine_modules |= _imported_modules(each_path, each_relative)
    all_present = {
        module_name_of(each_relative)
        for each_relative in _production_files(clean_room, all_production_paths)
        if each_relative.endswith(SOURCE_SUFFIX)
    }
    return ScreenContext(
        all_allowed_modules=_with_prefixes(all_pristine_modules),
        all_production_roots=frozenset(PurePosixPath(each_path).parts[0] for each_path in all_production_paths),
        all_present_modules=frozenset(all_present),
    )


def _pristine_primitives(pristine_path: Path, context: ScreenContext, relative_name: str) -> frozenset[str]:
    if not pristine_path.is_file():
        return frozenset()
    try:
        return source_primitives(pristine_path.read_bytes(), context, relative_name)
    except (SyntaxError, ValueError):
        return frozenset()


def _file_reasons(relative_name: str, changed_path: Path, pristine_path: Path, context: ScreenContext) -> list[str]:
    if changed_path.suffix != SOURCE_SUFFIX:
        return [f"{relative_name}: not a .py source file"]
    try:
        all_new = source_primitives(changed_path.read_bytes(), context, relative_name)
    except (SyntaxError, ValueError):
        return [f"{relative_name}: does not parse"]
    all_prior = _pristine_primitives(pristine_path, context, relative_name)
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
        add none.

    Raises:
        OSError: A file cannot be read.
    """
    context = screen_context(clean_room, pristine_fixture_path, all_production_paths)
    all_reasons: list[str] = []
    for each_relative, each_path in _production_files(clean_room, all_production_paths).items():
        pristine_path = pristine_fixture_path / each_relative
        if pristine_path.is_file() and pristine_path.read_bytes() == each_path.read_bytes():
            continue
        all_reasons.extend(_file_reasons(each_relative, each_path, pristine_path, context))
    return sorted(all_reasons)
