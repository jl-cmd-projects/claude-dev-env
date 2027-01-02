"""Import and logging convention checks: check_imports_at_top, check_logging_fstrings, check_logging_adjacent_string_literals, check_windows_api_none, check_naive_datetime_construction, check_e2e_test_naming, check_js_resume_task_enumeration_coverage, check_js_returns_object_schemaless_branch, check_js_sibling_return_object_key_drift, check_js_bare_flag_return_directive, and check_library_print."""

import ast
import re
import sys
from pathlib import Path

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
    is_hook_infrastructure,
    is_spec_file,
    is_test_file,
)

from hooks_constants.blocking_check_limits import (  # noqa: E402
    ALL_ALWAYS_NAIVE_DATETIME_CONSTRUCTORS,
    DATETIME_CLASS_ATTRIBUTE_NAME,
    FROMTIMESTAMP_POSITIONAL_TIMEZONE_ARGUMENT_COUNT,
    MAX_E2E_TEST_NAMING_ISSUES,
    MAX_JS_BARE_FLAG_RETURN_DIRECTIVE_ISSUES,
    MAX_JS_RESUME_TASK_ENUMERATION_ISSUES,
    MAX_JS_RETURNS_OBJECT_SCHEMALESS_ISSUES,
    MAX_JS_SIBLING_RETURN_OBJECT_KEY_DRIFT_ISSUES,
    MAX_LOGGING_ADJACENT_LITERAL_ISSUES,
    MAX_LOGGING_FSTRING_ISSUES,
    MAX_NAIVE_DATETIME_ISSUES,
    MAX_WINDOWS_API_NONE_ISSUES,
    MINIMUM_RESUME_TASK_ENUMERATION_ITEMS,
    MINIMUM_SIBLING_RETURN_OBJECT_KEYS,
    NAIVE_DATETIME_FROMTIMESTAMP_CONSTRUCTOR,
    NAIVE_DATETIME_TIMEZONE_KEYWORD,
    NAIVE_DATETIME_UTCFROMTIMESTAMP_CONSTRUCTOR,
    NAIVE_DATETIME_UTCNOW_CONSTRUCTOR,
    SIBLING_RETURN_OBJECT_EXACT_MISSING_KEY_COUNT,
    SIBLING_RETURN_OBJECT_SINGLE_AGREED_MISSING_KEY_COUNT,
)
from hooks_constants.code_rules_enforcer_constants import (  # noqa: E402
    ADJACENT_STRING_LITERAL_PATTERN,
    ADVISORY_LINE_THRESHOLD_HARD,
    ADVISORY_LINE_THRESHOLD_SOFT,
    ALL_CLI_FILE_PATH_MARKERS,
    ALL_IMPORT_STATEMENT_PREFIXES,
    ALL_JAVASCRIPT_BARE_RETURN_TYPE_EXTRA_CHARACTERS,
    ALL_JAVASCRIPT_BRACKET_CLOSERS,
    ALL_JAVASCRIPT_BRACKET_OPENERS,
    ALL_JAVASCRIPT_CONTROL_FLOW_BLOCK_KEYWORDS,
    ALL_JAVASCRIPT_EXTENSIONS,
    ALL_JAVASCRIPT_IDENTIFIER_EXTRA_CHARACTERS,
    ALL_JAVASCRIPT_PARENTHESIS_FREE_BLOCK_KEYWORDS,
    ALL_JAVASCRIPT_REGEX_PRECEDING_CHARACTERS,
    ALL_JAVASCRIPT_REGEX_PRECEDING_KEYWORDS,
    ALL_JAVASCRIPT_RETURN_TYPE_TERMINATORS,
    ALL_JAVASCRIPT_STRING_DELIMITERS,
    ALL_LOGGING_CALL_METHOD_NAMES,
    ALL_PYTHON_EXTENSIONS,
    ARROW_CONCISE_BODY_OBJECT_LITERAL_OPENING_PATTERN,
    BARE_FLAG_CONTRACT_PATTERN,
    BARE_FLAG_RETURN_DIRECTIVE_PATTERN,
    ENUMERATION_LEADING_CONJUNCTION_PATTERN,
    ENUMERATION_LIST_ITEM_SEPARATOR_PATTERN,
    ENUMERATION_TASK_ITEM_PATTERN,
    FUNCTION_WITH_JSDOC_PATTERN,
    HYPHENATED_TASK_ITEM_PATTERN,
    JAVASCRIPT_ARROW_TOKEN_LENGTH,
    JAVASCRIPT_BLOCK_COMMENT_CLOSER,
    JAVASCRIPT_BLOCK_COMMENT_OPENER,
    JAVASCRIPT_LINE_COMMENT_OPENER,
    JAVASCRIPT_MODULE_SCOPE_SENTINEL,
    JAVASCRIPT_OBJECT_SPREAD_PREFIX,
    JAVASCRIPT_REGEX_DELIMITER,
    JAVASCRIPT_STRING_ESCAPE_CHARACTER,
    JS_OBJECT_KEY_IDENTIFIER_PATTERN,
    JS_OBJECT_METHOD_SHORTHAND_KEY_PATTERN,
    JSDOC_RETURNS_STRUCTURED_OBJECT_PROMISE_PATTERN,
    LOGGING_FSTRING_PATTERN,
    LOGGING_HELPER_FUNCTION_NAME_PATTERN,
    LOGGING_RECEIVER_NAME_PATTERN,
    NOT_INSIDE_TYPE_CHECKING_BLOCK,
    RESUME_TASK_ENUMERATION_PATTERN,
    RETURN_CALL_OPENING_PARENTHESIS_PATTERN,
    RETURN_OBJECT_LITERAL_OPENING_PATTERN,
    SCHEMA_OPTIONS_PROPERTY_KEY_PATTERN,
    SPAWN_AGENT_WITH_JSDOC_PATTERN,
    TASK_DISPATCH_NAME_PATTERN,
    TRIPLE_DOUBLE_QUOTE_DELIMITER,
    TRIPLE_QUOTE_PARITY_DIVISOR,
    TRIPLE_SINGLE_QUOTE_DELIMITER,
    TYPE_CHECKING_BLOCK_PATTERN,
)


def check_imports_at_top(content: str) -> list[str]:
    """Check for imports below the top import block (Python only).

    Two placements are flagged. First, an import inside a function body. Second,
    a module-scope import (indent zero) that sits below the first top-level
    ``def`` or ``class`` definition — the "imports mid-file after functions"
    drift, where the imports never enter a function body yet still break the
    imports-at-top rule. An indented import inside a guarded block below a
    definition (an ``if __name__ == "__main__":`` guard, a ``try`` fallback) is
    left alone because only indent-zero module-scope imports are checked for the
    below-definition case.

    An import lexically inside an ``if TYPE_CHECKING:`` block is exempt.
    An import inside a function body is flagged even if the file uses TYPE_CHECKING
    elsewhere at module scope.

    Only the innermost ``if TYPE_CHECKING:`` block is tracked: a second, nested
    ``if TYPE_CHECKING:`` header overwrites the outer block's indent so that when
    control dedents back to the outer block's body, the tracker resets.

    Known limitation: nested ``if TYPE_CHECKING:`` blocks are NOT supported. After
    a nested inner block ends, subsequent lines at the OUTER block's body indent
    are treated as outside any TYPE_CHECKING scope, so function-body imports there
    WILL be flagged as violations even though they are lexically guarded by the
    outer block. Rewrite to a single top-level ``if TYPE_CHECKING:`` block to avoid
    this false positive. Nested TYPE_CHECKING blocks are rare in practice, so this
    simpler single-level tracking is preferred over maintaining a stack of indent
    levels. The pinned behavior is covered by
    ``test_should_track_only_innermost_type_checking_block``.

    Triple-quoted-string interior lines are skipped. Once a line opens a
    multi-line triple-double-quote or triple-single-quote string (odd count
    of the delimiter), every subsequent line is treated as docstring content
    and exempt from the import-prefix scan until the matching delimiter
    closes the string. Without this tracking, docstring sentences that
    happen to start with ``from `` or ``import `` after stripping (a common
    pattern in narrative docstrings) would fire a false positive.
    """
    issues: list[str] = []
    lines = content.split("\n")
    is_inside_function = False
    has_seen_top_level_definition = False
    function_indent = 0
    module_scope_indent = 0
    type_checking_block_indent = NOT_INSIDE_TYPE_CHECKING_BLOCK
    active_triple_quote_delimiter: str | None = None

    for each_line_number, each_line in enumerate(lines, 1):
        if active_triple_quote_delimiter is not None:
            active_triple_quote_delimiter = _update_triple_quote_state_for_line(
                each_line, active_triple_quote_delimiter
            )
            continue

        stripped = each_line.strip()

        if not stripped:
            continue

        current_indent = len(each_line) - len(each_line.lstrip())

        if type_checking_block_indent != NOT_INSIDE_TYPE_CHECKING_BLOCK:
            if current_indent <= type_checking_block_indent:
                type_checking_block_indent = NOT_INSIDE_TYPE_CHECKING_BLOCK

        type_checking_match = TYPE_CHECKING_BLOCK_PATTERN.match(each_line)
        if type_checking_match:
            type_checking_block_indent = len(type_checking_match.group("indent"))
            active_triple_quote_delimiter = _update_triple_quote_state_for_line(
                each_line, active_triple_quote_delimiter
            )
            continue

        function_match = re.match(r"^(\s*)(async\s+)?def\s+\w+", each_line)
        if function_match:
            is_inside_function = True
            function_indent = len(function_match.group(1)) if function_match.group(1) else 0
            if function_indent == module_scope_indent:
                has_seen_top_level_definition = True
            active_triple_quote_delimiter = _update_triple_quote_state_for_line(
                each_line, active_triple_quote_delimiter
            )
            continue

        class_match = re.match(r"^(\s*)class\s+\w+", each_line)
        if class_match and len(class_match.group(1)) == module_scope_indent:
            has_seen_top_level_definition = True
            active_triple_quote_delimiter = _update_triple_quote_state_for_line(
                each_line, active_triple_quote_delimiter
            )
            continue

        if is_inside_function:
            if current_indent <= function_indent and stripped and not stripped.startswith(("#", "@", ")")):
                is_inside_function = False

        is_inside_type_checking_block = type_checking_block_indent != NOT_INSIDE_TYPE_CHECKING_BLOCK
        if is_inside_function and not is_inside_type_checking_block:
            if stripped.startswith(ALL_IMPORT_STATEMENT_PREFIXES):
                issues.append(f"Line {each_line_number}: Import inside function - move to top of file")

        is_module_scope_import = (
            current_indent == module_scope_indent
            and not is_inside_function
            and not is_inside_type_checking_block
            and stripped.startswith(ALL_IMPORT_STATEMENT_PREFIXES)
        )
        if is_module_scope_import and has_seen_top_level_definition:
            issues.append(
                f"Line {each_line_number}: Import after top-level definition - "
                "move imports to top of file"
            )

        active_triple_quote_delimiter = _update_triple_quote_state_for_line(
            each_line, active_triple_quote_delimiter
        )

    return issues




