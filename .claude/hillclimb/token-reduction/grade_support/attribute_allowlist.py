"""Name the attributes a changed production file may use, and the class reads it may not make.

The tamper screen refuses every attribute name outside this allowlist::

    pristine names       record.amount_cents, path.exists, sys.argv: any Attribute.attr,
                         keyword argument name, def name, class-body binding or module name
                         segment of the pristine production files
    builtin type names   text.strip, rows.append, mapping.get: public attributes of str, bytes,
                         int, float, bool, tuple, list, dict, set and frozenset; of
                         decimal.Decimal and the datetime types only when the pristine files
                         import them; never format or format_map
    own class names      self.total, or made.total after made = Counter(), when the same
                         file's class body defines total; only on a proven receiver

A file the session adds never widens the allowlist.

A class may reach a caller only through these reads::

    Holder()                       ok: a call
    Holder.from_line(text)         ok: an attribute that is no plain method
    isinstance(entry, Holder)      ok as the direct operand; also except, raise, match,
                                   base class, decorator, and an annotation with no call or walrus
    isinstance(0, grab := Holder)  refused: "class reference Holder"
    Holder.poke(sys)               refused: "unbound method Holder.poke"
    cls.poke(sys), super().poke    refused: "unbound method cls.poke" / "super.poke"
    alias = Holder, return cls     refused: "class reference Holder" / "class reference cls"
    type(entry)                    refused: "name type"
    def isinstance(...): ...       refused: "rebinds builtin isinstance", as for classmethod,
                                   property, staticmethod, super, object, type, and a dataclass
                                   not imported from dataclasses

So a module can never arrive as a method's ``self``.
"""

from __future__ import annotations

import ast
import decimal
from collections import Counter
from collections.abc import Iterable, Iterator

