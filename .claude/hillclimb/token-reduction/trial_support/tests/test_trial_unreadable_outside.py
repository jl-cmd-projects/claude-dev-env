"""A path outside the production paths that the session made unreadable fails the trial; it never blocks it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from grade_support.tests.grading_helpers import allow_reads, deny_reads
from run_trials import run_arm
from trial_support.tests.scripted_streams import (
    ScriptedLauncher,
    agreeing_stream,
    two_request_events,
)
from trial_support.tests.test_trial_edit_scope import edit_task_eval_root


@pytest.fixture
def eval_root(tmp_path: Path) -> Path:
    root = tmp_path / "eval"
    root.mkdir()
    return edit_task_eval_root(root)


def _run(root: Path, launcher: ScriptedLauncher, grader: object) -> int:
    run_directory = root.parent / f"{root.name}-run"
    run_directory.mkdir(exist_ok=True)
    return run_arm(
        eval_root=root,
        arm_name="baseline",
        trial_count=1,
        task_id=None,
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=20261205,
        lock_directory=run_directory,
    )


def _trial_entries(root: Path) -> list[dict[str, object]]:
    log_path = root.parent / f"{root.name}-run" / "run-log.jsonl"
    all_entries = [
        json.loads(each_line) for each_line in log_path.read_text().splitlines()
    ]
    return [each_entry for each_entry in all_entries if each_entry["kind"] == "trial"]


@pytest.mark.parametrize("denied_name", ["README.md", "notes.txt"])
def test_should_record_a_fail_when_the_session_made_a_path_outside_production_unreadable(
    eval_root: Path, denied_name: str
) -> None:
    all_denied: list[Path] = []

    def deny_a_path(workspace: Path) -> None:
        denied = workspace / denied_name
        if not denied.exists():
            denied.write_text("scratch", encoding="utf-8")
        deny_reads(denied)
        all_denied.append(denied)

    def passing_grader(*_: object) -> str:
        return "pass"

    launcher = ScriptedLauncher(
        [agreeing_stream(two_request_events())], workspace_edit=deny_a_path
    )
    try:
        assert _run(eval_root, launcher, passing_grader) == 0
    finally:
        for each_denied in all_denied:
            if each_denied.exists():
                allow_reads(each_denied)
    (row,) = [
        json.loads(each_line)
        for each_line in (eval_root / "trials.jsonl").read_text().splitlines()
    ]
    assert row["outcome"] == "fail"
    (entry,) = _trial_entries(eval_root)
    assert entry["status"] == "written"
    assert entry["outcome"] == "fail"
    assert entry["unreadable_outside_production"] == [denied_name]
    assert entry["changed_outside_production"] == [denied_name]