def _update_triple_quote_state_for_line(
    line_text: str, current_delimiter: str | None
) -> str | None:
    """Return the triple-quote delimiter that remains active after the line.

    Naively counts triple-double-quote and triple-single-quote occurrences.
    An odd count of either delimiter toggles the active state: ``None``
    becomes that delimiter, the same delimiter becomes ``None``. Even counts
    mean the line opens and closes the same delimiter in place (single-line
    docstring or balanced pair) and the active state is unchanged.

    Known limitation: the counter does not distinguish triple quotes that
    appear inside other string contexts (for example, a raw f-string
    containing the literal substring of triple quotes). Such constructs are
    rare in docstring-bearing code; the false-negative risk is acceptable
    to keep the line-walker simple and dependency-free.

    Args:
        line_text: The raw source line whose triple-quote balance is being
            integrated into the running state.
        current_delimiter: The active delimiter at the start of this line,
            or ``None`` when no multi-line string is open.

    Returns:
        The delimiter that remains active after this line, or ``None`` when
        no string is open.
    """
    if current_delimiter is not None:
        if line_text.count(current_delimiter) % TRIPLE_QUOTE_PARITY_DIVISOR == 1:
            return None
        return current_delimiter
    if line_text.count(TRIPLE_DOUBLE_QUOTE_DELIMITER) % TRIPLE_QUOTE_PARITY_DIVISOR == 1:
        return TRIPLE_DOUBLE_QUOTE_DELIMITER
    if line_text.count(TRIPLE_SINGLE_QUOTE_DELIMITER) % TRIPLE_QUOTE_PARITY_DIVISOR == 1:
        return TRIPLE_SINGLE_QUOTE_DELIMITER
    return None


def check_logging_fstrings(content: str) -> list[str]:
    """Check for f-strings in logging calls."""
    issues = []
    pattern = LOGGING_FSTRING_PATTERN

    maximum_issues = MAX_LOGGING_FSTRING_ISSUES
    for each_line_number, each_line in enumerate(content.split("\n"), 1):
        if pattern.search(each_line):
            issues.append(f"Line {each_line_number}: f-string in log call - use format args instead")

        if len(issues) >= maximum_issues:
            break

    return issues


def _logging_call_receiver_name(receiver_node: ast.expr) -> str | None:
    """Return the trailing identifier of a logging-call receiver expression, else None.

    A bare name (``logger.info(...)``) returns its own identifier; an
    attribute chain (``self.logger.info(...)``) returns the attribute
    closest to the call. Any other receiver shape (a call, a subscript, ...)
    returns None, since neither shape names a plain logger reference.
    """
    if isinstance(receiver_node, ast.Name):
        return receiver_node.id
    if isinstance(receiver_node, ast.Attribute):
        return receiver_node.attr
    return None


def _is_logging_call_node(call_node: ast.Call) -> bool:
    """Return True when call_node is a real logging call: a log_* helper or a logger.<method>(...) call."""
    function_reference = call_node.func
    if isinstance(function_reference, ast.Name):
        return bool(LOGGING_HELPER_FUNCTION_NAME_PATTERN.match(function_reference.id))
    if isinstance(function_reference, ast.Attribute):
        if function_reference.attr not in ALL_LOGGING_CALL_METHOD_NAMES:
            return False
        receiver_name = _logging_call_receiver_name(function_reference.value)
        return receiver_name is not None and bool(
            LOGGING_RECEIVER_NAME_PATTERN.match(receiver_name)
        )
    return False


def check_logging_adjacent_string_literals(content: str, file_path: str) -> list[str]:
    """Flag implicit adjacent string-literal concatenation inside a logging call's arguments.

    A log pattern written as two side-by-side literals reads as an editing
    artifact: the pieces join into one string at compile time, so the split
    adds nothing and hides the real message from a plain-text search for the
    full pattern. The check walks the parsed AST for a real logging call (an
    attribute call such as a logger method, or a ``log_*`` helper) and runs
    the adjacent-literal search only against that call's own source segment,
    so text that merely looks like a logging call inside a comment,
    docstring, or other string literal is never a real ``ast.Call`` node and
    is left alone. A single-literal message, an explicit ``+`` join, and
    comma-separated string arguments are all left alone. Test files and
    non-Python files are exempt.

    Args:
        content: The Python source under validation.
        file_path: The destination path, used to skip test files and non-Python.

    Returns:
        One issue line per offending call, capped at the configured maximum.
    """
    if is_test_file(file_path):
        return []
    if get_file_extension(file_path) not in ALL_PYTHON_EXTENSIONS:
        return []
    try:
        tree = parse_python_source(content)
    except SyntaxError:
        return []
    issues: list[str] = []
    for each_node in walk_python_tree(tree):
        if not isinstance(each_node, ast.Call) or not _is_logging_call_node(each_node):
            continue
        call_source_segment = ast.get_source_segment(content, each_node)
        if call_source_segment is None:
            continue
        if not ADJACENT_STRING_LITERAL_PATTERN.search(call_source_segment):
            continue
        issues.append(
            f"Line {each_node.lineno}: adjacent string literals in a logging call - "
            "collapse the implicit concatenation into one literal"
        )
        if len(issues) >= MAX_LOGGING_ADJACENT_LITERAL_ISSUES:
            break
    return issues


def advise_file_line_count(content: str, file_path: str) -> None:
    """Emit non-blocking stderr advisories when a file crosses size smell thresholds.

    Thresholds are smell signals, not hard caps. See CODE_RULES.md "File length guidance"
    for rationale. Soft threshold aligns with Clean Code Chapter Five / Fowler "Large Class".
    Hard threshold matches pylint default max-module-lines and SonarQube S104 default.
    """
    line_count = len(content.splitlines())
    if line_count >= ADVISORY_LINE_THRESHOLD_HARD:
        print(
            f"[CODE_RULES advisory] {file_path}: {line_count} lines - "
            f"exceeds pylint/SonarQube default ({ADVISORY_LINE_THRESHOLD_HARD}); "
            f"strongly consider splitting by responsibility (SRP / cohesion)",
            file=sys.stderr,
        )
    elif line_count >= ADVISORY_LINE_THRESHOLD_SOFT:
        print(
            f"[CODE_RULES advisory] {file_path}: {line_count} lines - "
            f"consider splitting (Clean Code Ch. 5; Fowler 'Large Class' smell)",
            file=sys.stderr,
        )


def check_windows_api_none(content: str) -> list[str]:
    """Check for win32gui calls with None parameter."""
    issues = []
    pattern = re.compile(r"win32gui\.\w+\s*\([^)]*,\s*None\s*\)")

    maximum_issues = MAX_WINDOWS_API_NONE_ISSUES
    for each_line_number, each_line in enumerate(content.split("\n"), 1):
        if pattern.search(each_line):
            issues.append(f"Line {each_line_number}: win32gui call with None - use 0 for unused int params")

        if len(issues) >= maximum_issues:
            break

    return issues


