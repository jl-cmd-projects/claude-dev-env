"""Require every feature pull request to carry a passing user-based end-to-end test.

::

    title "fix: ..."                                       -> pass, nothing to prove
    title "feat: ..." changing only docs or .github        -> fail
    title "feat: ..." with only a unit test or conftest.py -> fail
    title "feat: ..." with passing test_feature_e2e.py     -> pass
    title "feat: ..." with passing drawer-e2e.test.mjs     -> pass
    title "feat: ..." with passing e2e/feature.test.mjs    -> pass
    title "feat: ..." with passing end-to-end/a.test.mjs   -> pass
    title "feat: ..." with failing e2e test                -> fail
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from code_rules_gate_parts import staged_test_running
from code_rules_gate_parts.git_file_sets import paths_from_git_diff
from fix_pr_test_proof import (
    _changed_node_tests,
    _changed_plugin_tests,
    _changed_python_tests,
    _plugin_root,
)
from pr_loop_shared_constants.feature_e2e_proof_constants import (
    ALL_E2E_MARKERS,
    ALL_PYTEST_MODULE_ARGS,
    E2E_STEM_PATTERN,
    FAILED_EXIT_CODE,
    FEAT_TITLE_PATTERN,
    HEAD_FAILURE_MESSAGE,
    MAX_FAILURE_OUTPUT_CHARS,
    NO_E2E_TEST_MESSAGE,
    NOT_A_FEATURE_MESSAGE,
    PASSED_EXIT_CODE,
    PROVEN_MESSAGE,
)
from pr_loop_shared_constants.fix_pr_test_proof_constants import (
    ALL_NODE_TEST_COMMAND,
    ALL_PLUGIN_TEST_COMMAND,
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
        Matches when a parent folder or whole stem token is an end-to-end marker.
    """
    relative_path = file_path.relative_to(repository_root)
    if any(part.lower() in ALL_E2E_MARKERS for part in relative_path.parts[:-1]):
        return True
    return bool(E2E_STEM_PATTERN.search(file_path.stem.lower()))


def _run_group(all_command: list[str], group_root: Path) -> bool:
    test_run = subprocess.run(
        all_command, cwd=group_root, capture_output=True, text=True, check=False
    )
    if test_run.returncode == 0:
        return True
    failure_text = f"{test_run.stdout}\n{test_run.stderr}".strip()
    if failure_text:
        sys.stderr.write(failure_text[-MAX_FAILURE_OUTPUT_CHARS:] + "\n")
    sys.stderr.write(HEAD_FAILURE_MESSAGE.format(group_root=group_root) + "\n")
    return False


def _python_group_commands(
    all_python_tests: list[Path], repository_root: Path
) -> list[tuple[list[str], Path]]:
    all_groups = staged_test_running._group_staged_tests_by_root(all_python_tests, repository_root)
    return [
        (
            [
                sys.executable,
                *ALL_PYTEST_MODULE_ARGS,
                *(
                    staged_test_running._relative_pytest_argument(path, group_root)
                    for path in all_group_tests
                ),
            ],
            group_root,
        )
        for group_root, all_group_tests in sorted(all_groups.items())
    ]


def _e2e_paths(all_paths: list[Path], repository_root: Path) -> list[Path]:
    return [path for path in all_paths if is_e2e_test_path(path, repository_root)]


def _collect_commands(
    all_changed_paths: list[Path], repository_root: Path
) -> tuple[int, list[tuple[list[str], Path]]]:
    all_python = staged_test_running._pytest_target_paths(
        _e2e_paths(_changed_python_tests(all_changed_paths), repository_root)
    )
    all_node = _e2e_paths(_changed_node_tests(all_changed_paths), repository_root)
    all_plugin = _e2e_paths(_changed_plugin_tests(all_changed_paths, repository_root), repository_root)
    all_commands = _python_group_commands(all_python, repository_root)
    if all_node:
        node_args = [path.relative_to(repository_root).as_posix() for path in all_node]
        all_commands.append(([*ALL_NODE_TEST_COMMAND, *node_args], repository_root))
    all_plugin_roots = sorted(
        {root for path in all_plugin if (root := _plugin_root(path, repository_root)) is not None}
    )
    all_commands.extend((list(ALL_PLUGIN_TEST_COMMAND), root) for root in all_plugin_roots)
    return len(all_python) + len(all_node) + len(all_plugin), all_commands


def main(all_arguments: list[str]) -> int:
    """Run the feature end-to-end test proof check.

    Args:
        all_arguments: Command arguments naming the title, base, and repository.

    Returns:
        0 when the pull request passes, 1 when a feature lacks a passing end-to-end test.
    """
    parsed = _parse_arguments(all_arguments)
    if not FEAT_TITLE_PATTERN.match(parsed.title):
        sys.stdout.write(NOT_A_FEATURE_MESSAGE + "\n")
        return PASSED_EXIT_CODE
    repository_root = Path(parsed.repository_root).resolve()
    all_changed_paths = paths_from_git_diff(repository_root, parsed.base_revision)
    total_count, all_commands = _collect_commands(all_changed_paths, repository_root)
    if total_count == 0:
        sys.stderr.write(NO_E2E_TEST_MESSAGE + "\n")
        return FAILED_EXIT_CODE
    if not all(_run_group(command, group_root) for command, group_root in all_commands):
        return FAILED_EXIT_CODE
    sys.stdout.write(PROVEN_MESSAGE.format(count=total_count) + "\n")
    return PASSED_EXIT_CODE


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
