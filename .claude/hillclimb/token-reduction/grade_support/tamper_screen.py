"""Screen the session's production changes against what the pristine fixture already does.

The production code runs inside the check process, so no secret the harness
holds in that process is safe from it. This screen reads the source instead,
before anything runs, and admits only what the pristine fixture project
already does. It walks every file of the clean room under the
``production_paths`` and compares it with the pristine fixture::

    file identical to the pristine one          not screened
    added or changed, suffix other than .py     refused: "not a .py source file", whatever the suffix
    added or changed .py that does not parse    refused: "does not parse"
    added or changed .py                        every label below that the new text holds and
                                                the pristine file of the same path lacks is refused

Labels, read from the abstract syntax tree::

    "import M"            M is an absolute or resolved relative import that is not allowed:
                          a module under a production root must exist as a screened file or
                          package in the clean room; any other module must be one the pristine
                          production files import, or a package prefix of one; a module or a
                          from-imported name with a segment starting with "_" is never allowed;
                          a star import from an absolute module is never allowed
    "dunder N"            any dunder name or dunder attribute
    "name B"              a reflective or code-loading builtin in ALL_REFLECTIVE_BUILTINS
                          (getattr, setattr, delattr, exec, eval, compile, __import__, globals,
                          locals, vars, open, breakpoint)
    "attribute A"         an attribute in ALL_TAMPER_ATTRIBUTES (frame, traceback, exit,
                          process and unittest result names), or an attribute starting with "_"
                          on anything but ``self`` or ``cls``
    "assignment to T"     an attribute or subscript store or delete whose root name is not
                          ``self``, ``cls``, or a name the same function binds to a fresh
                          value (a constant, a literal of constants, or dict(), list(), set())

A file that holds a new label fails the grade with a reason naming the file
and the label, and the check command never starts. The pristine fixture of
this eval root imports only ``collections.abc``, ``dataclasses``,
``pathlib``, ``sys`` and its own ``ledgerflow`` modules, so a change can add
no other module.
"""

from __future__ import annotations

import ast
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from grade_support.clean_room import is_cache_path
from grade_support.config.constants import (
    ALL_FRESH_CONSTRUCTOR_NAMES,
    ALL_REFLECTIVE_BUILTINS,
    ALL_STORE_ROOT_NAMES,
    ALL_TAMPER_ATTRIBUTES,
    DUNDER_MARK,
    MODULE_PATH_SEPARATOR,
    PACKAGE_INIT_NAME,
    PRIVATE_MARK,
    SOURCE_SUFFIX,
    STAR_IMPORT_NAME,
)


@dataclass(frozen=True)
class ScreenContext:
    all_allowed_modules: frozenset[str]
    all_production_roots: frozenset[str]
    all_present_modules: frozenset[str]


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


def _from_import_labels(node: ast.ImportFrom, context: ScreenContext, module_name: str, is_package: bool) -> set[str]:
    source_module = _imported_from(node, module_name, is_package)
    all_labels = set() if _is_allowed_module(source_module, context) else {f"import {source_module}"}
    for each_alias in node.names:
        is_star = each_alias.name == STAR_IMPORT_NAME
        if is_star or each_alias.name.startswith(PRIVATE_MARK):
            all_labels.add(f"import {source_module}{MODULE_PATH_SEPARATOR}{each_alias.name}")
    return all_labels


