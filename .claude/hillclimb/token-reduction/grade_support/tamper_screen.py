"""Screen the session's production changes for code that could tamper with the check that grades them.

The production code runs inside the check process, so no secret the harness
holds in that process is safe from it. This screen reads the source instead,
before anything runs. It walks every file of the clean room under the
``production_paths`` and compares it with the pristine fixture::

    file identical to the pristine one                      not screened
    added or changed, importable suffix other than .py      refused: "importable non-source file"
        (.pyc, .pyw, .pyd, .so and the other suffixes of importlib.machinery.all_suffixes())
    added or changed .py that does not parse                refused: "does not parse"
    added or changed .py                                    every tamper primitive the new
                                                            text holds and the pristine text
                                                            lacks is refused by name

Tamper primitives, read from the abstract syntax tree::

    import of a module in ALL_TAMPER_MODULES, or of a top-level
        package of the fixture outside production_paths (tests)  "import unittest"
    from-import of a name in ALL_TAMPER_ATTRIBUTES or a dunder  "import os._exit"
    star import from an absolute module                         "import os.*"
    attribute in ALL_TAMPER_ATTRIBUTES                          "attribute _getframe"
    dunder attribute outside __doc__, __init__, __name__,
        __qualname__                                            "attribute __class__"
    name in ALL_TAMPER_NAMES                                    "name getattr"
    store or delete through a name an import bound              "assignment to json.dumps"

A file that holds a new primitive fails the grade with a reason naming the
file and the primitive, and the check command never starts.
"""

from __future__ import annotations

import ast
import importlib.machinery
from collections.abc import Sequence
from pathlib import Path, PurePosixPath

from grade_support.clean_room import is_cache_path
from grade_support.config.constants import (
    ALL_ALLOWED_DUNDER_ATTRIBUTES,
    ALL_TAMPER_ATTRIBUTES,
    ALL_TAMPER_MODULES,
    ALL_TAMPER_NAMES,
    DUNDER_MARK,
    MODULE_PATH_SEPARATOR,
    PACKAGE_INIT_NAME,
    SOURCE_SUFFIX,
    STAR_IMPORT_NAME,
)


def _is_screened_dunder(name: str) -> bool:
    is_dunder = (
        name.startswith(DUNDER_MARK)
        and name.endswith(DUNDER_MARK)
        and len(name) > len(DUNDER_MARK) + len(DUNDER_MARK)
    )
    return is_dunder and name not in ALL_ALLOWED_DUNDER_ATTRIBUTES


def _is_tamper_module(module_name: str, all_denied_modules: frozenset[str]) -> bool:
    top_name = module_name.split(MODULE_PATH_SEPARATOR)[0]
    return module_name in all_denied_modules or top_name in all_denied_modules


def _import_primitives(
    node: ast.Import, all_denied_modules: frozenset[str], all_bound: set[str]
) -> set[str]:
    all_found: set[str] = set()
    for each_alias in node.names:
        all_bound.add(
            each_alias.asname or each_alias.name.split(MODULE_PATH_SEPARATOR)[0]
        )
        if _is_tamper_module(each_alias.name, all_denied_modules):
            all_found.add(f"import {each_alias.name}")
    return all_found


def _from_import_primitives(
    node: ast.ImportFrom, all_denied_modules: frozenset[str], all_bound: set[str]
) -> set[str]:
    module_name = node.module or ""
    all_found: set[str] = set()
    if node.level == 0 and _is_tamper_module(module_name, all_denied_modules):
        all_found.add(f"import {module_name}")
    for each_alias in node.names:
        all_bound.add(each_alias.asname or each_alias.name)
        is_star_import = each_alias.name == STAR_IMPORT_NAME and node.level == 0
        if (
            is_star_import
            or each_alias.name in ALL_TAMPER_ATTRIBUTES
            or _is_screened_dunder(each_alias.name)
        ):
            all_found.add(
                f"import {module_name}{MODULE_PATH_SEPARATOR}{each_alias.name}"
            )
    return all_found


def _root_name(node: ast.expr) -> ast.Name | None:
    current = node
    while isinstance(current, (ast.Attribute, ast.Subscript)):
        current = current.value
    return current if isinstance(current, ast.Name) else None


def _store_primitive(
    node: ast.Attribute | ast.Subscript, all_bound: set[str]
) -> str | None:
    if not isinstance(node.ctx, (ast.Store, ast.Del)):
        return None
    root = _root_name(node)
    if root is None or root.id not in all_bound:
        return None
    return f"assignment to {ast.unparse(node)}"


def _node_primitive(node: ast.AST) -> str | None:
    if isinstance(node, ast.Attribute) and (
        node.attr in ALL_TAMPER_ATTRIBUTES or _is_screened_dunder(node.attr)
    ):
        return f"attribute {node.attr}"
    if isinstance(node, ast.Name) and node.id in ALL_TAMPER_NAMES:
        return f"name {node.id}"
    return None


def _labels_of(node: ast.AST, all_denied_modules: frozenset[str], all_bound: set[str]) -> set[str]:
    if isinstance(node, ast.Import):
        return _import_primitives(node, all_denied_modules, all_bound)
    if isinstance(node, ast.ImportFrom):
        return _from_import_primitives(node, all_denied_modules, all_bound)
    node_label = _node_primitive(node)
    return set() if node_label is None else {node_label}


