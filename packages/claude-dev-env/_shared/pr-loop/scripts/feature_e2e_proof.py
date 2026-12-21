"""Require a feature pull request to carry a passing user-based end-to-end test.

::

    title "fix: ..."                                       -> pass, nothing to prove
    title "feat: ..." changing only docs or .github        -> pass, nothing to prove
    title "feat: ..." with only a unit test                -> fail
    title "feat: ..." with passing test_feature_e2e.py     -> pass
    title "feat: ..." with passing drawer-e2e.test.mjs     -> pass
    title "feat: ..." with passing e2e/feature.test.mjs    -> pass
    title "feat: ..." with failing e2e test                -> fail
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from code_rules_gate_parts.git_file_sets import paths_from_git_diff
from fix_pr_test_proof import (
    _changed_node_tests,
    _changed_plugin_tests,
    _changed_python_tests,
    _node_tests_pass,
    _plugin_root,
    _plugin_tests_pass,
    is_production_code_path,
)
from pr_loop_shared_constants.feature_e2e_proof_constants import (
    ALL_E2E_MARKERS,
    E2E_STEM_PATTERN,
    FAILED_EXIT_CODE,
    FEAT_TITLE_PATTERN,
    HEAD_FAILURE_MESSAGE,
    NO_E2E_TEST_MESSAGE,
    NO_PRODUCTION_CHANGE_MESSAGE,
    NOT_A_FEATURE_MESSAGE,
    PASSED_EXIT_CODE,
    PROVEN_MESSAGE,
    PYTEST_MODULE_ARGS,
)


def _parse_arguments(all_arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="feature_e2e_proof")
    parser.add_argument("--title", required=True)
    parser.add_argument("--base", dest="base_revision", required=True)
    parser.add_argument("--repository-root", default=".")
    return parser.parse_args(all_arguments)


def is_e2e_test_path(file_path: Path, repository_root: Path) -> bool:
    """Return whether a test path marks a user-based end-to-end test.

    Args:
        file_path: An absolute changed test path.
        repository_root: The repository the path belongs to.

    Returns:
        True when a parent folder or a whole stem token matches an end-to-end marker.
    """
    relative_path = file_path.relative_to(repository_root)
    if any(
        each_part.lower() in ALL_E2E_MARKERS for each_part in relative_path.parts[:-1]
    ):
        return True
    return bool(E2E_STEM_PATTERN.search(file_path.stem.lower()))


def _python_tests_pass(all_relative_tests: list[Path], repository_root: Path) -> bool:
    pytest_run = subprocess.run(
        [
            sys.executable,
            *PYTEST_MODULE_ARGS,
            *(each_path.as_posix() for each_path in all_relative_tests),
        ],
        cwd=repository_root,
        capture_output=True,
        text=True,
        check=False,
    )
    return pytest_run.returncode == 0


def main(all_arguments: list[str]) -> int:
    """Run the feature end-to-end test proof check.

    Args:
        all_arguments: Command arguments naming the title, base, and repository.

    Returns:
        0 when the pull request passes, 1 when a feature lacks a passing end-to-end test.
    """
    parsed_arguments = _parse_arguments(all_arguments)
    if not FEAT_TITLE_PATTERN.match(parsed_arguments.title):
        sys.stdout.write(NOT_A_FEATURE_MESSAGE + "\n")
        return PASSED_EXIT_CODE
    repository_root = Path(parsed_arguments.repository_root).resolve()
    all_changed_paths = paths_from_git_diff(
        repository_root, parsed_arguments.base_revision
    )
    if not any(
        is_production_code_path(each_path, repository_root)
        for each_path in all_changed_paths
    ):
        sys.stdout.write(NO_PRODUCTION_CHANGE_MESSAGE + "\n")
        return PASSED_EXIT_CODE
    all_python_e2e = [
        each_path
        for each_path in _changed_python_tests(all_changed_paths)
        if is_e2e_test_path(each_path, repository_root)
    ]
    all_node_e2e = [
        each_path
        for each_path in _changed_node_tests(all_changed_paths)
        if is_e2e_test_path(each_path, repository_root)
    ]
    all_plugin_e2e = [
        each_path
        for each_path in _changed_plugin_tests(all_changed_paths, repository_root)
        if is_e2e_test_path(each_path, repository_root)
    ]
    total_count = len(all_python_e2e) + len(all_node_e2e) + len(all_plugin_e2e)
    if total_count == 0:
        sys.stderr.write(NO_E2E_TEST_MESSAGE + "\n")
        return FAILED_EXIT_CODE
    if all_python_e2e:
        all_python_rel = [
            each_path.relative_to(repository_root) for each_path in all_python_e2e
        ]
        if not _python_tests_pass(all_python_rel, repository_root):
            sys.stderr.write(
                HEAD_FAILURE_MESSAGE.format(group_root=repository_root) + "\n"
            )
            return FAILED_EXIT_CODE
    if all_node_e2e:
        all_node_rel = [
            each_path.relative_to(repository_root) for each_path in all_node_e2e
        ]
        if not _node_tests_pass(all_node_rel, repository_root):
            sys.stderr.write(
                HEAD_FAILURE_MESSAGE.format(group_root=repository_root) + "\n"
            )
            return FAILED_EXIT_CODE
    if all_plugin_e2e:
        all_plugin_roots = sorted(
            {
                each_root.relative_to(repository_root)
                for each_path in all_plugin_e2e
                if (each_root := _plugin_root(each_path, repository_root)) is not None
            }
        )
        if not _plugin_tests_pass(all_plugin_roots, repository_root):
            sys.stderr.write(
                HEAD_FAILURE_MESSAGE.format(group_root=repository_root) + "\n"
            )
            return FAILED_EXIT_CODE
    sys.stdout.write(PROVEN_MESSAGE.format(count=total_count) + "\n")
    return PASSED_EXIT_CODE


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
