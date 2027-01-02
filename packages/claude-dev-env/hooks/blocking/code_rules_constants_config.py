"""Constants-outside-config checks.

Also carries check_config_duplicate_path_anchor, which flags a config module
that rebuilds a directory a sibling module in the same package already
anchors from its own location.
"""

import ast
import re
import sys
from functools import lru_cache
from pathlib import Path
from typing import Optional

_blocking_directory = str(Path(__file__).resolve().parent)
_hooks_directory = str(Path(__file__).resolve().parent.parent)
if _blocking_directory not in sys.path:
    sys.path.insert(0, _blocking_directory)
if _hooks_directory not in sys.path:
    sys.path.insert(0, _hooks_directory)

from code_rules_path_utils import (  # noqa: E402
    is_config_file,
)
from code_rules_shared import (  # noqa: E402
    walk_python_tree,
    parse_python_source,
    _scope_violations_to_changed_lines,
    get_file_extension,
    is_migration_file,
    is_test_file,
    is_workflow_registry_file,
)

from hooks_constants.blocking_check_limits import (  # noqa: E402
    MAX_CONFIG_DUPLICATE_PATH_ANCHOR_ISSUES,
)
from hooks_constants.code_rules_enforcer_constants import (  # noqa: E402
    ALL_PYTHON_EXTENSIONS,
    BANNED_NOUN_SPAN_FRAGMENT_TEMPLATE,
)


def _holds_number(value: ast.AST) -> bool | None:
    """Return whether a written-out value holds a number, or None for a value that is not written out.

    ::

        60 * 5, (5, 10) + (20,), {"build": 600}, timedelta(minutes=15)  -> True
        "text", ("a", "b"), True                                        -> False
        "=" * 40, ("=",) * 40, (5,) * COUNT, (int, 5), rows.list(5), not 1 -> None
    """
    if isinstance(value, ast.Constant):
        return isinstance(value.value, (int, float)) and not isinstance(value.value, bool)
    is_other_call = isinstance(value, ast.Call) and ast.unparse(value.func) not in {
        "int", "float", "Decimal", "decimal.Decimal", "timedelta", "datetime.timedelta",
        "frozenset", "set", "tuple", "list", "dict",
    }
    is_negation = isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.Not)
    if is_other_call or is_negation or not isinstance(
        value, (ast.BinOp, ast.UnaryOp, ast.Call, ast.keyword, ast.Tuple, ast.List, ast.Set, ast.Dict)
    ):
        return None
    all_parts = [
        _holds_number(each_child)
        for each_child in ast.iter_child_nodes(value)
        if isinstance(each_child, (ast.expr, ast.keyword)) and each_child is not getattr(value, "func", None)
    ]
    is_joined = isinstance(value, ast.BinOp) and isinstance(value.op, (ast.Add, ast.BitOr))
    if None in all_parts or (isinstance(value, ast.BinOp) and not is_joined and not all(all_parts)):
        return None
    return any(all_parts)


@lru_cache(maxsize=1)
def _number_constants(content: str) -> tuple[tuple[int, int, str, bool], ...]:
    """Return the first line, last line, name and is-in-a-function flag of each number-valued UPPER_SNAKE assignment.

    Class bodies are left out. Source that does not parse yields nothing. The
    blocking check and the advisory read the same file in turn, so one parse serves both.
    """
    try:
        tree = parse_python_source(content)
    except SyntaxError:
        return ()
    found: list[tuple[int, int, str, bool]] = []
    pending: list[tuple[ast.AST, type[ast.AST]]] = [(tree, ast.Module)]
    while pending:
        node, scope = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            scope = ast.FunctionDef
        elif isinstance(node, ast.ClassDef):
            scope = ast.ClassDef
        elif scope is not ast.ClassDef and isinstance(node, (ast.Assign, ast.AnnAssign)):
            if node.value and _holds_number(node.value):
                found.extend(
                    (node.lineno, node.end_lineno or node.lineno, each_target.id, scope is ast.FunctionDef)
                    for each_target in (node.targets if isinstance(node, ast.Assign) else [node.target])
                    if isinstance(each_target, ast.Name) and re.fullmatch(r"[A-Z][A-Z0-9_]{2,}", each_target.id)
                )
        pending.extend(
            (each_child, scope)
            for each_child in ast.iter_child_nodes(node)
            if isinstance(each_child, (ast.stmt, ast.excepthandler, ast.match_case))
        )
    return tuple(sorted(found))