def _attribute_base_is_datetime(attribute_node: ast.Attribute) -> bool:
    """Report whether an attribute access hangs off the ``datetime`` class.

    Covers both import forms: ``datetime.fromtimestamp`` (from
    ``from datetime import datetime``) where the base is a plain name, and
    ``datetime.datetime.fromtimestamp`` (from ``import datetime``) where the base
    is itself a ``.datetime`` attribute access.

    Args:
        attribute_node: The attribute access whose base is examined.

    Returns:
        True when the base resolves to the ``datetime`` class, else False.
    """
    base_node = attribute_node.value
    if isinstance(base_node, ast.Name):
        return base_node.id == DATETIME_CLASS_ATTRIBUTE_NAME
    if isinstance(base_node, ast.Attribute):
        inner_base = base_node.value
        return (
            base_node.attr == DATETIME_CLASS_ATTRIBUTE_NAME
            and isinstance(inner_base, ast.Name)
            and inner_base.id == DATETIME_CLASS_ATTRIBUTE_NAME
        )
    return False


def _is_literal_none(node: ast.expr) -> bool:
    """Report whether an expression is the literal ``None``.

    A ``None`` timezone argument leaves a datetime naive, so it does not count as
    a supplied zone.

    Args:
        node: The argument expression to inspect.

    Returns:
        True when the node is a literal ``None``, else False.
    """
    return isinstance(node, ast.Constant) and node.value is None


def _fromtimestamp_supplies_concrete_timezone(call_node: ast.Call) -> bool:
    """Report whether a ``fromtimestamp`` call pins a real timezone.

    The zone arrives either as a ``tz=`` keyword or as the second positional
    argument, matching the ``datetime.fromtimestamp(timestamp, tz=None)``
    signature. A literal ``None`` in either slot leaves the value naive and does
    not count.

    Args:
        call_node: The ``fromtimestamp`` call to inspect.

    Returns:
        True when a concrete (non-None) timezone is supplied, else False.
    """
    for each_keyword in call_node.keywords:
        if each_keyword.arg == NAIVE_DATETIME_TIMEZONE_KEYWORD:
            return not _is_literal_none(each_keyword.value)
    if len(call_node.args) >= FROMTIMESTAMP_POSITIONAL_TIMEZONE_ARGUMENT_COUNT:
        return not _is_literal_none(call_node.args[1])
    return False


def _naive_datetime_constructor_name(call_node: ast.Call) -> str | None:
    """Return the naive datetime constructor a call uses, or None when it is safe.

    ``utcnow`` and ``utcfromtimestamp`` always build a naive datetime — neither
    accepts a ``tz`` argument, so any such call is flagged. ``fromtimestamp``
    builds a naive datetime only when no timezone pins the zone; a concrete
    timezone counts when supplied as a ``tz=`` keyword or as a second positional
    argument (``datetime.fromtimestamp(stamp, timezone.utc)``), while a literal
    ``None`` in either slot still yields a naive value. Any other call is safe and
    returns None.

    Args:
        call_node: The call expression to classify.

    Returns:
        The constructor name when the call builds a naive datetime, else None.
    """
    call_function = call_node.func
    if not isinstance(call_function, ast.Attribute):
        return None
    if not _attribute_base_is_datetime(call_function):
        return None
    constructor_name = call_function.attr
    if constructor_name in ALL_ALWAYS_NAIVE_DATETIME_CONSTRUCTORS:
        return constructor_name
    if constructor_name != NAIVE_DATETIME_FROMTIMESTAMP_CONSTRUCTOR:
        return None
    if _fromtimestamp_supplies_concrete_timezone(call_node):
        return None
    return constructor_name


def _naive_datetime_remediation(constructor_name: str) -> str:
    """Return the fix guidance for a specific naive datetime constructor.

    ``utcnow`` and ``utcfromtimestamp`` accept no ``tz`` argument, so each points
    at its aware replacement (``now(tz=...)`` and ``fromtimestamp(..., tz=...)``
    on the same datetime class, whichever import form the call used);
    ``fromtimestamp`` keeps its shape and only needs a ``tz=`` argument.

    Args:
        constructor_name: The naive constructor the call used.

    Returns:
        The remediation clause to embed in the emitted issue.
    """
    if constructor_name == NAIVE_DATETIME_UTCNOW_CONSTRUCTOR:
        return "replace utcnow() with now(tz=timezone.utc) on the same datetime class"
    if constructor_name == NAIVE_DATETIME_UTCFROMTIMESTAMP_CONSTRUCTOR:
        return (
            "replace utcfromtimestamp(...) with fromtimestamp(..., tz=timezone.utc) "
            "on the same datetime class"
        )
    return "pass tz= (e.g. tz=timezone.utc)"


def check_naive_datetime_construction(content: str, file_path: str) -> list[str]:
    """Flag naive datetime constructors that invite DST-fold ambiguity.

    ``datetime.fromtimestamp(epoch)`` and ``datetime.utcfromtimestamp(epoch)``
    build a datetime with no timezone, and ``datetime.utcnow()`` does the same for
    the current moment. A later ``.astimezone()`` on that naive value guesses the
    local offset, so a timestamp landing in a daylight-saving fold reads back an
    hour off. The aware replacements differ by constructor: ``fromtimestamp`` takes
    a ``tz=`` keyword or a second positional timezone (``datetime.fromtimestamp(
    stamp, timezone.utc)``); ``utcnow`` becomes ``datetime.now(tz=timezone.utc)``;
    and ``utcfromtimestamp`` becomes ``datetime.fromtimestamp(stamp,
    tz=timezone.utc)`` — neither ``utc`` constructor accepts a ``tz`` argument. A
    plain ``datetime.now()`` is left alone, since it does not derive an instant from
    an epoch value.

    Args:
        content: The source text to inspect.
        file_path: The path the source will be written to, used for exemptions.

    Returns:
        One issue per naive datetime constructor, capped at the module limit.
    """
    if is_test_file(file_path):
        return []
    try:
        parsed_tree = parse_python_source(content)
    except SyntaxError:
        return []

    issues: list[str] = []
    for each_node in walk_python_tree(parsed_tree):
        if not isinstance(each_node, ast.Call):
            continue
        naive_constructor_name = _naive_datetime_constructor_name(each_node)
        if naive_constructor_name is None:
            continue
        remediation = _naive_datetime_remediation(naive_constructor_name)
        issues.append(
            f"Line {each_node.lineno}: naive datetime.{naive_constructor_name}() - "
            f"{remediation} so the instant is unambiguous; call .astimezone() only "
            "when local display is needed (avoids DST-fold ambiguity)"
        )
        if len(issues) >= MAX_NAIVE_DATETIME_ISSUES:
            break

    return issues


def check_e2e_test_naming(content: str, file_path: str) -> list[str]:
    """Check for online/offline in test names (spec files only)."""
    if not is_spec_file(file_path):
        return []

    issues = []
    pattern = re.compile(r'(test|it|describe)\s*\(\s*["\'][^"\']*\b(online|offline)\b[^"\']*["\']', re.IGNORECASE)

    maximum_issues = MAX_E2E_TEST_NAMING_ISSUES
    for each_line_number, each_line in enumerate(content.split("\n"), 1):
        if pattern.search(each_line):
            issues.append(f"Line {each_line_number}: Test name contains online/offline - file scope defines this")

        if len(issues) >= maximum_issues:
            break

    return issues


