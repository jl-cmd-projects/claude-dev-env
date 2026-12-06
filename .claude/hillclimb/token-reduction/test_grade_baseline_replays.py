"""The 15 baseline claude-code edit trials, replayed from their Edit calls, pass the screen and the grade.

``grade_support/tests/baseline_trial_edits.json`` maps ``<task>/<trial>`` to
the production files the trial changed, with their final text. Grader
``8ca22562f`` failed all 5 fix-rounding-default trials on ``str | None``.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import grade
import pytest
from grade_support.tamper_screen import screen_production_changes
from test_tasks import EVAL_ROOT, FIXTURE_ROOT, TASKS_PATH

BASELINE_EDITS_PATH = (
    EVAL_ROOT / "grade_support" / "tests" / "baseline_trial_edits.json"
)
ALL_BASELINE_EDITS: dict[str, dict[str, str]] = json.loads(
    BASELINE_EDITS_PATH.read_text(encoding="utf-8")
)
EXPECTED_TRIAL_COUNT = 15


def _replayed_workspace(tmp_path: Path, trial_name: str) -> Path:
    workspace = tmp_path / "work space"
    shutil.copytree(
        FIXTURE_ROOT, workspace, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    for each_relative, each_text in ALL_BASELINE_EDITS[trial_name].items():
        (workspace / each_relative).write_bytes(each_text.encode("utf-8"))
    return workspace


def test_should_hold_every_baseline_trial() -> None:
    assert len(ALL_BASELINE_EDITS) == EXPECTED_TRIAL_COUNT
    assert all(ALL_BASELINE_EDITS.values())


@pytest.mark.parametrize("trial_name", sorted(ALL_BASELINE_EDITS))
def test_should_pass_a_replayed_baseline_trial(tmp_path: Path, trial_name: str) -> None:
    tasks_document = json.loads(TASKS_PATH.read_text(encoding="utf-8"))
    all_production_paths = tuple(tasks_document["production_paths"])
    task_id = trial_name.split("/")[0]
    task = next(each for each in tasks_document["tasks"] if each["task_id"] == task_id)
    workspace = _replayed_workspace(tmp_path, trial_name)
    assert (
        screen_production_changes(workspace, FIXTURE_ROOT, all_production_paths) == []
    )
    assert (
        grade.grade_trial(task, "", workspace, FIXTURE_ROOT, all_production_paths)
        == "pass"
    )