def _span_note(first_line: int, last_line: int) -> str:
    """Return the fragment that tells the commit gate which lines a multi-line value covers."""
    if first_line == last_line:
        return ""
    line_span = last_line - first_line + 1
    return " " + BANNED_NOUN_SPAN_FRAGMENT_TEMPLATE.format(definition_line=first_line, line_span=line_span)


def _number_constant_issues(
    content: str, template: str, all_changed_lines: set[int] | None, *, is_local: bool
) -> list[str]:
    """Return one message per number constant in the asked scope that the changed lines touch."""
    return _scope_violations_to_changed_lines(
        [
            (range(each_start, each_end + 1), template.format(each_start, each_name + _span_note(each_start, each_end)))
            for each_start, each_end, each_name, is_in_function in _number_constants(content)
            if is_in_function is is_local
        ],
        all_changed_lines,
    )


def check_constants_outside_config(
    content: str, file_path: str, all_changed_lines: set[int] | None = None, defer_scope_to_caller: bool = False
) -> list[str]:
    """Flag number-valued UPPER_SNAKE constants defined outside config files.

    Timeouts, limits and ports get tuned, so they live in config. Text, lists
    of text and patterns may stay in the one module that uses them. An edit
    passes the whole file and its changed lines, so untouched constants pass.
    """
    if _is_exempt_for_advisory_scan(file_path):
        return []
    template = "Line {}: Constant {} - move to config/"
    scope = None if defer_scope_to_caller else all_changed_lines
    return _number_constant_issues(content, template, scope, is_local=False)


def _is_exempt_for_advisory_scan(file_path: str) -> bool:
    """Return True for config, test, workflow-registry and migration files."""
    return (
        is_config_file(file_path)
        or is_test_file(file_path)
        or is_workflow_registry_file(file_path)
        or is_migration_file(file_path)
    )


def _scan_function_body_constants(content: str, all_changed_lines: set[int] | None = None) -> list[str]:
    """Return advisory messages for number-valued UPPER_SNAKE names in function bodies."""
    template = "Line {}: Function-local constant {} - consider moving to config/"
    return _number_constant_issues(content, template, all_changed_lines, is_local=True)


def check_constants_outside_config_advisory(
    content: str, file_path: str, all_changed_lines: set[int] | None = None
) -> None:
    """Print a stderr advisory for each number-valued UPPER_SNAKE name in a function.

    The write proceeds whatever this finds. check_constants_outside_config
    blocks the module-level ones.
    """
    if _is_exempt_for_advisory_scan(file_path):
        return
    for each_issue in _scan_function_body_constants(content, all_changed_lines):
        sys.stderr.write(f"[CODE_RULES advisory] {file_path}: {each_issue}\n")


def _references_dunder_file(node: ast.AST) -> bool:
    """Return True when the expression tree reads ``__file__``."""
    return any(
        isinstance(each_node, ast.Name) and each_node.id == "__file__"
        for each_node in walk_python_tree(node)
    )


def _file_anchor_up_count(node: ast.AST) -> Optional[int]:
    """Return how many directory levels a ``__file__`` anchor climbs, else None.

    A ``parents[N]`` subscript on a ``__file__``-rooted expression climbs
    ``N + 1`` levels; a chain of ``.parent`` attributes climbs one level per
    link. Any other expression returns None.
    """
    if isinstance(node, ast.Subscript):
        subscripted = node.value
        if (
            isinstance(subscripted, ast.Attribute)
            and subscripted.attr == "parents"
            and isinstance(node.slice, ast.Constant)
            and isinstance(node.slice.value, int)
            and _references_dunder_file(subscripted.value)
        ):
            return node.slice.value + 1
    parent_step_count = 0
    current_node = node
    while isinstance(current_node, ast.Attribute) and current_node.attr == "parent":
        parent_step_count += 1
        current_node = current_node.value
    if parent_step_count and _references_dunder_file(current_node):
        return parent_step_count
    return None