class _JavaScriptRegionScanner:
    """Walks JavaScript source one character at a time, tracking string,
    comment, and regex regions so a caller can tell code from non-code.

    The scanner holds the region the current character sits in. ``consume``
    advances the state for one character and returns whether that character is
    structural code (``True``) or part of a string, comment, or regex literal
    (``False``).
    """

    def __init__(self) -> None:
        self._active_string_delimiter: str | None = None
        self._is_inside_line_comment = False
        self._is_inside_block_comment = False
        self._is_inside_regex_literal = False
        self._previous_code_character = "\n"
        self._previous_code_word = ""
        self._is_building_code_word = False

    def consume(self, character: str, source: str, index: int) -> bool:
        if self._active_string_delimiter is not None:
            return self._consume_inside_string(character, source, index)
        if self._is_inside_line_comment:
            return self._consume_inside_line_comment(character)
        if self._is_inside_block_comment:
            return self._consume_inside_block_comment(source, index)
        if self._is_inside_regex_literal:
            return self._consume_inside_regex(character, source, index)
        return self._consume_inside_code(character, source, index)

    def _consume_inside_string(self, character: str, source: str, index: int) -> bool:
        if character == self._active_string_delimiter and not _is_escaped(source, index):
            self._active_string_delimiter = None
        return False

    def _consume_inside_line_comment(self, character: str) -> bool:
        if character == "\n":
            self._is_inside_line_comment = False
        return False

    def _consume_inside_block_comment(self, source: str, index: int) -> bool:
        if source[index - 1 : index + 1] == JAVASCRIPT_BLOCK_COMMENT_CLOSER:
            self._is_inside_block_comment = False
        return False

    def _consume_inside_regex(self, character: str, source: str, index: int) -> bool:
        if character == JAVASCRIPT_REGEX_DELIMITER and not _is_escaped(source, index):
            self._is_inside_regex_literal = False
        return False

    def _consume_inside_code(self, character: str, source: str, index: int) -> bool:
        if character in ALL_JAVASCRIPT_STRING_DELIMITERS:
            self._active_string_delimiter = character
            return False
        if source.startswith(JAVASCRIPT_LINE_COMMENT_OPENER, index):
            self._is_inside_line_comment = True
            return False
        if source.startswith(JAVASCRIPT_BLOCK_COMMENT_OPENER, index):
            self._is_inside_block_comment = True
            return False
        if character == JAVASCRIPT_REGEX_DELIMITER and self._is_regex_start():
            self._is_inside_regex_literal = True
            return False
        self._track_preceding_word(character)
        if not character.isspace():
            self._previous_code_character = character
        return True

    def _track_preceding_word(self, character: str) -> None:
        if character.isalnum() or character == "_":
            if not self._is_building_code_word:
                self._previous_code_word = ""
                self._is_building_code_word = True
            self._previous_code_word += character
            return
        if not character.isspace():
            self._previous_code_word = ""
        self._is_building_code_word = False

    def _is_regex_start(self) -> bool:
        if self._previous_code_character in ALL_JAVASCRIPT_REGEX_PRECEDING_CHARACTERS:
            return True
        return self._previous_code_word in ALL_JAVASCRIPT_REGEX_PRECEDING_KEYWORDS


def _is_escaped(source: str, index: int) -> bool:
    backslash_run_length = 0
    scan_index = index - 1
    while scan_index >= 0 and source[scan_index] == JAVASCRIPT_STRING_ESCAPE_CHARACTER:
        backslash_run_length += 1
        scan_index -= 1
    return backslash_run_length % 2 == 1


def _code_position_flags(source: str) -> list[bool]:
    """Return one flag per character: ``True`` for structural code, ``False`` for
    a character inside a string literal, comment, or regex literal.

    A backslash escapes the next character inside a string literal, so a delimiter
    preceded by an odd run of backslashes stays inside the literal and a delimiter
    preceded by an even run (including zero) closes it. A ``/`` opens a regex
    literal only when it sits at an expression position: either the previous
    structural character is a punctuation/operator that precedes an expression, or
    the preceding identifier token is an expression-introducing keyword (``return``,
    ``typeof``, ``case``, ``in``, ``of``, ``do``, ``else``, ``void``, ``delete``,
    ``instanceof``, ``new``, ``yield``, ``await``, ``throw``). After a value it is
    the division operator and is left intact.
    """
    region = _JavaScriptRegionScanner()
    return [
        region.consume(each_character, source, each_index)
        for each_index, each_character in enumerate(source)
    ]


def _blank_non_code_regions(body_text: str) -> str:
    """Replace every non-code region in JavaScript source with spaces.

    A non-code region is a string literal (single-, double-, or backtick-quoted),
    a ``//`` line comment, a ``/* */`` block comment, or a ``/.../`` regex
    literal. Each is blanked to spaces, newlines preserved, so the returned text
    has the same length and line structure as the input while carrying only
    structural code characters.

    Blanking comments and regex literals keeps a stray brace inside either from
    skewing the brace-depth scan that bounds the resume body, and blanking string
    literals keeps a brace inside a prompt string from skewing it the same way.
    """
    code_flags = _code_position_flags(body_text)
    rendered_characters = [
        each_character if (code_flags[each_index] or each_character == "\n") else " "
        for each_index, each_character in enumerate(body_text)
    ]
    return "".join(rendered_characters)


def _dispatched_task_names(resume_body: str) -> set[str]:
    """Return the task names the resume body dispatches on in code position.

    A real dispatch branch (``task === 'fix-verify'``) has its ``task`` keyword in
    structural code; a ``task === '<name>'`` mention inside an agent-prompt string,
    a comment, or a regex literal is prose and its keyword sits in a non-code
    region. Only a match whose ``task`` keyword is at a code position counts, so a
    prose mention is never read as a dispatch branch.
    """
    code_flags = _code_position_flags(resume_body)
    dispatched_tasks: set[str] = set()
    for each_match in TASK_DISPATCH_NAME_PATTERN.finditer(resume_body):
        if code_flags[each_match.start()]:
            dispatched_tasks.add(each_match.group("task"))
    return dispatched_tasks


def _balanced_brace_body(content: str, from_index: int) -> str | None:
    """Return the brace-balanced span of ``content`` starting at the first ``{``.

    Braces inside string literals, comments, and regex literals do not count
    toward the depth: the scan walks a blanked copy where those regions are
    spaces, so only structural braces move the depth. The returned span is a slice
    of the original ``content`` so the caller reads real source for the dispatch
    scan.
    """
    blanked_content = _blank_non_code_regions(content)
    opening_index = blanked_content.find("{", from_index)
    if opening_index == -1:
        return None
    depth = 0
    for each_position in range(opening_index, len(blanked_content)):
        character = blanked_content[each_position]
        if character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if depth == 0:
                return content[opening_index : each_position + 1]
    return content[opening_index:]


def _resume_function_body(content: str, role: str) -> str | None:
    header_pattern = re.compile(
        r"(?:async\s+)?function\s+resume" + re.escape(role) + r"Agent\s*\("
    )
    header_match = header_pattern.search(_blank_non_code_regions(content))
    if header_match is None:
        return None
    bounded_content = content[: _next_top_level_function_index(content, header_match.end())]
    return _balanced_brace_body(bounded_content, header_match.end())


def _next_top_level_function_index(content: str, from_index: int) -> int:
    blanked_content = _blank_non_code_regions(content)
    next_function_match = re.compile(
        r"^(?:async\s+)?function\s+\w+", re.MULTILINE
    ).search(blanked_content, from_index)
    if next_function_match is None:
        return len(content)
    return next_function_match.start()


def _task_list_from_enumeration_text(
    enumeration_text: str, all_dispatched_tasks: frozenset[str]
) -> set[str] | None:
    enumerated_items = ENUMERATION_LIST_ITEM_SEPARATOR_PATTERN.split(enumeration_text)
    task_items = {_strip_leading_conjunction(each_item) for each_item in enumerated_items}
    if not all(ENUMERATION_TASK_ITEM_PATTERN.match(each_item) for each_item in task_items):
        return None
    if not any(HYPHENATED_TASK_ITEM_PATTERN.match(each_item) for each_item in task_items):
        return None
    if len(task_items) < MINIMUM_RESUME_TASK_ENUMERATION_ITEMS and not (task_items & all_dispatched_tasks):
        return None
    return task_items


def _strip_leading_conjunction(enumeration_item: str) -> str:
    stripped_item = enumeration_item.strip()
    return ENUMERATION_LEADING_CONJUNCTION_PATTERN.sub("", stripped_item).strip()


def _enumeration_task_names(
    jsdoc_text: str, all_dispatched_tasks: frozenset[str]
) -> set[str] | None:
    for each_enumeration_match in RESUME_TASK_ENUMERATION_PATTERN.finditer(jsdoc_text):
        enumeration_text = each_enumeration_match.group("enumeration").replace("*", " ")
        task_items = _task_list_from_enumeration_text(enumeration_text, all_dispatched_tasks)
        if task_items is not None:
            return task_items
    return None


