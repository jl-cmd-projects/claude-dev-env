"""Pytest testpath checks for committed trees."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

from policy_lint.config import constants as policy_constants

from repository_checks.config import constants as repository_constants
from repository_checks.hook_modules import load_hooks_module
from repository_checks.models import RepositoryFinding


def collect_pytest_testpath_findings(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> list[RepositoryFinding]:
    """Return tracked tests outside explicit package testpaths.

    Args:
        repository_root: Git repository root.
        all_tracked_paths: Repository-relative tracked paths.

    Returns:
        Findings for tests excluded by their package testpaths.
    """
    pytest_module = load_hooks_module(repository_constants.PYTEST_TESTPATHS_MODULE_NAME)
    resolved_root = repository_root.resolve()
    testpaths_by_directory: dict[Path, list[str] | None] = {}
    all_findings: list[RepositoryFinding] = []
    for each_relative_path in all_tracked_paths:
        maybe_finding = _find_testpath_finding(
            resolved_root, each_relative_path, pytest_module, testpaths_by_directory
        )
        if maybe_finding is not None:
            all_findings.append(maybe_finding)
    return all_findings


def _find_testpath_finding(
    repository_root: Path,
    relative_path: str,
    pytest_module: ModuleType,
    testpaths_by_directory: dict[Path, list[str] | None],
) -> RepositoryFinding | None:
    if not pytest_module.is_test_file(relative_path):
        return None
    absolute_path = repository_root / relative_path
    if not absolute_path.is_file():
        return None
    absolute_path.read_bytes()
    _load_ancestor_testpaths(
        absolute_path, repository_root, pytest_module, testpaths_by_directory
    )
    maybe_unregistered = pytest_module.find_unregistered_test_directory(
        str(absolute_path), testpaths_by_directory=testpaths_by_directory
    )
    if maybe_unregistered is None:
        return None
    return RepositoryFinding(
        repository_constants.CHECK_ID_PYTEST_TESTPATHS,
        _to_posix_path(relative_path),
        repository_constants.PYTEST_TESTPATH_MESSAGE_TEMPLATE,
    )


def _to_posix_path(relative_path: str) -> str:
    return relative_path.replace(
        repository_constants.WINDOWS_PATH_SEPARATOR,
        policy_constants.PATH_SEPARATOR,
    )


def _load_ancestor_testpaths(
    test_file: Path,
    resolved_repository_root: Path,
    pytest_module: ModuleType,
    testpaths_by_directory: dict[Path, list[str] | None],
) -> None:
    for each_directory in test_file.parents:
        if each_directory in testpaths_by_directory:
            break
        if not _is_inside_repository(each_directory, resolved_repository_root):
            break
        pyproject_path = each_directory / repository_constants.PYPROJECT_FILENAME
        testpaths_by_directory[each_directory] = (
            pytest_module.read_testpaths(pyproject_path)
            if pyproject_path.is_file()
            else None
        )


def _is_inside_repository(directory: Path, resolved_repository_root: Path) -> bool:
    try:
        directory.resolve().relative_to(resolved_repository_root)
    except ValueError:
        return False
    return True
