"""Behavior tests for the code_rules_constants_config code-rules check module."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

_BLOCKING_DIRECTORY = str(Path(__file__).resolve().parent)
_HOOKS_DIRECTORY = str(Path(__file__).resolve().parent.parent)
if _BLOCKING_DIRECTORY not in sys.path:
    sys.path.insert(0, _BLOCKING_DIRECTORY)
if _HOOKS_DIRECTORY not in sys.path:
    sys.path.insert(0, _HOOKS_DIRECTORY)

from code_rules_constants_config import (  # noqa: E402
    _is_exempt_for_advisory_scan,
    _scan_function_body_constants,
    check_constants_outside_config,
    check_constants_outside_config_advisory,
)

code_rules_enforcer = SimpleNamespace(
    _is_exempt_for_advisory_scan=_is_exempt_for_advisory_scan,
    _scan_function_body_constants=_scan_function_body_constants,
    check_constants_outside_config=check_constants_outside_config,
    check_constants_outside_config_advisory=check_constants_outside_config_advisory,
)


CONSTANTS_OUTSIDE_CONFIG_PRODUCTION_FILE_PATH = "packages/app/services/encoding.py"

PRODUCTION_FILE_PATH = "packages/claude-dev-env/hooks/blocking/example_production.py"


def test_is_exempt_for_advisory_scan_returns_true_for_config_file() -> None:
    assert code_rules_enforcer._is_exempt_for_advisory_scan("project/config/constants.py") is True


def test_is_exempt_for_advisory_scan_returns_true_for_test_file() -> None:
    assert code_rules_enforcer._is_exempt_for_advisory_scan("test_example.py") is True


def test_is_exempt_for_advisory_scan_returns_true_for_workflow_registry() -> None:
    assert code_rules_enforcer._is_exempt_for_advisory_scan("app/workflow/states.py") is True


def test_is_exempt_for_advisory_scan_returns_true_for_migration() -> None:
    assert code_rules_enforcer._is_exempt_for_advisory_scan("app/migrations/0001_initial.py") is True


def test_is_exempt_for_advisory_scan_returns_false_for_production_file() -> None:
    assert code_rules_enforcer._is_exempt_for_advisory_scan("packages/myapp/some_module.py") is False


def test_scan_function_body_constants_finds_upper_snake_in_function() -> None:
    source = (
        "def fetch():\n"
        "    MAX_RETRIES = 3\n"
        "    for attempt in range(MAX_RETRIES):\n"
        "        pass\n"
    )
    advisory_issues = code_rules_enforcer._scan_function_body_constants(source)
    assert any("MAX_RETRIES" in issue for issue in advisory_issues)


def test_scan_function_body_constants_does_not_flag_module_level() -> None:
    source = "MAX_RETRIES = 3\n\ndef fetch():\n    pass\n"
    advisory_issues = code_rules_enforcer._scan_function_body_constants(source)
    assert advisory_issues == []


def _advisory_stderr(source: str, capsys: pytest.CaptureFixture[str]) -> str:
    """Run the advisory check over source and hand back what it wrote to stderr.

    The check returns nothing, so stderr is the only place a finding shows up.
    """
    code_rules_enforcer.check_constants_outside_config_advisory(
        source,
        "example_module.py",
    )
    return capsys.readouterr().err


def test_advisory_should_not_flag_class_attribute_after_method_def(capsys: pytest.CaptureFixture[str]) -> None:
    source_with_class_attribute_after_method = (
        "class ExampleModel:\n"
        "    def method_a(self) -> None:\n"
        "        pass\n"
        "\n"
        "    TABLE_NAME = \"example\"\n"
    )
    flagged_names = _advisory_stderr(source_with_class_attribute_after_method, capsys)
    assert flagged_names == "", (
        "Class-level TABLE_NAME attribute must not be flagged as function-local"
    )


def test_advisory_should_still_flag_actual_method_body_constant(capsys: pytest.CaptureFixture[str]) -> None:
    source_with_method_body_constant = (
        "class ExampleModel:\n"
        "    def method_a(self) -> None:\n"
        "        MAXIMUM_RETRIES = 3\n"
        "        return None\n"
    )
    flagged_names = _advisory_stderr(source_with_method_body_constant, capsys)
    assert "MAXIMUM_RETRIES" in flagged_names, (
        f"Method-body UPPER_SNAKE constant must still surface as advisory, "
        f"got: {flagged_names!r}"
    )


def test_advisory_should_flag_annotated_function_body_constant(capsys: pytest.CaptureFixture[str]) -> None:
    source_with_annotated_function_body_constant = (
        "def example_function() -> None:\n"
        "    MAXIMUM_RETRIES: int = 3\n"
        "    return None\n"
    )
    flagged_names = _advisory_stderr(source_with_annotated_function_body_constant, capsys)
    assert "MAXIMUM_RETRIES" in flagged_names, (
        f"Annotated function-body UPPER_SNAKE constant (PEP 526) must surface as advisory, "
        f"got: {flagged_names!r}"
    )


def test_advisory_should_flag_outer_constants_after_nested_def(capsys: pytest.CaptureFixture[str]) -> None:
    source_with_nested_def = (
        "def outer():\n"
        "    OUTER_CONST = 1\n"
        "    def inner():\n"
        "        INNER_CONST = 2\n"
        "    ANOTHER_OUTER = 3\n"
    )
    flagged_names = _advisory_stderr(source_with_nested_def, capsys)
    assert "OUTER_CONST" in flagged_names, (
        "OUTER_CONST before nested def must be flagged"
    )
    assert "INNER_CONST" in flagged_names, (
        "INNER_CONST inside nested def must be flagged"
    )
    assert "ANOTHER_OUTER" in flagged_names, (
        "ANOTHER_OUTER after nested def must be flagged — this is the regression case"
    )


def test_scan_function_body_constants_skips_docstring_contrast_line() -> None:
    source = (
        "def demo(label):\n"
        '    """Flag a boolean assignment whose target and callee clash.\n'
        "\n"
        "    ::\n"
        "\n"
        "        FLAG: ready = make_stale(...)\n"
        '    """\n'
        "    return label\n"
    )
    advisory_issues = code_rules_enforcer._scan_function_body_constants(source)
    assert advisory_issues == [], (
        f"Expected no function-local constant issue on an illustrative row, got: {advisory_issues}"
    )