def check_js_resume_task_enumeration_coverage(
    content: str, file_path: str
) -> list[str]:
    """Flag a spawn JSDoc whose resume enumeration omits a dispatched task.

    The drift this catches: a ``spawn<Role>Agent`` function carries a JSDoc that
    enumerates the resume tasks of its sibling ``resume<Role>Agent`` in a
    parenthetical ``resume (repair-verify, hardening-verify)`` list, while the
    ``resume<Role>Agent`` body dispatches on a ``task === '<name>'`` branch the
    enumeration never names. A reader who trusts the spawn JSDoc to list every
    step that runs on the session misses the omitted task. This is the JS/.mjs
    slice of Category O6 docstring-prose-vs-implementation drift; the Python
    enforcer's AST docstring checks never inspect JavaScript source.

    A spawn JSDoc binds to its sibling resume function by the shared ``<Role>``
    token (``spawnVerifierAgent`` pairs with ``resumeVerifierAgent``). The check
    reads the sibling resume body's dispatched task set first, then scans each
    standalone-word ``resume (...)`` parenthetical in the JSDoc (a longer word
    ending in ``resume``, such as ``presume (...)``, does not introduce an
    enumeration) and binds to the first that reads as a task list: every comma- or
    ``and``-delimited item (including the Oxford-comma ``a, b, and c`` form, where
    the trailing ``and`` is stripped from the final item) is a single
    dispatch-shaped task token (no embedded spaces, so a descriptive phrase such as
    ``re-establishing the session`` is not a task list, and a later real task list
    still binds when an earlier descriptive parenthetical precedes it) and at least
    one item is hyphenated, proving the prose is a resume-task enumeration
    describing the sibling rather than incidental prose. A multi-item parenthetical
    that clears those gates is a task list. A single-item parenthetical clears them
    only when its lone token is itself one of the sibling's dispatched tasks, so a
    descriptive single hyphenated word such as ``re-entry`` or ``fast-forward`` —
    which names no dispatched task — stays descriptive prose rather than a
    one-item task list. This keeps the enumerated token set a superset of the
    sibling's dispatched task set. The resume body is read up to the next
    top-level ``function`` declaration, and only a ``task === '<name>'`` whose
    ``task`` keyword sits in structural code counts as a dispatch branch: a
    ``task === '<name>'`` mention inside a string literal (any quote flavor), a
    comment, or a regex literal is prose and is skipped. Each
    ``task === '<name>'`` branch name the resume body dispatches on that the
    enumeration omits is flagged.

    Args:
        content: The source text to inspect.
        file_path: The path the source will be written to, used for exemptions.

    Returns:
        One issue per dispatched task name the spawn enumeration omits, capped at
        the module limit.
    """
    if is_test_file(file_path) or is_hook_infrastructure(file_path):
        return []
    if get_file_extension(file_path) not in ALL_JAVASCRIPT_EXTENSIONS:
        return []
    issues: list[str] = []
    for each_spawn_match in SPAWN_AGENT_WITH_JSDOC_PATTERN.finditer(content):
        role = each_spawn_match.group("role")
        resume_body = _resume_function_body(content, role)
        if resume_body is None:
            continue
        dispatched_tasks = _dispatched_task_names(resume_body)
        enumerated_tasks = _enumeration_task_names(
            each_spawn_match.group("jsdoc"), frozenset(dispatched_tasks)
        )
        if not enumerated_tasks:
            continue
        for each_task in sorted(dispatched_tasks - enumerated_tasks):
            issues.append(
                f"spawn{role}Agent() JSDoc resume enumeration omits the "
                f"'{each_task}' task that resume{role}Agent dispatches on — add it "
                "to the parenthetical (Category O6 docstring-vs-implementation drift)"
            )
            if len(issues) >= MAX_JS_RESUME_TASK_ENUMERATION_ISSUES:
                return issues[:MAX_JS_RESUME_TASK_ENUMERATION_ISSUES]
    return issues[:MAX_JS_RESUME_TASK_ENUMERATION_ISSUES]


def _parameter_list_end_index(blanked_content: str, after_open_parenthesis_index: int) -> int:
    """Return the index just past the ``)`` that closes an opened parameter list.

    ``after_open_parenthesis_index`` sits just past the opening ``(``, so the scan
    starts one level deep and walks paren-balanced. A nested ``(`` inside the list
    — a default-value call, a destructure default — does not close the list early.
    """
    depth = 1
    for each_position in range(after_open_parenthesis_index, len(blanked_content)):
        character = blanked_content[each_position]
        if character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
            if depth == 0:
                return each_position + 1
    return len(blanked_content)


def _javascript_function_body(content: str, header_end_index: int) -> str | None:
    """Return the brace-balanced body of the function whose header ends at the index.

    ``header_end_index`` sits just past the opening ``(`` of the parameter list, so
    the scan advances past the paren-balanced parameter list before finding the body
    brace. A destructured parameter (``function f({ ... }) { ... }``) opens a brace
    inside that list; the body brace is the first ``{`` after the list closes, not
    the destructure brace.
    """
    body_search_index = _parameter_list_end_index(
        _blank_non_code_regions(content), header_end_index
    )
    bounded_content = content[: _next_top_level_function_index(content, body_search_index)]
    return _balanced_brace_body(bounded_content, body_search_index)


def _balanced_parenthesis_span(blanked_content: str, opening_index: int) -> str:
    """Return the paren-balanced slice of blanked source starting at an opening ``(``."""
    depth = 0
    for each_position in range(opening_index, len(blanked_content)):
        character = blanked_content[each_position]
        if character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
            if depth == 0:
                return blanked_content[opening_index : each_position + 1]
    return blanked_content[opening_index:]


def _mixed_schema_return_callees(function_body: str) -> set[str]:
    """Return callees a function returns both with and without a schema options object.

    The body is blanked so a brace or keyword inside a prompt string never counts.
    Each ``return <callee>(...)`` whose argument list carries an object literal is
    grouped by whether that argument list also carries a ``schema`` key. A callee
    that appears on both sides marks a function that returns a schema object in one
    branch and a schema-less transcript in another.
    """
    blanked_body = _blank_non_code_regions(function_body)
    schema_bearing_callees: set[str] = set()
    schema_less_callees: set[str] = set()
    for each_return_match in RETURN_CALL_OPENING_PARENTHESIS_PATTERN.finditer(blanked_body):
        argument_span = _balanced_parenthesis_span(blanked_body, each_return_match.end() - 1)
        if "{" not in argument_span:
            continue
        callee_name = each_return_match.group("callee")
        if SCHEMA_OPTIONS_PROPERTY_KEY_PATTERN.search(argument_span) is not None:
            schema_bearing_callees.add(callee_name)
        else:
            schema_less_callees.add(callee_name)
    return schema_bearing_callees & schema_less_callees


def check_js_returns_object_schemaless_branch(content: str, file_path: str) -> list[str]:
    """Flag a JSDoc @returns Promise<object> whose branch returns a transcript string.

    Picture a dispatcher that spawns an agent and returns whatever the agent
    resolves to. Most branches pass a ``schema`` in the agent options, so the agent
    resolves to a structured object — and the JSDoc reads
    ``@returns {Promise<object>}``. But one branch spawns the same agent with no
    schema, so that branch resolves to a plain transcript string. A caller who
    trusts the object contract and reads a field off the result gets undefined on
    that branch.

    The check reads each ``function`` declaration that carries a JSDoc block. When
    the JSDoc promises a ``Promise<object>`` and the body returns one agent helper
    both with a ``schema`` options object and without one, the schema-less branch
    contradicts the object claim and the function is flagged. A function whose every
    return passes a schema, one that returns plain object literals, and one whose
    ``@returns`` already admits a string are all left alone. This is the JS/.mjs
    slice of Category O6 docstring-prose-vs-implementation drift; the Python
    enforcer's AST docstring checks never inspect JavaScript source.

    Args:
        content: The source text to inspect.
        file_path: The path the source will be written to, used for exemptions.

    Returns:
        One issue per function whose object return-type claim a schema-less branch
        contradicts, capped at the module limit.
    """
    if is_test_file(file_path) or is_hook_infrastructure(file_path):
        return []
    if get_file_extension(file_path) not in ALL_JAVASCRIPT_EXTENSIONS:
        return []
    issues: list[str] = []
    for each_match in FUNCTION_WITH_JSDOC_PATTERN.finditer(content):
        if JSDOC_RETURNS_STRUCTURED_OBJECT_PROMISE_PATTERN.search(each_match.group("jsdoc")) is None:
            continue
        function_body = _javascript_function_body(content, each_match.end())
        if function_body is None:
            continue
        mixed_callees = _mixed_schema_return_callees(function_body)
        if not mixed_callees:
            continue
        function_name = each_match.group("name")
        line_number = content.count("\n", 0, each_match.start("name")) + 1
        joined_callees = ", ".join(sorted(mixed_callees))
        issues.append(
            f"Line {line_number}: {function_name}() JSDoc @returns a Promise<object> but a "
            f"branch returns {joined_callees}(...) with a schema-less options object — that "
            "branch resolves to a transcript string, not the structured object the @returns "
            "claims; widen the @returns type to admit the string transcript, or pass a schema "
            "(Category O6 docstring-vs-implementation drift)"
        )
        if len(issues) >= MAX_JS_RETURNS_OBJECT_SCHEMALESS_ISSUES:
            break
    return issues[:MAX_JS_RETURNS_OBJECT_SCHEMALESS_ISSUES]


def _matching_open_parenthesis_index(blanked_content: str, closing_index: int) -> int | None:
    """Return the index of the ``(`` that matches the ``)`` at ``closing_index``."""
    depth = 0
    for each_position in range(closing_index, -1, -1):
        character = blanked_content[each_position]
        if character == ")":
            depth += 1
        elif character == "(":
            depth -= 1
            if depth == 0:
                return each_position
    return None


def _is_return_type_opening_colon(blanked_content: str, colon_index: int) -> bool:
    """Report whether the ``:`` at ``colon_index`` opens a return-type annotation.

    A return-type colon follows the parameter-list ``)`` directly, ignoring any
    whitespace between them. A ``:`` reached elsewhere in the type — the branch
    separator of a TypeScript conditional type (``T extends U ? A : B``) — sits at
    the same bracket depth as the annotation-opening colon but is not preceded by
    ``)``, so it is not the boundary a caller stops the scan on.
    """
    preceding_index = colon_index - 1
    while preceding_index >= 0 and blanked_content[preceding_index].isspace():
        preceding_index -= 1
    return preceding_index >= 0 and blanked_content[preceding_index] == ")"


