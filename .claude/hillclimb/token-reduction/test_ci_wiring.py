"""Check the eval root's CI wiring.

The required Root suite job runs the eval suite on parallel workers, then both
table checks. That step runs only when a file the suite reads changes: the eval
root, the account broker's files, or the settings files the tests open.
"""

from __future__ import annotations

import re
import shlex
from itertools import pairwise
from pathlib import Path

import pytest
import yaml

from trial_support.config.broker_source_constants import ALL_BROKER_DIGEST_PATHS

EVAL_ROOT = Path(__file__).resolve().parent
REPOSITORY_ROOT = EVAL_ROOT.parents[2]
WORKFLOW_PATH = REPOSITORY_ROOT / ".github" / "workflows" / "ci-tests.yml"
EVAL_ROOT_PATTERN = ".claude/hillclimb/token-reduction/**"
BROKER_PACKAGE_PREFIX = "packages/claude-dev-env/"
ALL_SETTINGS_FILES_THE_TESTS_OPEN = ("pytest.ini", ".gitignore", ".github/workflows/ci-tests.yml")
TABLE_STEP_NAME = "Token reduction results table"
REQUIRED_JOB_KEY = "python-root"
REQUIRED_JOB_NAME = "Root suite (ubuntu)"
EVAL_SUITE_COMMAND_PREFIX = ["python", "-m", "pytest", ".claude/hillclimb/token-reduction"]
BUILD_CHECK_COMMAND = "python .claude/hillclimb/token-reduction/build_table.py --check"
COMPARE_CHECK_COMMAND = "python .claude/hillclimb/token-reduction/compare_arms.py --check"
ALL_SPLIT_PARALLEL_WORKER_SPELLINGS = (("-n", "auto"), ("--numprocesses", "auto"))
ALL_JOINED_PARALLEL_WORKER_SPELLINGS = ("-nauto", "--numprocesses=auto")
PARALLEL_WORKER_PLUGIN_REQUIREMENT = re.compile(r"pytest-xdist(?:[=<>~!].*)?")
PARALLEL_WORKER_PLUGIN_DISABLE = "no:xdist"
NO_BYTECODE_VARIABLE = "PYTHONDONTWRITEBYTECODE"


def _workflow() -> dict[str, object]:
    return yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))


def _table_step() -> dict[str, str]:
    return next(
        each_step
        for each_step in _workflow()["jobs"][REQUIRED_JOB_KEY]["steps"]
        if each_step.get("name") == TABLE_STEP_NAME
    )


def _table_step_commands() -> list[str]:
    joined_text = _table_step()["run"].replace("\\\n", " ")
    return [" ".join(each_line.split()) for each_line in joined_text.splitlines() if each_line.strip()]


def _eval_suite_index(all_commands: list[str]) -> int:
    return next(
        each_index
        for each_index, each_command in enumerate(all_commands)
        if shlex.split(each_command)[: len(EVAL_SUITE_COMMAND_PREFIX)] == EVAL_SUITE_COMMAND_PREFIX
    )


def _asks_for_parallel_workers(all_words: list[str]) -> bool:
    has_split_spelling = any(
        each_pair in ALL_SPLIT_PARALLEL_WORKER_SPELLINGS for each_pair in pairwise(all_words)
    )
    has_joined_spelling = any(each_word in ALL_JOINED_PARALLEL_WORKER_SPELLINGS for each_word in all_words)
    return has_split_spelling or has_joined_spelling


def _path_filter(filter_name: str) -> list[str]:
    filter_step = next(
        each_step
        for each_step in _workflow()["jobs"]["changes"]["steps"]
        if each_step.get("id") == "filter"
    )
    return yaml.safe_load(filter_step["with"]["filters"])[filter_name]


def _is_matched(changed_path: str, all_patterns: list[str]) -> bool:
    return any(
        changed_path == each_pattern
        or (each_pattern.endswith("/**") and changed_path.startswith(each_pattern.removesuffix("**")))
        for each_pattern in all_patterns
    )


@pytest.mark.parametrize("filter_name", ["root_suite", "token_reduction"])
def test_job_and_step_filters_match_a_records_only_change(filter_name: str) -> None:
    assert EVAL_ROOT_PATTERN in _path_filter(filter_name)


@pytest.mark.parametrize(
    "changed_path",
    [
        *(BROKER_PACKAGE_PREFIX + each_path for each_path in ALL_BROKER_DIGEST_PATHS),
        *ALL_SETTINGS_FILES_THE_TESTS_OPEN,
    ],
)
def test_step_filter_matches_every_outside_file_the_suite_reads(changed_path: str) -> None:
    assert _is_matched(changed_path, _path_filter("token_reduction"))


def test_step_filter_skips_python_the_suite_never_reads() -> None:
    assert not _is_matched(
        BROKER_PACKAGE_PREFIX + "scripts/repository_policy.py", _path_filter("token_reduction")
    )


def test_table_step_skips_only_when_its_own_filter_says_no() -> None:
    all_jobs = _workflow()["jobs"]
    assert all_jobs["changes"]["outputs"]["token_reduction"] == "${{ steps.filter.outputs.token_reduction }}"
    assert _table_step()["if"] == (
        "(github.event_name != 'pull_request' && github.event_name != 'merge_group')"
        " || needs.changes.outputs.token_reduction != 'false'"
    )


def test_table_step_runs_compare_check_after_build_check() -> None:
    all_commands = _table_step_commands()
    build_index = all_commands.index(BUILD_CHECK_COMMAND)
    compare_index = all_commands.index(COMPARE_CHECK_COMMAND)
    assert all_commands[0] == "set -euo pipefail"
    assert build_index < compare_index


def test_table_step_sits_in_the_required_root_suite_job() -> None:
    required_job = _workflow()["jobs"][REQUIRED_JOB_KEY]
    assert required_job["name"] == REQUIRED_JOB_NAME
    assert TABLE_STEP_NAME in [each_step.get("name") for each_step in required_job["steps"]]


def test_table_step_runs_the_eval_suite_on_parallel_workers_before_both_checks() -> None:
    all_commands = _table_step_commands()
    eval_suite_index = _eval_suite_index(all_commands)
    eval_suite_words = shlex.split(all_commands[eval_suite_index])
    assert _asks_for_parallel_workers(eval_suite_words)
    assert PARALLEL_WORKER_PLUGIN_DISABLE not in eval_suite_words
    assert eval_suite_index < all_commands.index(BUILD_CHECK_COMMAND)
    assert eval_suite_index < all_commands.index(COMPARE_CHECK_COMMAND)


def test_table_step_writes_no_bytecode_into_the_tree_the_grader_watches() -> None:
    assert _table_step().get("env", {}).get(NO_BYTECODE_VARIABLE) == "1"


def test_required_job_installs_the_parallel_worker_plugin() -> None:
    install_step = next(
        each_step
        for each_step in _workflow()["jobs"][REQUIRED_JOB_KEY]["steps"]
        if each_step.get("name") == "Install Python test dependencies"
    )
    assert any(
        PARALLEL_WORKER_PLUGIN_REQUIREMENT.fullmatch(each_word)
        for each_word in install_step["run"].split()
    )
