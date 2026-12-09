"""Check the claude-daytoday profile: pooled figures, the suite gates, and reading pilot folders and committed records."""

from __future__ import annotations

import json
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from daytoday_profile import (
    ProfileTrial,
    gate_failures,
    load_committed_trials,
    load_pilot_trials,
    main,
    profile_lines,
    summarize,
)


def _trial(
    task_id: str,
    trial_id: str,
    is_pass: bool = True,
    arm: str = "baseline-s1",
    cumulative_input: int = 600_000,
    subagent_input: int = 300_000,
) -> ProfileTrial:
    return ProfileTrial(
        arm=arm,
        task_id=task_id,
        trial_id=trial_id,
        is_pass=is_pass,
        request_count=3,
        cumulative_input=cumulative_input,
        subagent_input=subagent_input,
        residual_input=6_000,
        cache_write=1_500,
    )


def _five_tasks(
    failing_task: str | None = None, failing_count: int = 0
) -> list[ProfileTrial]:
    all_trials: list[ProfileTrial] = []
    for each_task in ("task-a", "task-b", "task-c", "task-d", "task-e"):
        for each_number in range(1, 6):
            is_failing = each_task == failing_task and each_number <= failing_count
            all_trials.append(_trial(each_task, f"t{each_number}", not is_failing))
    return all_trials


def _usage_line(task_id: str, trial_id: str) -> dict[str, object]:
    return {
        "task_id": task_id,
        "trial_id": trial_id,
        "request_count": 3,
        "cumulative_input_tokens": 600_000,
        "subagent_input_tokens": 300_000,
        "unlogged_input_tokens_by_model": {"claude-sonnet-5-5": 6_000},
        "cache_write_tokens": 1_500,
    }


def should_pool_the_figures_of_a_group() -> None:
    summary = summarize([_trial("task-a", "t1"), _trial("task-a", "t2", False)])
    assert (summary.trial_count, summary.pass_count) == (2, 1)
    assert summary.context_per_request == 200_000
    assert summary.subagent_share == Fraction(1, 2)
    assert summary.requests_per_trial == 3
    assert summary.cache_write_per_trial == 1_500
    assert summary.residual_share == Fraction(1, 100)


def should_pass_every_gate_for_a_profile_that_holds() -> None:
    all_lines = profile_lines(_five_tasks())
    assert all_lines[-1] == "suite profile: PASS"
    assert all_lines[0].startswith(
        "arm baseline-s1: trials 25, passes 25, context/request 200,000"
    )


@pytest.mark.parametrize(
    ("all_trials", "reason"),
    [
        (
            [_trial("task-a", "t1", cumulative_input=420_000, subagent_input=210_000)],
            "context/request 140,000 < 150,000",
        ),
        (
            [_trial("task-a", "t1", subagent_input=200_000)],
            "subagent share 33.3% < 40.0%",
        ),
        (_five_tasks("task-b", 3), "task-b passes 2/5 < 60.0%"),
        (
            _five_tasks("task-b", 2) + [_trial("task-c", "t6", False)] * 5,
            "pooled passes",
        ),
        ([_trial("task-a", "t1", arm="lean-s1")], "no baseline trials"),
    ],
)
def should_name_each_missed_gate(all_trials: list[ProfileTrial], reason: str) -> None:
    assert any(reason in each for each in gate_failures(all_trials))
    assert profile_lines(all_trials)[-1].startswith("suite profile: FAIL: ")


def should_hold_a_task_at_three_of_five() -> None:
    assert gate_failures(_five_tasks("task-b", 2)) == []


def should_read_the_last_written_line_of_each_pilot_trial(tmp_path: Path) -> None:
    all_lines = [
        {
            "kind": "trial",
            "arm": "baseline-s1",
            "status": "failed",
            "failure": "timeout",
            "task_id": "task-a",
            "trial_id": "t1",
        },
        {
            "kind": "trial",
            "arm": "baseline-s1",
            "status": "written",
            "outcome": "fail",
            **_usage_line("task-a", "t1"),
        },
        {
            "kind": "trial",
            "arm": "baseline-s1",
            "status": "written",
            "outcome": "pass",
            **_usage_line("task-a", "t1"),
        },
        {
            "kind": "trial",
            "arm": "baseline-s1",
            "status": "skipped",
            "task_id": "task-a",
            "trial_id": "t2",
        },
    ]
    (tmp_path / "run_log.jsonl").write_text(
        "".join(json.dumps(each) + "\n" for each in all_lines), encoding="utf-8"
    )
    (trial,) = load_pilot_trials(tmp_path)
    assert (
        trial.arm,
        trial.task_id,
        trial.trial_id,
        trial.is_pass,
        trial.residual_input,
    ) == (
        "baseline-s1",
        "task-a",
        "t1",
        True,
        6_000,
    )
    assert main(["--pilot-dir", str(tmp_path)], sys.stdout) == 0


def should_join_committed_rows_with_their_run_log_lines(tmp_path: Path) -> None:
    rows = [
        {
            "harness": "claude-daytoday",
            "arm": "baseline-s1",
            "task_id": "task-a",
            "trial_id": "t1",
            "outcome": "pass",
        },
        {
            "harness": "codex-cli",
            "arm": "baseline-s1",
            "task_id": "task-a",
            "trial_id": "t1",
            "outcome": "fail",
        },
    ]
    (tmp_path / "trials.jsonl").write_text(
        "".join(json.dumps(each) + "\n" for each in rows), encoding="utf-8"
    )
    log_path = tmp_path / "run_logs" / "claude-daytoday" / "baseline-s1.jsonl"
    log_path.parent.mkdir(parents=True)
    log_path.write_text(
        json.dumps(_usage_line("task-a", "t1")) + "\n", encoding="utf-8"
    )
    (trial,) = load_committed_trials(tmp_path)
    assert (trial.arm, trial.is_pass, trial.cumulative_input) == (
        "baseline-s1",
        True,
        600_000,
    )
    assert main(["--records", "--eval-root", str(tmp_path)], sys.stdout) == 0


def should_refuse_a_row_without_a_run_log_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    row = {
        "harness": "claude-daytoday",
        "arm": "baseline-s1",
        "task_id": "task-a",
        "trial_id": "t1",
        "outcome": "pass",
    }
    (tmp_path / "trials.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    log_path = tmp_path / "run_logs" / "claude-daytoday" / "baseline-s1.jsonl"
    log_path.parent.mkdir(parents=True)
    log_path.write_text("", encoding="utf-8")
    assert main(["--records", "--eval-root", str(tmp_path)], sys.stdout) == 2
    assert "has no run log line" in capsys.readouterr().out


def should_refuse_a_missing_pilot_folder(tmp_path: Path) -> None:
    assert main(["--pilot-dir", str(tmp_path / "absent")], sys.stdout) == 2