def _return_type_annotation_colon_index(blanked_content: str, terminator_index: int) -> int | None:
    """Return the index of the ``:`` that opens the return-type annotation.

    Scanning backward from the annotation's terminating bracket at
    ``terminator_index``, nested ``{}``, ``[]``, ``<>``, and ``()`` are balanced so a
    ``:`` inside the type never counts. An arrow ``=>`` inside a function-type
    annotation (``(x: number) => void``) is depth-neutral: both characters are
    skipped so the arrow's ``>`` never counts as a generic closer. A ``:`` reached
    at annotation depth zero is the return-type colon only when it is preceded
    (ignoring whitespace) by the parameter-list ``)`` — a depth-zero ``:`` that
    fails that check is a conditional type's branch separator, so the scan keeps
    going past it rather than stopping there. The result is None when a statement
    boundary (``;`` at depth zero, or an opener that drops the depth below zero) or
    the source start is reached first, so a plain block brace is not read as a
    function body.
    """
    depth = 0
    each_index = terminator_index
    while each_index >= 0:
        character = blanked_content[each_index]
        if character == ">" and each_index > 0 and blanked_content[each_index - 1] == "=":
            each_index -= JAVASCRIPT_ARROW_TOKEN_LENGTH
            continue
        if character in ALL_JAVASCRIPT_BRACKET_CLOSERS or character == ">":
            depth += 1
        elif character in ALL_JAVASCRIPT_BRACKET_OPENERS or character == "<":
            depth -= 1
            if depth < 0:
                return None
        elif depth == 0:
            if character == ":" and _is_return_type_opening_colon(blanked_content, each_index):
                return each_index
            if character == ";":
                return None
        each_index -= 1
    return None


def _is_bare_return_type_character(character: str) -> bool:
    """Report whether ``character`` can appear in a bracket-free return-type annotation.

    A bare return type — a named type (``ParseResult``), a primitive (``void``), a
    qualified name (``Foo.Bar``), or a union of them (``A | B``) — is built from
    letters, digits, ``_``, ``$``, ``.``, ``|``, ``&``, and the whitespace between
    them.
    """
    return (
        character.isalnum()
        or character.isspace()
        or character in ALL_JAVASCRIPT_BARE_RETURN_TYPE_EXTRA_CHARACTERS
    )


def _bare_return_type_annotation_colon_index(
    blanked_content: str, identifier_end_index: int
) -> int | None:
    """Return the ``:`` index that opens a bracket-free return-type annotation.

    A bare return type ends in an identifier character rather than a bracket, so the
    scan walks backward from that last character at ``identifier_end_index`` across the
    type's characters to the return-type ``:``. A closing bracket reached mid-walk
    marks a bracketed segment inside the annotation — a generic union member
    (``Promise<Foo> | Bar``) or a function type (``(x: number) => void``) — so the
    scan hands off to the bracket-balancing walk from that bracket. A ``:`` reached
    mid-walk is the return-type colon only when it is preceded (ignoring
    whitespace) by the parameter-list ``)``; a ``:`` that fails that check is a
    conditional type's branch separator (``T extends U ? A : B``), so the walk
    treats it as an ordinary bare character and keeps going past it. The result is
    None when any other non-bare character is reached first, so a plain block brace
    is not read as a function body.
    """
    for each_index in range(identifier_end_index, -1, -1):
        character = blanked_content[each_index]
        if character == ":":
            if _is_return_type_opening_colon(blanked_content, each_index):
                return each_index
            continue
        if character in ALL_JAVASCRIPT_RETURN_TYPE_TERMINATORS:
            return _return_type_annotation_colon_index(blanked_content, each_index)
        if not _is_bare_return_type_character(character):
            return None
    return None


def _return_type_annotation_colon_index_for_shape(
    blanked_content: str, preceding_index: int
) -> int | None:
    """Return the return-type ``:`` index for the annotation ending at ``preceding_index``.

    A return type ends either in a bracket (``}``, ``>``, ``]`` — an inline object
    literal, a generic, or a tuple type), which balances nested brackets back to the
    colon, or in an identifier character (a named type ``ParseResult``, a primitive
    ``void``, a qualified or union type), which walks back across type characters to
    the colon. The result is None when neither shape reaches a return-type colon.
    """
    if blanked_content[preceding_index] in ALL_JAVASCRIPT_RETURN_TYPE_TERMINATORS:
        return _return_type_annotation_colon_index(blanked_content, preceding_index)
    if _is_bare_return_type_character(blanked_content[preceding_index]):
        return _bare_return_type_annotation_colon_index(blanked_content, preceding_index)
    return None


def _parameter_list_close_index(blanked_content: str, preceding_index: int) -> int | None:
    """Return the index of the parameter-list ``)`` a function body brace follows.

    A plain function body brace follows the ``)`` directly. A TypeScript body brace
    follows a ``: <return type>`` annotation, so the scan walks back across the
    annotation — a bracket-terminated type (``}``, ``>``, ``]``) or a bare
    identifier, primitive, qualified, or union type — to the return-type ``:`` and
    reports the ``)`` before it. The result is None when the brace opens a plain
    block rather than a function body.
    """
    if blanked_content[preceding_index] == ")":
        return preceding_index
    colon_index = _return_type_annotation_colon_index_for_shape(blanked_content, preceding_index)
    if colon_index is None:
        return None
    parenthesis_index = colon_index - 1
    while parenthesis_index >= 0 and blanked_content[parenthesis_index].isspace():
        parenthesis_index -= 1
    if parenthesis_index < 0 or blanked_content[parenthesis_index] != ")":
        return None
    return parenthesis_index


def _bare_word_ending_at(blanked_content: str, end_index: int) -> str:
    """Return the identifier word whose last character sits at ``end_index``."""
    start_index = end_index
    while start_index > 0 and (
        blanked_content[start_index - 1].isalnum()
        or blanked_content[start_index - 1] in ALL_JAVASCRIPT_IDENTIFIER_EXTRA_CHARACTERS
    ):
        start_index -= 1
    return blanked_content[start_index : end_index + 1]


def _is_function_scope_opener(blanked_content: str, brace_index: int) -> bool:
    """Report whether the ``{`` at ``brace_index`` opens a function or arrow body.

    An arrow body follows ``=>``. A function or method body follows the parameter
    list ``)`` — directly, or across a TypeScript ``: <return type>`` annotation of
    any shape (a bracket-terminated object, generic, or tuple type, or a bare
    identifier, primitive, qualified, or union type) — whose matching ``(`` is not
    preceded by a control-flow keyword. A control block (``if``, ``for``,
    ``for await``, ``while``, ``switch``, ``catch``, ``with``) opens a plain block,
    not a scope, so a return inside it belongs to the enclosing function; the
    ``await`` token of a ``for await`` head is the word the lookback reads, so it
    sits in the keyword set. A parenthesis-free block keyword (``else``, ``do``,
    ``try``, ``finally``) opens a plain block the same way, without a parameter
    list to look back across.
    """
    preceding_index = brace_index - 1
    while preceding_index >= 0 and blanked_content[preceding_index].isspace():
        preceding_index -= 1
    if preceding_index < 1:
        return False
    if blanked_content[preceding_index] == ">" and blanked_content[preceding_index - 1] == "=":
        return True
    if blanked_content[preceding_index].isalnum():
        preceding_word = _bare_word_ending_at(blanked_content, preceding_index)
        if preceding_word in ALL_JAVASCRIPT_PARENTHESIS_FREE_BLOCK_KEYWORDS:
            return False
    parameter_close_index = _parameter_list_close_index(blanked_content, preceding_index)
    if parameter_close_index is None:
        return False
    open_parenthesis_index = _matching_open_parenthesis_index(blanked_content, parameter_close_index)
    if open_parenthesis_index is None:
        return False
    keyword_end_index = open_parenthesis_index - 1
    while keyword_end_index >= 0 and blanked_content[keyword_end_index].isspace():
        keyword_end_index -= 1
    preceding_keyword = _bare_word_ending_at(blanked_content, keyword_end_index)
    return preceding_keyword not in ALL_JAVASCRIPT_CONTROL_FLOW_BLOCK_KEYWORDS


def _split_top_level_object_entry_spans(inner_content: str) -> list[tuple[int, int]]:
    """Split object-literal inner text into ``(start, end)`` spans at depth-zero commas.

    Spans index into ``inner_content`` so a caller reads each entry's key from the
    blanked source and its value from the original source at the same offsets.
    """
    spans: list[tuple[int, int]] = []
    depth = 0
    entry_start_index = 0
    for each_index, each_character in enumerate(inner_content):
        if each_character in ALL_JAVASCRIPT_BRACKET_OPENERS:
            depth += 1
        elif each_character in ALL_JAVASCRIPT_BRACKET_CLOSERS:
            depth -= 1
        elif each_character == "," and depth == 0:
            spans.append((entry_start_index, each_index))
            entry_start_index = each_index + 1
    spans.append((entry_start_index, len(inner_content)))
    return spans