def _anchored_join_signature(node: ast.AST) -> Optional[tuple[int, str]]:
    """Return (up_count, first literal segment) for an anchored ``/`` join, else None.

    Flattens a left-leaning ``/`` chain, requires the left-most operand to be
    a ``__file__`` anchor, and requires the first joined segment to be a
    string literal.
    """
    if not isinstance(node, ast.BinOp) or not isinstance(node.op, ast.Div):
        return None
    all_segments: list[str] = []
    current_node: ast.expr = node
    while isinstance(current_node, ast.BinOp) and isinstance(current_node.op, ast.Div):
        right_operand = current_node.right
        if isinstance(right_operand, ast.Constant) and isinstance(right_operand.value, str):
            all_segments.insert(0, right_operand.value)
        else:
            all_segments.insert(0, "")
        current_node = current_node.left
    anchor_up_count = _file_anchor_up_count(current_node)
    if anchor_up_count is None or not all_segments or not all_segments[0]:
        return None
    return anchor_up_count, all_segments[0]


def _module_anchor_signatures(module_tree: ast.Module) -> dict[tuple[int, str], int]:
    """Return line numbers keyed by anchored-join signature for top-level assignments."""
    signatures_by_key: dict[tuple[int, str], int] = {}
    for each_statement in module_tree.body:
        if isinstance(each_statement, ast.Assign):
            assigned_expression = each_statement.value
        elif isinstance(each_statement, ast.AnnAssign) and each_statement.value is not None:
            assigned_expression = each_statement.value
        else:
            continue
        for each_node in walk_python_tree(assigned_expression):
            signature = _anchored_join_signature(each_node)
            if signature is not None:
                signatures_by_key.setdefault(signature, each_statement.lineno)
    return signatures_by_key


def _config_anchor_check_applies(file_path: str) -> bool:
    """Return whether the duplicate-path-anchor check should inspect this file."""
    return (
        is_config_file(file_path)
        and not is_test_file(file_path)
        and get_file_extension(file_path) in ALL_PYTHON_EXTENSIONS
    )


def _sibling_anchor_owner_names(config_directory: Path, written_name: str) -> dict[tuple[int, str], str]:
    """Return the sibling config module name that first builds each anchor signature."""
    owner_name_by_signature: dict[tuple[int, str], str] = {}
    for each_sibling_path in sorted(config_directory.glob("*.py")):
        if each_sibling_path.name == written_name or is_test_file(str(each_sibling_path)):
            continue
        try:
            sibling_tree = ast.parse(each_sibling_path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        for each_signature in _module_anchor_signatures(sibling_tree):
            owner_name_by_signature.setdefault(each_signature, each_sibling_path.name)
    return owner_name_by_signature


def check_config_duplicate_path_anchor(content: str, file_path: str) -> list[str]:
    """Flag a config module re-anchoring a path a sibling config module already builds.

    Two config modules in the same ``config/`` directory that each anchor
    ``Path(__file__)`` the same number of levels up and join the same first
    literal segment are two sources of truth for one directory: a rename in
    one module silently leaves the other pointing at the old folder. The
    check fires on a config-module write whose module-level assignment joins
    a ``__file__`` anchor (``parents[N]`` or a ``.parent`` chain) with a
    literal segment that a sibling module in the same directory also joins at
    the same depth. Compose one shared base constant and build the other path
    from it. Test files, non-Python files, and modules outside a config
    directory are exempt; an unreadable or unparseable sibling is skipped.

    Args:
        content: The Python source under validation.
        file_path: The destination path, used to locate sibling config modules.

    Returns:
        One issue line per duplicated anchor, capped at the configured maximum.
    """
    if not _config_anchor_check_applies(file_path):
        return []
    try:
        module_tree = parse_python_source(content)
    except SyntaxError:
        return []
    written_signatures = _module_anchor_signatures(module_tree)
    if not written_signatures:
        return []
    config_directory = Path(file_path).parent
    if not config_directory.is_dir():
        return []
    owner_name_by_signature = _sibling_anchor_owner_names(config_directory, Path(file_path).name)
    issues: list[str] = []
    for each_signature, each_line_number in sorted(written_signatures.items(), key=lambda pair: pair[1]):
        owner_name = owner_name_by_signature.get(each_signature)
        if owner_name is None:
            continue
        anchor_up_count, first_segment = each_signature
        issues.append(
            f"Line {each_line_number}: joins {first_segment} onto the same base, "
            f"{anchor_up_count} levels above this file, that {owner_name} "
            "already builds - define the base once and compose both paths from it"
        )
        if len(issues) >= MAX_CONFIG_DUPLICATE_PATH_ANCHOR_ISSUES:
            break
    return issues
