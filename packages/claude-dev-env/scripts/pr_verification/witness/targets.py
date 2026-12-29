from __future__ import annotations

import ast
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from ..config.witness_constants import (
    ALL_IMAGE_FILE_SUFFIXES,
    DOT_SEPARATOR,
    INIT_MODULE_FILENAME,
    PARAM_KIND_KWONLY,
    PARAM_KIND_POSITIONAL_OR_KEYWORD,
    PARAM_KIND_POSONLY,
    PYTHON_FILE_SUFFIX,
    SYMBOL_STATUS_ADDED,
    SYMBOL_STATUS_DELETED,
    SYMBOL_STATUS_MODIFIED,
    TEST_FILE_PREFIX,
    TEST_FILE_SUFFIX,
    UTF8_ENCODING,
)
from .models import CallableTarget, ParameterSpec
from .worktree import ChangedFile, safe_join_in_root


@dataclass(frozen=True)
class TargetDiscovery:
    """Discovered executable targets, visual files, syntax failures, and gaps."""

    all_targets: tuple[CallableTarget, ...]
    all_visual_files: tuple[str, ...]
    all_syntax_errors: tuple[tuple[str, str], ...]
    all_unobservable_files: tuple[str, ...]


def is_test_python_path(relative_path: str) -> bool:
    """Return True when relative_path looks like a Python test module."""
    name = Path(relative_path).name
    return name.startswith(TEST_FILE_PREFIX) or name.endswith(TEST_FILE_SUFFIX)


def is_image_path(relative_path: str) -> bool:
    """Return True when relative_path has a supported image file suffix."""
    return Path(relative_path).suffix.lower() in ALL_IMAGE_FILE_SUFFIXES


def module_name_from_path(relative_path: str) -> str:
    """Convert a relative Python file path into a dotted module name.

    Args:
        relative_path: Repository-relative path to a Python module.

    Returns:
        Dotted Python module path string.
    """
    path_object = Path(relative_path)
    all_parts = list(path_object.parts)
    if all_parts and all_parts[-1] == INIT_MODULE_FILENAME:
        all_parts = all_parts[:-1]
    elif all_parts:
        all_parts[-1] = path_object.stem
    return DOT_SEPARATOR.join(all_parts)


def discover_changed_targets(
    base_root: Path,
    head_root: Path,
    all_changed_files: Sequence[ChangedFile],
) -> TargetDiscovery:
    """Compare base and head trees to find changed Python callables and images.

    Args:
        base_root: Root directory of the base checkout.
        head_root: Root directory of the head checkout.
        all_changed_files: Files changed between base and head.

    Returns:
        TargetDiscovery listing callables, visual paths, syntax errors, and gaps.
    """
    all_targets: list[CallableTarget] = []
    all_visual_files: list[str] = []
    all_syntax_errors: list[tuple[str, str]] = []
    all_unobservable_files: list[str] = []

    resolved_base_root = base_root.resolve()
    resolved_head_root = head_root.resolve()
    for each_file in all_changed_files:
        relative_path = each_file.relative_path
        if is_image_path(relative_path):
            all_visual_files.append(relative_path)
        elif not relative_path.endswith(PYTHON_FILE_SUFFIX):
            all_unobservable_files.append(relative_path)
        elif is_test_python_path(relative_path):
            _syntax_check_test_file(
                head_root,
                resolved_head_root,
                relative_path,
                all_syntax_errors,
            )
        else:
            _collect_python_file_targets(
                base_root,
                head_root,
                resolved_base_root,
                resolved_head_root,
                relative_path,
                all_targets,
                all_syntax_errors,
                all_unobservable_files,
            )

    return TargetDiscovery(
        all_targets=tuple(all_targets),
        all_visual_files=tuple(all_visual_files),
        all_syntax_errors=tuple(all_syntax_errors),
        all_unobservable_files=tuple(all_unobservable_files),
    )


def _syntax_check_test_file(
    head_root: Path,
    resolved_head_root: Path,
    relative_path: str,
    all_syntax_errors: list[tuple[str, str]],
) -> None:
    _tree, head_error = _parse_module(head_root, resolved_head_root, relative_path)
    if head_error is not None:
        all_syntax_errors.append((relative_path, head_error))


def _collect_python_file_targets(
    base_root: Path,
    head_root: Path,
    resolved_base_root: Path,
    resolved_head_root: Path,
    relative_path: str,
    all_targets: list[CallableTarget],
    all_syntax_errors: list[tuple[str, str]],
    all_unobservable_files: list[str],
) -> None:
    base_tree, base_error = _parse_module(base_root, resolved_base_root, relative_path)
    head_tree, head_error = _parse_module(head_root, resolved_head_root, relative_path)
    if head_error is not None:
        all_syntax_errors.append((relative_path, head_error))
        return
    if base_error is not None:
        all_unobservable_files.append(relative_path)
        return

    all_base_functions, all_base_other, all_base_dups = _partition_module_body(base_tree)
    all_head_functions, all_head_other, all_head_dups = _partition_module_body(head_tree)
    all_redefined = sorted(all_base_dups | all_head_dups)
    for each_dup in all_redefined:
        all_unobservable_files.append(f"{relative_path}::{each_dup} (redefined)")
        all_base_functions.pop(each_dup, None)
        all_head_functions.pop(each_dup, None)
    all_file_targets = _diff_function_maps(relative_path, all_base_functions, all_head_functions)
    all_targets.extend(all_file_targets)

    all_non_func_gaps = _diff_non_function_nodes(relative_path, all_base_other, all_head_other)
    all_unobservable_files.extend(all_non_func_gaps)
    if not all_file_targets and not all_non_func_gaps and not all_redefined:
        all_unobservable_files.append(relative_path)