def _top_level_colon_index(entry_content: str) -> int | None:
    """Return the index of the first bracket-depth-zero ``:`` in the entry, or None."""
    depth = 0
    for each_index, each_character in enumerate(entry_content):
        if each_character in ALL_JAVASCRIPT_BRACKET_OPENERS:
            depth += 1
        elif each_character in ALL_JAVASCRIPT_BRACKET_CLOSERS:
            depth -= 1
        elif each_character == ":" and depth == 0:
            return each_index
    return None


def _string_literal_value_or_none(value_text: str) -> str | None:
    """Return the string literal's content when the value is one, else None.

    A discriminated-union tag is a string literal (``'created'``). Only the
    leading literal is read — the opening quote is matched to its own closing
    quote (backslash escapes honored) — so trailing non-code such as a comment
    (``'created' /* legacy */``) never leaks into the content, and ``'created'``
    and ``"created"`` carry the same content and compare equal. A value that is
    a boolean, number, variable, call, or other expression is not a tag, so it
    maps to None and never suppresses a drift finding for its key. An unterminated
    literal — no closing quote reached — is malformed source, not a real tag, so it
    also maps to None rather than the raw truncated text.
    """
    if not value_text or value_text[0] not in ALL_JAVASCRIPT_STRING_DELIMITERS:
        return None
    opening_quote = value_text[0]
    for each_index in range(1, len(value_text)):
        if value_text[each_index] == opening_quote and not _is_escaped(value_text, each_index):
            return value_text[1:each_index]
    return None


def _matching_close_brace_index(blanked_content: str, opening_index: int) -> int | None:
    """Return the index of the ``}`` that matches the ``{`` at ``opening_index``."""
    depth = 0
    for each_position in range(opening_index, len(blanked_content)):
        character = blanked_content[each_position]
        if character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if depth == 0:
                return each_position
    return None


def _top_level_object_key_values(
    blanked_content: str, content: str, brace_index: int
) -> dict[str, str | None]:
    """Return each top-level key mapped to its string-literal value, or None.

    The literal begins at the ``{`` at ``brace_index``. Entry boundaries and keys
    come from the already-blanked ``blanked_content``, so a brace, comma, or colon
    inside a nested object, array, call, or string never counts toward a key. Each
    value is read from the original ``content`` at the same offsets, so a string
    discriminant such as ``action: 'created'`` keeps its quote-stripped text; a
    shorthand key, a method-shorthand key, and a non-string value map to None. A
    spread entry, a computed key, and a quoted string-literal key are skipped.
    """
    closing_index = _matching_close_brace_index(blanked_content, brace_index)
    if closing_index is None:
        return {}
    blanked_inner = blanked_content[brace_index + 1 : closing_index]
    inner_start_index = brace_index + 1
    key_values: dict[str, str | None] = {}
    for each_entry_start_index, each_entry_end_index in _split_top_level_object_entry_spans(
        blanked_inner
    ):
        blanked_entry = blanked_inner[each_entry_start_index:each_entry_end_index]
        stripped_entry = blanked_entry.strip()
        if not stripped_entry or stripped_entry.startswith(JAVASCRIPT_OBJECT_SPREAD_PREFIX):
            continue
        colon_index = _top_level_colon_index(blanked_entry)
        if colon_index is None:
            method_shorthand_match = JS_OBJECT_METHOD_SHORTHAND_KEY_PATTERN.match(
                stripped_entry
            )
            if method_shorthand_match is not None:
                key_values[method_shorthand_match.group(1)] = None
                continue
            if not JS_OBJECT_KEY_IDENTIFIER_PATTERN.fullmatch(stripped_entry):
                continue
            key_values[stripped_entry] = None
            continue
        candidate_key = blanked_entry[:colon_index].strip()
        if not JS_OBJECT_KEY_IDENTIFIER_PATTERN.fullmatch(candidate_key):
            continue
        value_start_index = inner_start_index + each_entry_start_index + colon_index + 1
        value_end_index = inner_start_index + each_entry_end_index
        original_value = content[value_start_index:value_end_index].strip()
        key_values[candidate_key] = _string_literal_value_or_none(original_value)
    return key_values


def _return_object_literal_records(content: str) -> list[tuple[int, dict[str, str | None], int]]:
    """Return one record per returned ``{ ... }`` object literal in the JS source.

    A record comes from an explicit ``return { ... }`` or from a concise-body
    arrow's implicit return, ``() => ({ ... })``. Each record pairs a scope id,
    the literal's top-level key-to-string-literal-value map, and its 1-based line
    number. An explicit ``return { ... }`` carries the nearest enclosing function
    or arrow body's scope id, so two such returns share a scope id when that
    enclosing body is the same; a module-top-level return carries the module
    sentinel. A control-flow block does not open a scope, so an early return
    inside an ``if`` block shares its function's scope. A concise-body arrow's
    implicit return carries its own object literal's brace index as a scope id
    instead, since ``=> ({`` never opens a function-scope brace: the arrow's
    return would otherwise be pooled with unrelated sibling returns in whatever
    scope encloses the arrow, and a concise-body arrow has exactly one return, so
    isolating it into its own scope loses no real drift detection.
    """
    blanked_content = _blank_non_code_regions(content)
    explicit_return_brace_indices = {
        each_match.end() - 1
        for each_match in RETURN_OBJECT_LITERAL_OPENING_PATTERN.finditer(blanked_content)
    }
    arrow_concise_body_brace_indices = {
        each_match.end() - 1
        for each_match in ARROW_CONCISE_BODY_OBJECT_LITERAL_OPENING_PATTERN.finditer(
            blanked_content
        )
    }
    return_brace_indices = explicit_return_brace_indices | arrow_concise_body_brace_indices
    records: list[tuple[int, dict[str, str | None], int]] = []
    scope_restore_stack: list[int] = []
    current_scope_id = JAVASCRIPT_MODULE_SCOPE_SENTINEL
    current_line_number = 1
    for each_index, each_character in enumerate(blanked_content):
        if each_character == "\n":
            current_line_number += 1
        elif each_character == "{":
            if each_index in return_brace_indices:
                object_key_values = _top_level_object_key_values(
                    blanked_content, content, each_index
                )
                record_scope_id = (
                    each_index
                    if each_index in arrow_concise_body_brace_indices
                    else current_scope_id
                )
                records.append((record_scope_id, object_key_values, current_line_number))
            scope_restore_stack.append(current_scope_id)
            if _is_function_scope_opener(blanked_content, each_index):
                current_scope_id = each_index
        elif each_character == "}":
            if scope_restore_stack:
                current_scope_id = scope_restore_stack.pop()
    return records


def _shares_differing_string_discriminant(
    all_candidate_key_values: dict[str, str | None],
    all_sibling_key_values: dict[str, str | None],
) -> bool:
    """Report whether two returns share a key carrying differing string literals.

    A shared key whose value is a string literal in both returns but differs between
    them is a discriminated-union tag (``action: 'created'`` versus ``action:
    'skipped-existing'``): the two returns are distinct variants, not one record with
    a drifted field. A boolean or numeric status flag maps to None, so only string
    literals count.
    """
    for each_shared_key in all_candidate_key_values.keys() & all_sibling_key_values.keys():
        candidate_value = all_candidate_key_values[each_shared_key]
        sibling_value = all_sibling_key_values[each_shared_key]
        if candidate_value is None or sibling_value is None:
            continue
        if candidate_value != sibling_value:
            return True
    return False


def _single_missing_sibling_key(
    all_candidate_key_values: dict[str, str | None],
    all_scope_key_value_maps: list[dict[str, str | None]],
) -> str | None:
    """Return the lone key every sibling superset adds to the candidate return.

    A sibling qualifies when the candidate's key set is a proper subset of it,
    exactly one key separates them, and the two returns share no differing
    string-literal discriminant. A discriminated-union variant whose tag differs
    from its sibling is a distinct exit shape, not a drifted record, so it is
    skipped. When every
    qualifying sibling adds the same single key, that key is returned so the caller
    names the omitted field. When qualifying siblings disagree on which key the
    candidate omits, the scope holds distinct exit shapes rather than one drifted
    record, so None is returned, as it is when no sibling qualifies.
    """
    candidate_keys = all_candidate_key_values.keys()
    all_missing_keys: set[str] = set()
    for each_sibling_key_values in all_scope_key_value_maps:
        sibling_keys = each_sibling_key_values.keys()
        if not candidate_keys < sibling_keys:
            continue
        if _shares_differing_string_discriminant(all_candidate_key_values, each_sibling_key_values):
            continue
        extra_keys = sibling_keys - candidate_keys
        if len(extra_keys) == SIBLING_RETURN_OBJECT_EXACT_MISSING_KEY_COUNT:
            all_missing_keys.update(extra_keys)
    if len(all_missing_keys) == SIBLING_RETURN_OBJECT_SINGLE_AGREED_MISSING_KEY_COUNT:
        return next(iter(all_missing_keys))
    return None


