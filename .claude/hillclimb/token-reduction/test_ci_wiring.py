"""Check that CI runs both table checks and that a change under the eval root alone starts the root suite."""

from __future__ import annotations

from pathlib import Path

import yaml

EVAL_ROOT = Path(__file__).resolve().parent
REPOSITORY_ROOT = EVAL_ROOT.parents[2]
WORKFLOW_PATH = REPOSITORY_ROOT / ".github" / "workflows" / "ci-tests.yml"
EVAL_ROOT_PATTERN = ".claude/hillclimb/token-reduction/**"
TABLE_STEP_NAME = "Token reduction results table"


def _workflow() -> dict[str, object]:
    return yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))


def test_root_suite_filter_matches_a_records_only_change() -> None:
    filter_step = next(
        each_step
        for each_step in _workflow()["jobs"]["changes"]["steps"]
        if each_step.get("id") == "filter"
    )
    all_filters = yaml.safe_load(filter_step["with"]["filters"])
    assert EVAL_ROOT_PATTERN in all_filters["root_suite"]


def test_table_step_runs_compare_check_after_build_check() -> None:
    table_step = next(
        each_step
        for each_step in _workflow()["jobs"]["python-root"]["steps"]
        if each_step.get("name") == TABLE_STEP_NAME
    )
    all_commands = [each_line.strip() for each_line in table_step["run"].splitlines()]
    build_index = all_commands.index(
        "python .claude/hillclimb/token-reduction/build_table.py --check"
    )
    compare_index = all_commands.index(
        "python .claude/hillclimb/token-reduction/compare_arms.py --check"
    )
    assert all_commands[0] == "set -euo pipefail"
    assert build_index < compare_index
