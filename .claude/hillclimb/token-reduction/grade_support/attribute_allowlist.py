"""Name the attributes a changed production file may use.

The tamper screen refuses every attribute name outside this allowlist::

    pristine names       record.amount_cents, path.exists, sys.argv: any Attribute.attr,
                         keyword argument name, def name, class-body binding or module name
                         segment of the pristine production files
    builtin type names   text.strip, rows.append, mapping.get: public attributes of str, bytes,
                         int, float, bool, tuple, list, dict, set and frozenset; of
                         decimal.Decimal and the datetime types only when the pristine files
                         import them; never format or format_map

Both sets come from the pristine fixture and the interpreter. A file the
session adds or changes never widens the allowlist: no name its own class
bodies define and no name a clean-room file carries counts.
"""

from __future__ import annotations

import ast
import decimal
from collections.abc import Iterable, Iterator

from grade_support.config.constants import (
    ALL_ATTRIBUTE_TRAVERSING_METHODS,
    ALL_BUILTIN_SCALAR_AND_CONTAINER_TYPES,
    ALL_DATETIME_MODULE_NAMES,
    ALL_DATETIME_TYPES,
    ALL_DECIMAL_MODULE_NAMES,
    DUNDER_MARK,
    MODULE_PATH_SEPARATOR,
    PRIVATE_MARK,
)


def _public_attributes(all_types: Iterable[type]) -> set[str]:
    return {
        each_name
        for each_type in all_types
        for each_name in dir(each_type)
        if not each_name.startswith(PRIVATE_MARK)
        and not each_name.startswith(DUNDER_MARK)
    }


def builtin_type_attributes(all_allowed_modules: frozenset[str]) -> frozenset[str]:
    """Return the public attributes of the builtin types the fixture uses.

    Args:
        all_allowed_modules: The modules the pristine production files import.

    Returns:
        Public attribute names of the builtin scalar and container types, of ``decimal.Decimal``
        when ``decimal`` is imported, and of the datetime types when
        ``datetime`` is imported, without ``format`` and ``format_map``.
    """
    all_types: list[type] = list(ALL_BUILTIN_SCALAR_AND_CONTAINER_TYPES)
    if all_allowed_modules & ALL_DECIMAL_MODULE_NAMES:
        all_types.append(decimal.Decimal)
    if all_allowed_modules & ALL_DATETIME_MODULE_NAMES:
        all_types.extend(ALL_DATETIME_TYPES)
    return frozenset(_public_attributes(all_types) - ALL_ATTRIBUTE_TRAVERSING_METHODS)


def _class_body_names(class_node: ast.ClassDef) -> Iterator[str]:
    for each_statement in class_node.body:
        if isinstance(
            each_statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        ):
            yield each_statement.name
        elif isinstance(each_statement, ast.Assign):
            yield from (
                each_target.id
                for each_target in each_statement.targets
                if isinstance(each_target, ast.Name)
            )
        elif isinstance(each_statement, ast.AnnAssign) and isinstance(
            each_statement.target, ast.Name
        ):
            yield each_statement.target.id


def _class_attributes(tree: ast.AST) -> frozenset[str]:
    return frozenset(
        each_name
        for each_node in ast.walk(tree)
        if isinstance(each_node, ast.ClassDef)
        for each_name in _class_body_names(each_node)
    )


def pristine_attribute_names(
    all_pristine_trees: Iterable[ast.AST], all_pristine_modules: Iterable[str]
) -> frozenset[str]:
    """Return every attribute-like identifier the pristine production files use or define.

    Args:
        all_pristine_trees: The parsed pristine production files.
        all_pristine_modules: The dotted names of the pristine production modules.

    Returns:
        Attribute names, keyword argument names, def names, class-body
        bindings and module name segments.
    """
    all_names: set[str] = {
        each_part
        for each_module in all_pristine_modules
        for each_part in each_module.split(MODULE_PATH_SEPARATOR)
    }
    for each_tree in all_pristine_trees:
        all_names |= _class_attributes(each_tree)
        for each_node in ast.walk(each_tree):
            if isinstance(each_node, ast.Attribute):
                all_names.add(each_node.attr)
            elif isinstance(each_node, ast.keyword) and each_node.arg:
                all_names.add(each_node.arg)
            elif isinstance(each_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                all_names.add(each_node.name)
    return frozenset(all_names)