def _parse_module(
    worktree_root: Path,
    resolved_root: Path,
    relative_path: str,
) -> tuple[ast.Module | None, str | None]:
    file_path = safe_join_in_root(resolved_root, relative_path)
    if file_path is None:
        return None, "Python path escapes worktree root"
    if not file_path.is_file():
        return None, None
    try:
        source_text = file_path.read_text(encoding=UTF8_ENCODING)
        return ast.parse(source_text, filename=relative_path), None
    except (OSError, SyntaxError, UnicodeDecodeError) as failure:
        return None, str(failure)


def _is_public_top_level_function(node: ast.stmt) -> bool:
    return isinstance(node, ast.FunctionDef) and not (
        node.name.startswith("__") and node.name.endswith("__")
    )


def _partition_module_body(
    tree: ast.Module | None,
) -> tuple[dict[str, ast.FunctionDef], list[ast.stmt], set[str]]:
    if tree is None:
        return {}, [], set()
    all_functions: dict[str, ast.FunctionDef] = {}
    all_other: list[ast.stmt] = []
    all_duplicates: set[str] = set()
    for each_node in tree.body:
        if _is_public_top_level_function(each_node) and isinstance(each_node, ast.FunctionDef):
            if each_node.name in all_functions:
                all_duplicates.add(each_node.name)
            all_functions[each_node.name] = each_node
        else:
            all_other.append(each_node)
    return all_functions, all_other, all_duplicates


def _diff_non_function_nodes(
    relative_path: str,
    all_base_other: list[ast.stmt],
    all_head_other: list[ast.stmt],
) -> list[str]:
    if len(all_base_other) != len(all_head_other):
        return [f"{relative_path}::<module-body>"]
    for each_base, each_head in zip(all_base_other, all_head_other, strict=True):
        if ast.dump(each_base) != ast.dump(each_head):
            return [f"{relative_path}::<module-body>"]
    return []


def _diff_function_maps(
    relative_path: str,
    all_base_functions: dict[str, ast.FunctionDef],
    all_head_functions: dict[str, ast.FunctionDef],
) -> list[CallableTarget]:
    module_name = module_name_from_path(relative_path)
    all_names = sorted(set(all_base_functions) | set(all_head_functions))
    all_targets: list[CallableTarget] = []
    for each_name in all_names:
        target = _build_target_for_symbol(
            relative_path,
            module_name,
            each_name,
            all_base_functions.get(each_name),
            all_head_functions.get(each_name),
        )
        if target is not None:
            all_targets.append(target)
    return all_targets


def _build_target_for_symbol(
    relative_path: str,
    module_name: str,
    symbol_name: str,
    base_node: ast.FunctionDef | None,
    head_node: ast.FunctionDef | None,
) -> CallableTarget | None:
    if base_node is not None and head_node is not None:
        if ast.dump(base_node) == ast.dump(head_node):
            return None
        base_params = _extract_parameters(base_node)
        head_params = _extract_parameters(head_node)
        has_sig_change = ast.dump(base_node.args) != ast.dump(head_node.args)
        return CallableTarget(
            module_path=relative_path,
            module_name=module_name,
            symbol_name=symbol_name,
            all_parameters=head_params,
            change_status=SYMBOL_STATUS_MODIFIED,
            has_signature_change=has_sig_change,
            all_base_parameters=base_params,
        )
    if head_node is not None:
        return _make_target(relative_path, module_name, symbol_name, head_node, SYMBOL_STATUS_ADDED)
    if base_node is not None:
        return _make_target(relative_path, module_name, symbol_name, base_node, SYMBOL_STATUS_DELETED)
    return None


def _make_target(
    relative_path: str,
    module_name: str,
    symbol_name: str,
    function_node: ast.FunctionDef,
    status: str,
) -> CallableTarget:
    return CallableTarget(
        module_path=relative_path,
        module_name=module_name,
        symbol_name=symbol_name,
        all_parameters=_extract_parameters(function_node),
        change_status=status,
    )


def _extract_parameters(function_node: ast.FunctionDef) -> tuple[ParameterSpec, ...]:
    arguments = function_node.args
    posonly_count = len(arguments.posonlyargs)
    all_positional = [*arguments.posonlyargs, *arguments.args]
    default_offset = len(all_positional) - len(arguments.defaults)
    all_specs = [
        _parameter_spec(
            each_argument,
            arguments.defaults[each_index - default_offset]
            if each_index >= default_offset
            else None,
            PARAM_KIND_POSONLY if each_index < posonly_count else PARAM_KIND_POSITIONAL_OR_KEYWORD,
        )
        for each_index, each_argument in enumerate(all_positional)
    ]
    all_specs.extend(
        _parameter_spec(each_kw_argument, each_kw_default, PARAM_KIND_KWONLY)
        for each_kw_argument, each_kw_default in zip(
            arguments.kwonlyargs, arguments.kw_defaults, strict=False
        )
    )
    return tuple(all_specs)


def _parameter_spec(
    argument_node: ast.arg,
    default_node: ast.expr | None,
    param_kind: str,
) -> ParameterSpec:
    return ParameterSpec(
        name=argument_node.arg,
        type_hint=ast.unparse(argument_node.annotation)
        if argument_node.annotation is not None
        else "",
        has_default=default_node is not None,
        default_repr=ast.unparse(default_node) if default_node is not None else None,
        kind=param_kind,
    )
