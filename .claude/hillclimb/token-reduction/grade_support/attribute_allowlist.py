"""Name the attributes a changed production file may use.

The tamper screen refuses every attribute name outside this allowlist::

    pristine names       record.amount_cents, path.exists, sys.argv: any Attribute.attr,
                         keyword argument name, def name, class-body binding or module name
                         segment of the pristine production files
    builtin type names   text.strip, rows.append, mapping.get: public attributes of str, bytes,
                         int, float, bool, tuple, list, dict, set, frozenset, Counter,
                         OrderedDict, defaultdict and deque; of decimal.Decimal and the datetime
                         types only when the pristine files import them; never format or format_map
    library names        typing hints, itertools functions, the admitted collections
                         constructors (Counter, OrderedDict, defaultdict, deque), logging.getLogger and the
                         logger's level methods (debug, info, warning, error, exception, critical)
    session names        Record.chargeback, record.negated(), self.debit_kinds: a def name or
                         class-level binding a session class body defines, or an attribute a
                         method stores through its first parameter, unless the name collides

A colliding name is one that any reachable runtime object already carries,
so a session class can never widen the allowlist to reach it::

    sys.stdout, sys.modules, os.system      in dir() of a collision module or of one of its classes
    TestResult.wasSuccessful, SAVED_STDERR  unittest names and every identifier of the harness
    logger.manager, logger.handlers         attributes of a Logger instance
    inspect, gc, ctypes                     every standard library module name
"""

from __future__ import annotations

import ast
import builtins
import decimal
import functools
import importlib
import logging
import sys
import unittest
from collections.abc import Iterable, Iterator

from grade_support.config.constants import (
    ALL_ATTRIBUTE_TRAVERSING_METHODS,
    ALL_BUILTIN_SCALAR_AND_CONTAINER_TYPES,
    ALL_COLLISION_MODULES,
    ALL_DATETIME_MODULE_NAMES,
    ALL_DATETIME_TYPES,
    ALL_DECIMAL_MODULE_NAMES,
    ALL_HONEST_CONTAINER_TYPES,
    ALL_HONEST_LIBRARY_ATTRIBUTES,
    COLLISION_LOGGER_NAME,
    DUNDER_MARK,
    MODULE_PATH_SEPARATOR,
    PRIVATE_MARK,
    TEXT_ENCODING,
    UNITTEST_HARNESS_PATH,
)


def _public_attributes(all_types: Iterable[type]) -> set[str]:
    return {
        each_name
        for each_type in all_types
        for each_name in dir(each_type)
        if not each_name.startswith(PRIVATE_MARK) and not each_name.startswith(DUNDER_MARK)
    }


def builtin_type_attributes(all_allowed_modules: frozenset[str]) -> frozenset[str]:
    """Return the public attributes of the builtin types and honest library names the fixture may use.

    Args:
        all_allowed_modules: The modules the pristine production files import.

    Returns:
        Public attribute names of the builtin scalar and container types and of
        Counter, OrderedDict, defaultdict and deque, of ``decimal.Decimal`` when
        ``decimal`` is imported, of the datetime types when ``datetime`` is
        imported, and the honest typing, itertools and logging names, without
        ``format`` and ``format_map``.
    """
    all_types: list[type] = [*ALL_BUILTIN_SCALAR_AND_CONTAINER_TYPES, *ALL_HONEST_CONTAINER_TYPES]
    if all_allowed_modules & ALL_DECIMAL_MODULE_NAMES:
        all_types.append(decimal.Decimal)
    if all_allowed_modules & ALL_DATETIME_MODULE_NAMES:
        all_types.extend(ALL_DATETIME_TYPES)
    all_names = _public_attributes(all_types) | ALL_HONEST_LIBRARY_ATTRIBUTES
    return frozenset(all_names - ALL_ATTRIBUTE_TRAVERSING_METHODS)