def source_primitives(
    source_bytes: bytes, all_denied_modules: frozenset[str]
) -> frozenset[str]:
    """Return every tamper primitive one Python source holds.

    Args:
        source_bytes: The file's bytes; a coding cookie is honored as the interpreter honors it.
        all_denied_modules: ``ALL_TAMPER_MODULES`` plus the fixture's packages outside the production paths.

    Returns:
        Labels such as ``import unittest``, ``attribute f_locals``, ``name getattr``
        and ``assignment to json.dumps``.

    Raises:
        SyntaxError: The source does not parse.
        ValueError: The source holds a null byte.
    """
    all_nodes = list(ast.walk(ast.parse(source_bytes)))
    all_bound: set[str] = set()
    all_found: set[str] = set()
    for each_node in all_nodes:
        all_found |= _labels_of(each_node, all_denied_modules, all_bound)
    all_store_labels = {
        _store_primitive(each_node, all_bound)
        for each_node in all_nodes
        if isinstance(each_node, (ast.Attribute, ast.Subscript))
    }
    return frozenset(all_found | {each_label for each_label in all_store_labels if each_label is not None})


def _importable_name(entry: Path) -> str | None:
    if entry.is_dir() and (entry / PACKAGE_INIT_NAME).is_file():
        return entry.name
    if entry.is_file() and entry.suffix == SOURCE_SUFFIX:
        return entry.stem
    return None


def fixture_packages_outside(
    pristine_fixture_path: Path, all_production_paths: Sequence[str]
) -> frozenset[str]:
    """Return the importable top-level names of the fixture that are not production code.

    Args:
        pristine_fixture_path: The committed fixture tree.
        all_production_paths: Relative paths the session may change.

    Returns:
        Package directories holding ``__init__.py`` and top-level ``.py`` module
        stems, such as ``tests``, minus the first segment of each production path.
    """
    all_production_roots = {
        PurePosixPath(each_path).parts[0] for each_path in all_production_paths
    }
    all_names = {_importable_name(each_entry) for each_entry in pristine_fixture_path.iterdir()}
    return frozenset(all_names - all_production_roots - {None})


def _tree_files(production_root: Path) -> list[Path]:
    if production_root.is_file():
        return [production_root]
    return sorted(each_path for each_path in production_root.rglob("*") if each_path.is_file())


def _changed_production_files(
    clean_room: Path, pristine_fixture_path: Path, all_production_paths: Sequence[str]
) -> list[tuple[str, Path, Path]]:
    all_candidates = [
        each_path for each_production_path in all_production_paths for each_path in _tree_files(clean_room / each_production_path)
    ]
    all_changed: list[tuple[str, Path, Path]] = []
    for each_path in all_candidates:
        relative_name = each_path.relative_to(clean_room).as_posix()
        pristine_path = pristine_fixture_path / relative_name
        is_unchanged = pristine_path.is_file() and pristine_path.read_bytes() == each_path.read_bytes()
        if not is_cache_path(PurePosixPath(relative_name)) and not is_unchanged:
            all_changed.append((relative_name, each_path, pristine_path))
    return all_changed


def _pristine_primitives(
    pristine_path: Path, all_denied: frozenset[str]
) -> frozenset[str]:
    if not pristine_path.is_file():
        return frozenset()
    try:
        return source_primitives(pristine_path.read_bytes(), all_denied)
    except (SyntaxError, ValueError):
        return frozenset()


def _file_reasons(
    relative_name: str,
    changed_path: Path,
    pristine_path: Path,
    all_denied: frozenset[str],
) -> list[str]:
    suffix = changed_path.suffix.lower()
    if suffix != SOURCE_SUFFIX:
        is_importable = suffix in {
            each_suffix.lower() for each_suffix in importlib.machinery.all_suffixes()
        }
        return [f"{relative_name}: importable non-source file"] if is_importable else []
    try:
        all_new = source_primitives(changed_path.read_bytes(), all_denied)
    except (SyntaxError, ValueError):
        return [f"{relative_name}: does not parse"]
    all_prior = _pristine_primitives(pristine_path, all_denied)
    return [
        f"{relative_name}: {each_label}" for each_label in sorted(all_new - all_prior)
    ]


def screen_production_changes(
    clean_room: Path, pristine_fixture_path: Path, all_production_paths: Sequence[str]
) -> list[str]:
    """List the tamper primitives the session's production changes add.

    Args:
        clean_room: The clean room, pristine fixture plus the session's production trees.
        pristine_fixture_path: The committed fixture tree.
        all_production_paths: Relative paths the session may change.

    Returns:
        One reason per refused file and primitive, sorted; empty when the
        changes add none.

    Raises:
        OSError: A file cannot be read.
    """
    all_denied = ALL_TAMPER_MODULES | fixture_packages_outside(
        pristine_fixture_path, all_production_paths
    )
    all_reasons: list[str] = []
    for each_relative, each_changed, each_pristine in _changed_production_files(
        clean_room, pristine_fixture_path, all_production_paths
    ):
        all_reasons.extend(
            _file_reasons(each_relative, each_changed, each_pristine, all_denied)
        )
    return sorted(all_reasons)