def test_scan_function_body_constants_still_flags_real_function_body_constant() -> None:
    source = (
        "def demo(label):\n"
        '    """Flag a boolean assignment whose target and callee clash.\n'
        "\n"
        "        FLAG: ready = make_stale(...)\n"
        '    """\n'
        "    SOME_CONST = 3\n"
        "    return SOME_CONST\n"
    )
    advisory_issues = code_rules_enforcer._scan_function_body_constants(source)
    assert any("SOME_CONST" in issue for issue in advisory_issues), (
        f"Expected the real function-body constant SOME_CONST to stay flagged, got: {advisory_issues}"
    )


def test_text_list_and_pattern_constants_may_stay_in_their_module() -> None:
    source = (
        "PAGE_TITLE = 'Weekly plan'\n"
        "ALL_SUFFIXES: tuple[str, ...] = ('.png', '.jpg')\n"
        "NAME_PATTERN = re.compile(r'\\d+')\n"
    )
    assert code_rules_enforcer.check_constants_outside_config(
        source, CONSTANTS_OUTSIDE_CONFIG_PRODUCTION_FILE_PATH
    ) == []


@pytest.mark.parametrize(
    "assigned",
    [
        "0.5",
        "-1",
        "(\n    30\n)",
        "60 * 5",
        "timedelta(minutes=15)",
        "int(os.getenv('MAX_RETRIES', '5'))",
        "(5, 10, 30)",
        "[5, 10, 30]",
        "{'build': 600}",
        "frozenset({8080, 9090})",
        "Decimal('0.99')",
        "[port for port in (8080, 9090)]",
        "[port for _, port in (('http', 8080), ('https', 8443))]",
    ],
)
def test_a_constant_built_from_numbers_belongs_in_config(assigned: str) -> None:
    issues = code_rules_enforcer.check_constants_outside_config(
        f"TUNED_VALUE = {assigned}\n", CONSTANTS_OUTSIDE_CONFIG_PRODUCTION_FILE_PATH
    )
    assert issues == ["Line 1: Constant TUNED_VALUE - move to config/"]


@pytest.mark.parametrize("assigned", [
        "True",
        "None",
        "Path(__file__).parents[2]",
        "{'a': 'b'}",
        "'=' * 40",
        "'a/b'.rsplit('/', maxsplit=1)[0]",
        "', '.join(['?'] * 5)",
        "tuple(name for name in ('ab', 'c') if len(name) > 1)",
        "re.compile(r'abc', 0)",
        "'{}'.format(12)",
    ])
def test_a_constant_with_no_tuned_number_may_stay(assigned: str) -> None:
    assert code_rules_enforcer.check_constants_outside_config(
        f"FIXED_VALUE = {assigned}\n", CONSTANTS_OUTSIDE_CONFIG_PRODUCTION_FILE_PATH
    ) == []


def test_check_constants_outside_config_flags_annotated_assignment() -> None:
    source = "POLL_SECONDS: float = 0.5\n"
    issues = code_rules_enforcer.check_constants_outside_config(
        source, CONSTANTS_OUTSIDE_CONFIG_PRODUCTION_FILE_PATH
    )
    assert any("POLL_SECONDS" in each_issue for each_issue in issues), (
        f"Expected annotated UPPER_SNAKE assignment flagged, got: {issues}"
    )


def test_check_constants_outside_config_reports_more_than_three_constants() -> None:
    source = (
        "ALPHA_VALUE = 1\n"
        "BETA_VALUE = 2\n"
        "GAMMA_VALUE = 3\n"
        "DELTA_VALUE = 4\n"
        "EPSILON_VALUE = 5\n"
        "\n"
        "def consumer() -> int:\n"
        "    return ALPHA_VALUE + BETA_VALUE\n"
    )
    issues = code_rules_enforcer.check_constants_outside_config(
        source, CONSTANTS_OUTSIDE_CONFIG_PRODUCTION_FILE_PATH
    )
    expected_constant_count = 5
    assert len(issues) == expected_constant_count, (
        f"Expected all {expected_constant_count} constants reported, got {len(issues)}: {issues}"
    )