from grade_support.config.constants import (
    ALL_ATTRIBUTE_TRAVERSING_METHODS,
    ALL_BUILTIN_SCALAR_AND_CONTAINER_TYPES,
    ALL_CLASS_TEST_BUILTINS,
    ALL_DATETIME_MODULE_NAMES,
    ALL_DATETIME_TYPES,
    ALL_DECIMAL_MODULE_NAMES,
    ALL_EVALUATING_NODE_TYPES,
    ALL_INSTANCE_KEEPING_CLASS_DECORATORS,
    ALL_RECEIVER_KEEPING_DECORATORS,
    ALL_RECEIVER_PROOF_BUILTINS,
    ALL_UNBINDING_DECORATORS,
    CLASS_OF_BUILTIN,
    CLASS_RECEIVER_NAME,
    CLASS_TEST_ARGUMENT_COUNT,
    DATACLASS_DECORATOR,
    DATACLASSES_MODULE,
    DUNDER_MARK,
    MODULE_PATH_SEPARATOR,
    PRIVATE_MARK,
    SINGLE_DEFINITION_COUNT,
    SUPER_BUILTIN,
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


def own_class_attributes(tree: ast.AST) -> frozenset[str]:
    """Return the def names and bindings of every class body in one file.

    Args:
        tree: The parsed file.

    Returns:
        Names the file defines as class attributes.
    """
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
        all_names |= own_class_attributes(each_tree)
        for each_node in ast.walk(each_tree):
            if isinstance(each_node, ast.Attribute):
                all_names.add(each_node.attr)
            elif isinstance(each_node, ast.keyword) and each_node.arg:
                all_names.add(each_node.arg)
            elif isinstance(each_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                all_names.add(each_node.name)
    return frozenset(all_names)


def _decorator_name(decorator: ast.expr) -> str | None:
    if isinstance(decorator, ast.Name):
        return decorator.id
    if isinstance(decorator, ast.Attribute):
        return decorator.attr
    return None


def _is_unbound_function(function_node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return any(
        _decorator_name(each_decorator) in ALL_UNBINDING_DECORATORS
        for each_decorator in function_node.decorator_list
    )


def _methods_of(
    class_node: ast.ClassDef,
) -> Iterator[ast.FunctionDef | ast.AsyncFunctionDef]:
    for each_statement in class_node.body:
        if isinstance(each_statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield each_statement


def _has_only_instance_keeping_decorators(class_node: ast.ClassDef) -> bool:
    for each_decorator in class_node.decorator_list:
        decorator_target = each_decorator.func if isinstance(each_decorator, ast.Call) else each_decorator
        if not isinstance(decorator_target, ast.Name) or decorator_target.id not in ALL_INSTANCE_KEEPING_CLASS_DECORATORS:
            return False
    return True


def _plain_class_nodes(tree: ast.AST) -> list[ast.ClassDef]:
    all_classes = [each_node for each_node in ast.walk(tree) if isinstance(each_node, ast.ClassDef)]
    all_name_counts = Counter(each_class.name for each_class in all_classes)
    all_candidates = [
        each_class
        for each_class in all_classes
        if not each_class.keywords
        and all_name_counts[each_class.name] == SINGLE_DEFINITION_COUNT
        and _has_only_instance_keeping_decorators(each_class)
    ]
    all_plain_names: set[str] = set()
    is_growing = True
    while is_growing:
        all_new = {
            each_class.name
            for each_class in all_candidates
            if each_class.name not in all_plain_names
            and all(isinstance(each_base, ast.Name) and each_base.id in all_plain_names for each_base in each_class.bases)
        }
        all_plain_names |= all_new
        is_growing = bool(all_new)
    return [each_class for each_class in all_candidates if each_class.name in all_plain_names]


def _keeps_its_receiver(method_node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return all(
        isinstance(each_decorator, ast.Name) and each_decorator.id in ALL_RECEIVER_KEEPING_DECORATORS
        for each_decorator in method_node.decorator_list
    )


def _is_named_elsewhere_in_class(class_node: ast.ClassDef, method_node: ast.AST, method_name: str) -> bool:
    all_method_ids = {id(each_node) for each_node in ast.walk(method_node)}
    return any(
        isinstance(each_node, ast.Name) and each_node.id == method_name and id(each_node) not in all_method_ids
        for each_statement in class_node.body
        for each_node in ast.walk(each_statement)
    )


def method_function_ids(tree: ast.AST) -> frozenset[int]:
    """Return the ids of the defs whose ``self`` or ``cls`` can only be an instance or its class.

    ::

        class Row:                      def add(self): ...           qualifies
            @classmethod / @property    def reset(cls): ...          qualifies
            @staticmethod               def poke(self): ...          refused
            @deco                       def poke(self): ...          refused: deco may call it with sys
            poke = deco(poke)                                        refused: rewrapped in the body
        @deco class Row / class Row(metaclass=M)                     every method refused
        class Row(Imported) / class Row(seed) / a second class Row   every method refused
        @dataclass(frozen=True) class Row, class Row(OtherPlainRow)  methods qualify

    Args:
        tree: The parsed file.

    Returns:
        ``id()`` of each such def node.
    """
    return frozenset(
        id(each_method)
        for each_node in _plain_class_nodes(tree)
        for each_method in _methods_of(each_node)
        if _keeps_its_receiver(each_method) and not _is_named_elsewhere_in_class(each_node, each_method, each_method.name)
    )


def plain_class_names(tree: ast.AST) -> frozenset[str]:
    """Return the classes whose call can only build an instance of the class itself.

    ::

        class Row: ...                          plain
        @dataclass(frozen=True) class Row: ...  plain
        @deco class Row: ...                    not plain: deco may return anything
        class Row(metaclass=M): ...             not plain
        class Row(seed): ...                    not plain: every base must be a plain class here

    Args:
        tree: The parsed file.

    Returns:
        Names of the plain classes the file defines.
    """
    return frozenset(each_node.name for each_node in _plain_class_nodes(tree))


def production_class_names(tree: ast.AST) -> frozenset[str]:
    """Return the name of every class one file defines.

    Args:
        tree: The parsed file.

    Returns:
        Class names, nested classes included.
    """
    return frozenset(each_node.name for each_node in ast.walk(tree) if isinstance(each_node, ast.ClassDef))


def plain_methods(tree: ast.AST) -> frozenset[tuple[str, str]]:
    """Return (class name, method name) for each method that binds an instance as its first argument.

    Args:
        tree: The parsed file.

    Returns:
        Pairs for every def in a class body that is neither a ``staticmethod``
        nor a ``classmethod``.
    """
    return frozenset(
        (each_node.name, each_method.name)
        for each_node in ast.walk(tree)
        if isinstance(each_node, ast.ClassDef)
        for each_method in _methods_of(each_node)
        if not _is_unbound_function(each_method)
    )


def _class_bindings(tree: ast.AST, all_class_names: frozenset[str]) -> dict[str, str]:
    all_bindings = {
        each_node.name: each_node.name
        for each_node in ast.walk(tree)
        if isinstance(each_node, ast.ClassDef)
    }
    for each_node in ast.walk(tree):
        if isinstance(each_node, ast.ImportFrom):
            all_bindings.update(
                {
                    each_alias.asname or each_alias.name: each_alias.name
                    for each_alias in each_node.names
                    if each_alias.name in all_class_names
                }
            )
    return all_bindings


def _is_inert_annotation(annotation: ast.AST) -> bool:
    return not any(isinstance(each_node, ALL_EVALUATING_NODE_TYPES) for each_node in ast.walk(annotation))


def _annotation_ids(tree: ast.AST) -> set[int]:
    all_annotations: list[ast.AST] = []
    for each_node in ast.walk(tree):
        if isinstance(each_node, (ast.arg, ast.AnnAssign)) and each_node.annotation is not None:
            all_annotations.append(each_node.annotation)
        elif isinstance(each_node, (ast.FunctionDef, ast.AsyncFunctionDef)) and each_node.returns is not None:
            all_annotations.append(each_node.returns)
    return {
        id(each_node)
        for each_annotation in all_annotations
        if _is_inert_annotation(each_annotation)
        for each_node in ast.walk(each_annotation)
    }


def _direct_operands(operand: ast.AST | None) -> list[ast.AST]:
    if operand is None:
        return []
    if isinstance(operand, ast.Tuple):
        return list(operand.elts)
    return [operand]


def _class_operand_ids(tree: ast.AST) -> set[int]:
    all_operands: list[ast.AST] = []
    for each_node in ast.walk(tree):
        is_class_test = (
            isinstance(each_node, ast.Call)
            and isinstance(each_node.func, ast.Name)
            and each_node.func.id in ALL_CLASS_TEST_BUILTINS
            and len(each_node.args) == CLASS_TEST_ARGUMENT_COUNT
        )
        if is_class_test:
            all_operands.extend(_direct_operands(each_node.args[1]))
        elif isinstance(each_node, ast.ExceptHandler):
            all_operands.extend(_direct_operands(each_node.type))
        elif isinstance(each_node, ast.Raise):
            all_operands.extend([*_direct_operands(each_node.exc), *_direct_operands(each_node.cause)])
        elif isinstance(each_node, ast.MatchClass):
            all_operands.append(each_node.cls)
        elif isinstance(each_node, ast.ClassDef):
            all_operands.extend([*each_node.bases, *each_node.decorator_list])
        elif isinstance(each_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            all_operands.extend(each_node.decorator_list)
    return {id(each_operand) for each_operand in all_operands}


def _resolved_class(
    node: ast.AST, all_bindings: dict[str, str], all_class_names: frozenset[str]
) -> str | None:
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == SUPER_BUILTIN:
        return SUPER_BUILTIN
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
        return all_bindings.get(node.id)
    if (
        isinstance(node, ast.Attribute)
        and isinstance(node.ctx, ast.Load)
        and node.attr in all_class_names
    ):
        return node.attr
    return None


def _is_dataclass_import(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.ImportFrom)
        and node.module == DATACLASSES_MODULE
        and node.level == 0
        and any(each_alias.name == DATACLASS_DECORATOR and each_alias.asname is None for each_alias in node.names)
    )


def _bound_names(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
        return [node.id]
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, ast.arg):
        return [node.arg]
    if isinstance(node, ast.alias):
        return [node.asname or node.name.split(MODULE_PATH_SEPARATOR)[0]]
    if isinstance(node, (ast.Global, ast.Nonlocal)):
        return list(node.names)
    if isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and node.name:
        return [node.name]
    if isinstance(node, ast.MatchMapping) and node.rest:
        return [node.rest]
    return []


def _rebound_builtin_labels(tree: ast.AST) -> set[str]:
    all_dataclass_imports = sum(1 for each_node in ast.walk(tree) if _is_dataclass_import(each_node))
    all_bindings = Counter(each_name for each_node in ast.walk(tree) for each_name in _bound_names(each_node))
    all_labels = {
        f"rebinds builtin {each_name}"
        for each_name in ALL_RECEIVER_PROOF_BUILTINS
        if all_bindings[each_name] > (all_dataclass_imports if each_name == DATACLASS_DECORATOR else 0)
    }
    if all_dataclass_imports > SINGLE_DEFINITION_COUNT:
        all_labels.add(f"rebinds builtin {DATACLASS_DECORATOR}")
    return all_labels


def receiver_escape_labels(
    tree: ast.AST, all_plain_methods: frozenset[tuple[str, str]], all_production_classes: frozenset[str]
) -> set[str]:
    """Return the labels for class references that could hand a method a module as ``self``.

    Args:
        tree: The parsed file.
        all_plain_methods: (class, method) pairs of every production class, this file's included.
        all_production_classes: The name of every class the production files define.

    Returns:
        ``unbound method C.m`` when an attribute read through a class, or a
        subclass, names a plain method of any production class,
        ``class reference C`` for a class, ``cls`` or ``super()`` loaded in any
        position the module docstring does not list, ``name type`` for a load
        of ``type``, and ``rebinds builtin B`` when the file binds a name the
        receiver proof trusts (``classmethod``, ``property``, ``isinstance``,
        ``super``, ``dataclass`` other than its import from ``dataclasses``).
    """
    all_class_names = all_production_classes | production_class_names(tree)
    all_method_names = frozenset(each_method for _, each_method in all_plain_methods)
    all_bindings = {**_class_bindings(tree, all_class_names), CLASS_RECEIVER_NAME: CLASS_RECEIVER_NAME}
    all_allowed_ids = _annotation_ids(tree) | _class_operand_ids(tree)
    for each_node in ast.walk(tree):
        if isinstance(each_node, ast.Call):
            all_allowed_ids.add(id(each_node.func))
    all_labels = _rebound_builtin_labels(tree)
    for each_node in ast.walk(tree):
        if (
            isinstance(each_node, ast.Name)
            and each_node.id == CLASS_OF_BUILTIN
            and isinstance(each_node.ctx, ast.Load)
        ):
            all_labels.add(f"name {CLASS_OF_BUILTIN}")
        if isinstance(each_node, ast.Attribute):
            receiver_class = _resolved_class(
                each_node.value, all_bindings, all_class_names
            )
            if receiver_class is not None and each_node.attr in all_method_names:
                all_labels.add(f"unbound method {receiver_class}.{each_node.attr}")
            all_allowed_ids.add(id(each_node.value))
        referenced_class = _resolved_class(each_node, all_bindings, all_class_names)
        if referenced_class is not None and id(each_node) not in all_allowed_ids:
            all_labels.add(f"class reference {referenced_class}")
    return all_labels
