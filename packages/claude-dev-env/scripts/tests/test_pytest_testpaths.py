"""Behavior tests for committed pytest testpaths."""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path
from unittest.mock import patch

import pytest

_TESTS_DIRECTORY = Path(__file__).resolve().parent
if str(_TESTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIRECTORY))

from repository_checks.config.constants import (
    CHECK_ID_PYTEST_TESTPATHS,
    FAILED_CHECK_EXIT_CODE,
    FINDINGS_EXIT_CODE,
    SUCCESS_EXIT_CODE,
)
from repository_policy_test_support import (
    commit_tracked_files,
    initialize_repository,
    patch_unreadable_named_file,
    run_policy,
    write_text,
)


def test_should_flag_a_pytest_testpath_discovery_miss(tmp_path: Path) -> None:
    repository_root = tmp_path / "repo"
    initialize_repository(repository_root)
    package_root = repository_root / "shared_utils"
    _write_pytest_configuration(package_root)
    write_text(
        package_root / "theme_assets" / "tests" / "test_palette.py",
        "def test_palette() -> None:\n    assert True\n",
    )
    commit_tracked_files(repository_root)
    exit_code, stdout_text, _stderr_text = run_policy(repository_root)
    assert exit_code == FINDINGS_EXIT_CODE
    assert CHECK_ID_PYTEST_TESTPATHS in stdout_text
    assert "shared_utils/theme_assets/tests/test_palette.py" in stdout_text


def test_should_fail_closed_when_pytest_config_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repository_root = tmp_path / "repo"
    initialize_repository(repository_root)
    _write_pytest_configuration(repository_root / "shared_utils")
    commit_tracked_files(repository_root)
    patch_unreadable_named_file(monkeypatch, "pyproject.toml", "pyproject unreadable")
    exit_code, stdout_text, _stderr_text = run_policy(repository_root)
    assert exit_code == FAILED_CHECK_EXIT_CODE
    assert CHECK_ID_PYTEST_TESTPATHS in stdout_text
    assert "error: rule failed:" in stdout_text


def test_should_read_each_pyproject_once_per_policy_scan_e2e(tmp_path: Path) -> None:
    repository_root = tmp_path / "repo"
    initialize_repository(repository_root)
    all_excluded = [f"tests/test_{i}.py" for i in range(1, 11)] + ["extra/test_last.py"]
    for each_path in ["tests/test_0.py", *all_excluded]:
        write_text(repository_root / each_path, "")
    commit_tracked_files(repository_root)

    pyproject = repository_root / "pyproject.toml"
    configuration = '[tool.pytest.ini_options]\ntestpaths = ["tests/test_0.py"]\n'
    write_text(pyproject, configuration)
    with (
        patch.object(
            Path, "read_text", autospec=True, side_effect=Path.read_text
        ) as reads,
        patch.object(tomllib, "loads", wraps=tomllib.loads) as parses,
    ):
        exit_code, stdout_text, _ = run_policy(repository_root)

    assert exit_code == FINDINGS_EXIT_CODE
    assert stdout_text.splitlines() == [
        f"pytest-testpaths: {each_path}: test file is outside the package testpaths allowlist"
        for each_path in sorted(all_excluded)
    ]
    read_count = sum(each.args[0] == pyproject for each in reads.call_args_list)
    parse_count = sum(each.args[0] == configuration for each in parses.call_args_list)
    assert (read_count, parse_count) == (1, 1)


def test_should_refresh_nested_allowlists_and_validate_parents_e2e(
    tmp_path: Path,
) -> None:
    repository_root = tmp_path / "repo"
    initialize_repository(repository_root)
    parent_config = repository_root / "pyproject.toml"
    write_text(parent_config, '[tool.pytest.ini_options]\ntestpaths = ["other"]\n')
    package_root = repository_root / "package"
    _write_pytest_configuration(package_root)
    commit_tracked_files(repository_root)
    assert run_policy(repository_root) == (SUCCESS_EXIT_CODE, "", "")

    write_text(package_root / "pyproject.toml", "[project]\n")
    exit_code, stdout_text, _ = run_policy(repository_root)
    assert exit_code == FINDINGS_EXIT_CODE
    assert "pytest-testpaths: package/tests/test_root_behavior.py:" in stdout_text

    _write_pytest_configuration(package_root)
    write_text(parent_config, "[broken")
    assert run_policy(repository_root) == (
        FAILED_CHECK_EXIT_CODE,
        "error: rule failed: pytest-testpaths\n",
        "",
    )


def _write_pytest_configuration(package_root: Path) -> None:
    write_text(
        package_root / "pyproject.toml",
        '[tool.pytest.ini_options]\ntestpaths = ["tests"]\n',
    )
    write_text(
        package_root / "tests" / "test_root_behavior.py",
        "def test_ok() -> None:\n    assert True\n",
    )