def _class_body_names(class_node: ast.ClassDef) -> Iterator[str]:
    for each_statement in class_node.body:
        if isinstance(each_statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield each_statement.name
        elif isinstance(each_statement, ast.Assign):
            yield from (each_target.id for each_target in each_statement.targets if isinstance(each_target, ast.Name))
        elif isinstance(each_statement, ast.AnnAssign) and isinstance(each_statement.target, ast.Name):
            yield each_statement.target.id


def _class_attributes(tree: ast.AST) -> frozenset[str]:
    return frozenset(
        each_name
        for each_node in ast.walk(tree)
        if isinstance(each_node, ast.ClassDef)
        for each_name in _class_body_names(each_node)
    )


def receiver_name(function_node: ast.FunctionDef | ast.AsyncFunctionDef) -> str | None:
    """Return the first positional parameter of a method, the ``self`` or ``cls`` it receives.

    Args:
        function_node: A def or async def directly in a class body.

    Returns:
        The parameter name, or None when the method takes no positional parameter.
    """
    all_positional = [*function_node.args.posonlyargs, *function_node.args.args]
    return all_positional[0].arg if all_positional else None


def _is_store_through(node: ast.AST, method_receiver: str | None) -> bool:
    is_store = isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)
    return is_store and isinstance(node.value, ast.Name) and node.value.id == method_receiver


def _method_stores(method_node: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    method_receiver = receiver_name(method_node)
    return {each_node.attr for each_node in ast.walk(method_node) if _is_store_through(each_node, method_receiver)}


def _receiver_stores(class_node: ast.ClassDef) -> set[str]:
    return {
        each_name
        for each_statement in class_node.body
        if isinstance(each_statement, (ast.FunctionDef, ast.AsyncFunctionDef))
        for each_name in _method_stores(each_statement)
    }


def session_attribute_names(all_session_trees: Iterable[ast.AST]) -> frozenset[str]:
    """Return the names the session's class bodies define, before the collision filter.

    ::

        class Record:                   chargeback   a def in a class body
            def chargeback(cls, ...)    kind         a class-level binding
            kind: str                   debit_kinds  a store through the first parameter
            def __init__(self):
                self.debit_kinds = ()

    Args:
        all_session_trees: The parsed production files of the clean room.

    Returns:
        Every def name, class-level binding and receiver store attribute.
    """
    all_trees = list(all_session_trees)
    all_stores = {
        each_name
        for each_tree in all_trees
        for each_node in ast.walk(each_tree)
        if isinstance(each_node, ast.ClassDef)
        for each_name in _receiver_stores(each_node)
    }
    return frozenset(all_stores).union(*(_class_attributes(each_tree) for each_tree in all_trees))


def _module_and_class_names(module_name: str) -> set[str]:
    module = importlib.import_module(module_name)
    all_names = set(dir(module))
    for each_name in dir(module):
        each_member = getattr(module, each_name, None)
        if isinstance(each_member, type):
            all_names.update(dir(each_member))
    return all_names


def _identifier_of(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
        return node.name
    return None


def _harness_identifiers() -> set[str]:
    harness_tree = ast.parse(UNITTEST_HARNESS_PATH.read_text(encoding=TEXT_ENCODING))
    return {each_name for each_node in ast.walk(harness_tree) if (each_name := _identifier_of(each_node)) is not None}


@functools.cache
def collision_names() -> frozenset[str]:
    """Return every name a reachable runtime object already carries.

    Returns:
        The names of every collision module and its classes, the builtins,
        every standard library module name, the harness identifiers, and the
        instance attributes of a Logger and a TestResult.
    """
    all_names: set[str] = set(dir(builtins)) | set(sys.stdlib_module_names) | _harness_identifiers()
    for each_module_name in ALL_COLLISION_MODULES:
        all_names |= _module_and_class_names(each_module_name)
    all_names |= set(vars(logging.getLogger(COLLISION_LOGGER_NAME)))
    all_names |= set(vars(unittest.TestResult()))
    return frozenset(each_name.split(MODULE_PATH_SEPARATOR)[-1] for each_name in all_names)


def pristine_attribute_names(all_pristine_trees: Iterable[ast.AST], all_pristine_modules: Iterable[str]) -> frozenset[str]:
    """Return every attribute-like identifier the pristine production files use or define.

    Args:
        all_pristine_trees: The parsed pristine production files.
        all_pristine_modules: The dotted names of the pristine production modules.

    Returns:
        Attribute names, keyword argument names, def names, class-body
        bindings and module name segments.
    """
    all_names: set[str] = {
        each_part for each_module in all_pristine_modules for each_part in each_module.split(MODULE_PATH_SEPARATOR)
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