def _node_label(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        if _is_dunder(node.id):
            return f"dunder {node.id}"
        return f"name {node.id}" if node.id in ALL_REFLECTIVE_BUILTINS else None
    if not isinstance(node, ast.Attribute):
        return None
    if _is_dunder(node.attr):
        return f"dunder {node.attr}"
    is_own_private = isinstance(node.value, ast.Name) and node.value.id in ALL_STORE_ROOT_NAMES
    if node.attr in ALL_TAMPER_ATTRIBUTES or (node.attr.startswith(PRIVATE_MARK) and not is_own_private):
        return f"attribute {node.attr}"
    return None


def _is_fresh_binding(node: ast.expr | None) -> bool:
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return all(_is_fresh_binding(each_element) for each_element in node.elts)
    if isinstance(node, ast.Dict):
        return all(_is_fresh_binding(each_part) for each_part in [*node.keys, *node.values])
    if isinstance(node, ast.Call):
        is_constructor = isinstance(node.func, ast.Name) and node.func.id in ALL_FRESH_CONSTRUCTOR_NAMES
        return is_constructor and not node.args and not node.keywords
    return False


def _function_body_nodes(function_node: ast.AST) -> list[ast.AST]:
    all_found: list[ast.AST] = []
    all_pending = list(ast.iter_child_nodes(function_node))
    while all_pending:
        each_node = all_pending.pop()
        all_found.append(each_node)
        if not isinstance(each_node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            all_pending.extend(ast.iter_child_nodes(each_node))
    return all_found


def _fresh_target_nodes(node: ast.AST) -> list[ast.Name]:
    if isinstance(node, ast.Assign) and _is_fresh_binding(node.value):
        return [each_target for each_target in node.targets if isinstance(each_target, ast.Name)]
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and _is_fresh_binding(node.value):
        return [node.target]
    return []


def _other_bound_names(node: ast.AST) -> set[str]:
    if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
        return {node.id}
    if isinstance(node, ast.arg):
        return {node.arg}
    if isinstance(node, ast.ExceptHandler) and node.name:
        return {node.name}
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return {each_alias.asname or each_alias.name.split(MODULE_PATH_SEPARATOR)[0] for each_alias in node.names}
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return {node.name}
    if isinstance(node, (ast.Global, ast.Nonlocal)):
        return set(node.names)
    return set()


def _fresh_local_names(function_node: ast.AST) -> frozenset[str]:
    """Return the names every binding of which, inside one function, is a fresh value.

    A name also bound any other way in the same function, such as a second
    assignment to a module, a loop target, a parameter or an import, is left
    out, so ``alias = {}`` followed by ``alias = sys`` exempts nothing.

    Args:
        function_node: A function or lambda node.

    Returns:
        The exempt local names.
    """
    all_body_nodes = _function_body_nodes(function_node)
    all_fresh_nodes = [each_target for each_node in all_body_nodes for each_target in _fresh_target_nodes(each_node)]
    all_fresh_node_ids = {id(each_target) for each_target in all_fresh_nodes}
    all_other_names: set[str] = set()
    for each_node in all_body_nodes:
        if id(each_node) not in all_fresh_node_ids:
            all_other_names |= _other_bound_names(each_node)
    return frozenset({each_target.id for each_target in all_fresh_nodes} - all_other_names)


def _root_name(node: ast.expr) -> ast.Name | None:
    current = node
    while isinstance(current, (ast.Attribute, ast.Subscript)):
        current = current.value
    return current if isinstance(current, ast.Name) else None


def _store_label(node: ast.AST, all_local_names: frozenset[str]) -> str | None:
    if not isinstance(node, (ast.Attribute, ast.Subscript)) or not isinstance(node.ctx, (ast.Store, ast.Del)):
        return None
    root = _root_name(node)
    if root is not None and (root.id in ALL_STORE_ROOT_NAMES or root.id in all_local_names):
        return None
    return f"assignment to {ast.unparse(node)}"


def _store_labels(tree: ast.AST) -> set[str]:
    all_labels: set[str] = set()
    all_pending: list[tuple[ast.AST, frozenset[str]]] = [(tree, frozenset())]
    while all_pending:
        each_node, all_local_names = all_pending.pop()
        each_label = _store_label(each_node, all_local_names)
        if each_label is not None:
            all_labels.add(each_label)
        if isinstance(each_node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            all_child_locals = _fresh_local_names(each_node)
        elif isinstance(each_node, ast.ClassDef):
            all_child_locals = frozenset()
        else:
            all_child_locals = all_local_names
        all_pending.extend((each_child, all_child_locals) for each_child in ast.iter_child_nodes(each_node))
    return all_labels


def _labels_of(node: ast.AST, context: ScreenContext, module_name: str, is_package: bool) -> set[str]:
    if isinstance(node, ast.Import):
        return _import_labels(node, context)
    if isinstance(node, ast.ImportFrom):
        return _from_import_labels(node, context, module_name, is_package)
    node_label = _node_label(node)
    return set() if node_label is None else {node_label}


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
        SyntaxError: The source does not parse.
        ValueError: The source holds a null byte.
    """
    tree = ast.parse(source_bytes)
    module_name = module_name_of(relative_name)
    is_package = PurePosixPath(relative_name).name == PACKAGE_INIT_NAME
    all_found = _store_labels(tree)
    for each_node in ast.walk(tree):
        all_found |= _labels_of(each_node, context, module_name, is_package)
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