def check_js_sibling_return_object_key_drift(content: str, file_path: str) -> list[str]:
    """Flag a return object literal that omits one field a sibling return carries.

    Picture two return paths of the same function or workflow body. Both yield the
    same record, so both list the same fields — except one early return drops a
    single field the other carries. A caller that reads that field off the result
    gets undefined on the short path, while the documented contract and the sibling
    return both promise it.

    Within one function or module scope, the check pairs each ``return { ... }``
    object literal, and each concise-body arrow's implicit ``() => ({ ... })``
    return, against its siblings. A literal whose key set is a proper subset
    of a sibling's, missing exactly one key and carrying at least the minimum key
    count, is flagged for that one missing key. A control-flow block does not open a
    scope, so an early return inside an ``if`` block is compared with the tail
    return of the same function. Three shapes pass: returns differing by two or more
    keys are a distinct exit shape, a discriminated-union variant that shares a
    key carrying a differing string-literal tag with its sibling (``action:
    'created'`` versus ``action: 'skipped-existing'``) is a distinct variant, not a
    drifted record, and a candidate whose qualifying sibling supersets disagree on
    which single key it omits sits among distinct exit shapes rather than one
    drifted record. A TypeScript function whose return type is an inline object,
    generic, or tuple annotation opens its own scope, so its returns are not
    compared with an unrelated function's. This is the JS/.mjs slice of Category O
    doc-vs-implementation drift; the Python enforcer's AST docstring checks never
    inspect JavaScript source.

    Args:
        content: The source text to inspect.
        file_path: The path the source will be written to, used for exemptions.

    Returns:
        One issue per return literal that omits a single sibling field, capped at
        the module limit.
    """
    if is_test_file(file_path) or is_hook_infrastructure(file_path):
        return []
    if get_file_extension(file_path) not in ALL_JAVASCRIPT_EXTENSIONS:
        return []
    records = _return_object_literal_records(content)
    records_by_scope: dict[int, list[tuple[dict[str, str | None], int]]] = {}
    for each_scope_id, each_key_values, each_line_number in records:
        records_by_scope.setdefault(each_scope_id, []).append(
            (each_key_values, each_line_number)
        )
    issues: list[str] = []
    for each_scope_records in records_by_scope.values():
        all_scope_key_value_maps = [each_record[0] for each_record in each_scope_records]
        for each_key_values, each_line_number in each_scope_records:
            if len(each_key_values) < MINIMUM_SIBLING_RETURN_OBJECT_KEYS:
                continue
            missing_key = _single_missing_sibling_key(each_key_values, all_scope_key_value_maps)
            if missing_key is None:
                continue
            issues.append(
                f"Line {each_line_number}: this return object literal omits '{missing_key}' "
                "that a sibling return in the same scope carries — every return path that "
                f"yields this record carries the same keys, so a caller reading '{missing_key}' "
                f"gets undefined on this path; add '{missing_key}' "
                "(Category O doc-vs-implementation return-shape drift)"
            )
            if len(issues) >= MAX_JS_SIBLING_RETURN_OBJECT_KEY_DRIFT_ISSUES:
                return issues
    return issues


def check_js_bare_flag_return_directive(
    content: str,
    file_path: str,
    all_changed_lines: set[int] | None = None,
    defer_scope_to_caller: bool = False,
) -> list[str]:
    """Flag a prose directive that returns a bare status flag a converge workflow rules out.

    Picture the converge workflow preamble. It states the whole contract: the
    Copilot gate time-out value must be the full down result
    ``{sha, clean:false, down:true, findings:[]}``, and it adds "never a bare
    down flag". A later poll step then tells the agent to "return down: true"
    once the attempt budget runs out. That parenthetical repeats the bare flag
    the preamble rules out. A StructuredOutput run whose schema needs every
    field would reject a lone ``{down:true}``, so the shorthand drifts from the
    contract stated earlier in the same file.

    The sweep reads every flag name any preamble in the file rules out ("never
    a bare <name> flag") and reports every ``return <name>: true`` or
    ``return <name>: false`` directive anywhere in the file that repeats one of
    them, with no proximity or ordering check between the two — the contract
    and the directive commonly sit far apart in a converge workflow file, so
    *content* must carry the whole file rather than an edit's changed fragment
    for the sweep to see both halves.
    ``return <word>: <bool>`` never forms the full-result object literal the
    contract requires — whether it lands in agent-prompt prose, a comment, or
    accidental code, the shape itself is never a compliant return. A full
    ``return {sha:..., down:true, ...}`` object literal
    stays untouched, and so does a source that states no such contract. This
    belongs to the JS/.mjs slice of Category O6 docstring-prose-versus-body
    drift, which the Python enforcer's syntax-tree checks never reach.

    Args:
        content: The full file content the Write or Edit would leave on disk.
        file_path: The path the source will be written to, used for exemptions.
        all_changed_lines: Post-edit line numbers the current edit touched, or
            None to treat the whole file as in scope. When provided, a
            violation blocks when its directive line or any of its contract's
            "never a bare <name> flag" lines are among the changed lines, so
            editing either half of the contradiction trips the gate.
        defer_scope_to_caller: When True, return every violation so the
            commit/push gate scopes by added line through its ``Line N:``
            partitioning.

    Returns:
        One issue per bare-flag return directive that repeats a status flag the
        preamble rules out, scoped to the changed lines unless
        *defer_scope_to_caller* is True or *all_changed_lines* is None, capped
        at the module limit.
    """
    if is_test_file(file_path) or is_hook_infrastructure(file_path):
        return []
    if get_file_extension(file_path) not in ALL_JAVASCRIPT_EXTENSIONS:
        return []
    contract_line_numbers_by_flag: dict[str, set[int]] = {}
    contract_matched_phrase_by_flag: dict[str, str] = {}
    for each_contract in BARE_FLAG_CONTRACT_PATTERN.finditer(content):
        folded_flag = each_contract.group("flag").casefold()
        contract_line_number = content.count("\n", 0, each_contract.start()) + 1
        contract_line_numbers_by_flag.setdefault(folded_flag, set()).add(
            contract_line_number
        )
        contract_matched_phrase_by_flag.setdefault(folded_flag, each_contract.group(0))
    if not contract_line_numbers_by_flag:
        return []
    all_violations_in_source_order: list[tuple[set[int], str]] = []
    for each_directive in BARE_FLAG_RETURN_DIRECTIVE_PATTERN.finditer(content):
        forbidden_flag = each_directive.group("flag")
        folded_flag = forbidden_flag.casefold()
        if folded_flag not in contract_line_numbers_by_flag:
            continue
        offending_line = content.count("\n", 0, each_directive.start()) + 1
        contract_matched_phrase = contract_matched_phrase_by_flag[folded_flag]
        message = (
            f"Line {offending_line}: 'return {forbidden_flag}: ...' repeats a bare "
            f"{forbidden_flag} status the same converge workflow forbids "
            f"('{contract_matched_phrase}'); return the whole result object "
            "with every StructuredOutput field set (Category O6 docstring drift)"
        )
        violation_lines = {offending_line} | contract_line_numbers_by_flag[folded_flag]
        all_violations_in_source_order.append((violation_lines, message))
    scoped_issues = _scope_violations_to_changed_lines(
        all_violations_in_source_order,
        all_changed_lines,
        defer_scope_to_caller,
    )
    if defer_scope_to_caller:
        return scoped_issues
    return scoped_issues[:MAX_JS_BARE_FLAG_RETURN_DIRECTIVE_ISSUES]


def _is_cli_entry_point(file_path: str) -> bool:
    path_lower = file_path.lower().replace("\\", "/")
    return any(marker.replace("\\", "/") in path_lower for marker in ALL_CLI_FILE_PATH_MARKERS)


def check_library_print(content: str, file_path: str) -> list[str]:
    if is_test_file(file_path) or is_config_file(file_path) or is_hook_infrastructure(file_path):
        return []
    if _is_cli_entry_point(file_path):
        return []
    if get_file_extension(file_path) not in ALL_PYTHON_EXTENSIONS:
        return []
    try:
        tree = parse_python_source(content)
    except SyntaxError:
        return []
    issues: list[str] = []
    for each_node in walk_python_tree(tree):
        if not isinstance(each_node, ast.Call):
            continue
        function_reference = each_node.func
        if isinstance(function_reference, ast.Name) and function_reference.id == "print":
            issues.append(
                f"Line {each_node.lineno}: Library print() - route through logger or accept an explicit stream parameter"
            )
        elif isinstance(function_reference, ast.Attribute) and function_reference.attr == "write":
            value_node = function_reference.value
            if isinstance(value_node, ast.Attribute) and isinstance(value_node.value, ast.Name):
                if value_node.value.id == "sys" and value_node.attr in {"stdout", "stderr"}:
                    issues.append(
                        f"Line {each_node.lineno}: sys.{value_node.attr}.write - route through logger"
                    )
    return issues
