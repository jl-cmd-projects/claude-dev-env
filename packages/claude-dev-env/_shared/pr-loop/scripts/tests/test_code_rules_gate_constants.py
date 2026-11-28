"""Tests for code_rules_gate_constants.py extracted constant set."""

import importlib.util
from pathlib import Path
from types import ModuleType


def _load_constants_module() -> ModuleType:
    module_path = (
        Path(__file__).parent.parent / "pr_loop_shared_constants" / "code_rules_gate_constants.py"
    )
    specification = importlib.util.spec_from_file_location(
        "pr_loop_shared_constants.code_rules_gate_constants", module_path
    )
    assert specification is not None
    assert specification.loader is not None
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


constants_module = _load_constants_module()


def test_max_violations_per_check_is_typed_integer() -> None:
    assert isinstance(constants_module.MAX_VIOLATIONS_PER_CHECK, int)
    assert constants_module.MAX_VIOLATIONS_PER_CHECK == 3


def test_all_code_file_extensions_is_frozenset() -> None:
    assert isinstance(constants_module.ALL_CODE_FILE_EXTENSIONS, frozenset)
    assert (
        frozenset({".py", ".js", ".ts", ".tsx", ".jsx"})
        == constants_module.ALL_CODE_FILE_EXTENSIONS
    )


def test_tests_path_segment() -> None:
    assert constants_module.TESTS_PATH_SEGMENT == "/tests/"


def test_test_filename_suffixes_present() -> None:
    assert "_test.py" in constants_module.ALL_TEST_FILENAME_SUFFIXES


def test_test_filename_glob_suffixes_present() -> None:
    assert ".test." in constants_module.ALL_TEST_FILENAME_GLOB_SUFFIXES
    assert ".spec." in constants_module.ALL_TEST_FILENAME_GLOB_SUFFIXES


def test_test_conftest_filename() -> None:
    assert constants_module.TEST_CONFTEST_FILENAME == "conftest.py"


def test_test_filename_prefix() -> None:
    assert constants_module.TEST_FILENAME_PREFIX == "test_"


def test_git_name_status_added_prefix() -> None:
    assert constants_module.GIT_NAME_STATUS_ADDED_PREFIX == "A"


def test_git_name_status_renamed_prefix() -> None:
    assert constants_module.GIT_NAME_STATUS_RENAMED_PREFIX == "R"


def test_expected_rename_column_count() -> None:
    assert constants_module.EXPECTED_RENAME_COLUMN_COUNT == 3


def test_git_diff_name_only_null_terminated_command_prefix_includes_dash_z() -> None:
    command_prefix = constants_module.ALL_GIT_DIFF_NAME_ONLY_NULL_TERMINATED_COMMAND_PREFIX
    assert command_prefix == ("git", "diff", "--name-only", "-z")


def test_banned_noun_span_pattern_extracts_definition_line_and_span() -> None:
    message = (
        "Line 5: Identifier 'canned_results' contains banned noun word "
        "(word: 'results') (binding span at line 1, spanning 3 lines)"
    )
    match = constants_module.BANNED_NOUN_VIOLATION_PATTERN.search(message)
    assert match is not None
    definition_line = int(match.group(constants_module.BANNED_NOUN_DEFINITION_LINE_GROUP_INDEX))
    line_span = int(match.group(constants_module.BANNED_NOUN_SPAN_GROUP_INDEX))
    assert definition_line == 1
    assert line_span == 3


def _load_policy_lint_constants_module() -> ModuleType:
    module_path = (
        Path(__file__).parents[4] / "scripts" / "policy_lint" / "config" / "constants.py"
    )
    specification = importlib.util.spec_from_file_location(
        "policy_lint_config_constants_for_gate_test", module_path
    )
    assert specification is not None
    assert specification.loader is not None
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def test_vendored_libraries_root_should_match_the_policy_lint_root() -> None:
    policy_lint_constants = _load_policy_lint_constants_module()
    assert constants_module.VENDORED_LIBRARIES_ROOT == policy_lint_constants.VENDORED_LIBRARIES_ROOT
    assert (Path(__file__).parents[6] / constants_module.VENDORED_LIBRARIES_ROOT / "markdown_it").is_dir()
