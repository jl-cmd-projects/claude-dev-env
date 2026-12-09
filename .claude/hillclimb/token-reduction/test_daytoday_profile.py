"""Check the claude-daytoday profile: pooled figures, the suite gates, and reading pilot folders and committed records."""

from __future__ import annotations

import json
import shutil
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from daytoday_profile import (
    ProfileExpectation,
    ProfileTrial,
    committed_expectation,
    gate_failures,
    load_committed_trials,
    load_pilot_trials,
    main,
    pilot_expectation,
    profile_lines,
    summarize,
)
from harness_suites.config.constants import EVAL_ROOT

SUITE_TASK_IDS = (
    "fix-adapter-refunds",
    "fix-regional-reports",
    "fix-webhook-v2",
    "sum-adapter-timeouts",
    "find-incident-account",
)
FIVE_TASK_EXPECTATION = ProfileExpectation(
    ("task-a", "task-b", "task-c", "task-d", "task-e"), 5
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
    all_lines = profile_lines(_five_tasks(), None)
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
    assert any(reason in each for each in gate_failures(all_trials, None))
    assert profile_lines(all_trials, None)[-1].startswith("suite profile: FAIL: ")


def should_hold_a_task_at_three_of_five() -> None:
    assert gate_failures(_five_tasks("task-b", 2), None) == []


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


def _eval_root(tmp_path: Path) -> Path:
    suites = tmp_path / "harness_suites"
    suites.mkdir(parents=True)
    for each_name in ("claude_daytoday.json", "claude_daytoday_tasks.json"):
        shutil.copyfile(EVAL_ROOT / "harness_suites" / each_name, suites / each_name)
    return tmp_path


def _write_pilot(pilot: Path, all_entries: list[tuple[str, str, str, str]]) -> None:
    pilot.mkdir(parents=True, exist_ok=True)
    all_lines = [
        {
            "kind": "trial",
            "arm": "baseline-s1",
            "status": each_status,
            "outcome": each_outcome,
            **_usage_line(each_task, each_trial),
        }
        for each_task, each_trial, each_status, each_outcome in all_entries
    ]
    (pilot / "run_log.jsonl").write_text(
        "".join(json.dumps(each) + "\n" for each in all_lines), encoding="utf-8"
    )


def _profile_main(
    pilot: Path, eval_root: Path, capsys: pytest.CaptureFixture[str]
) -> tuple[int, str]:
    exit_code = main(
        ["--pilot-dir", str(pilot), "--eval-root", str(eval_root)], sys.stdout
    )
    return exit_code, capsys.readouterr().out


def should_count_a_trial_that_was_not_written_as_not_passing() -> None:
    all_written = [
        _trial(each_task, f"t{each_number}")
        for each_task in ("task-a", "task-b", "task-c", "task-d", "task-e")
        for each_number in range(1, 6)
    ]
    assert gate_failures(all_written, FIVE_TASK_EXPECTATION) == []
    all_kept = [
        each
        for each in all_written
        if not (each.task_id == "task-b" and each.trial_id != "t1")
        and not (each.task_id == "task-c" and each.trial_id in ("t4", "t5"))
    ]
    assert len(all_kept) == 19
    all_failures = gate_failures(all_kept, FIVE_TASK_EXPECTATION)
    assert "pooled passes 19/25 < 80.0%" in all_failures
    assert "task-b passes 1/5 < 60.0%" in all_failures
    assert not [each for each in all_failures if each.startswith("task-c")]
    assert gate_failures(all_kept, None) == []


def should_fail_the_gates_when_a_task_has_no_written_trial() -> None:
    four_tasks = [each for each in _five_tasks() if each.task_id != "task-e"]
    assert len(four_tasks) == 20
    all_failures = gate_failures(four_tasks, FIVE_TASK_EXPECTATION)
    assert [each for each in all_failures if each.startswith("tasks absent: task-e")]
    assert gate_failures(four_tasks, None) == []
    all_lines = profile_lines(four_tasks, FIVE_TASK_EXPECTATION)
    assert "  task task-e: absent" in all_lines
    assert all_lines[-1].startswith("suite profile: FAIL: ")
    assert "tasks absent: task-e" in all_lines[-1]


def should_print_the_same_lines_for_a_complete_run_with_an_expectation() -> None:
    all_trials = _five_tasks()
    assert profile_lines(all_trials, FIVE_TASK_EXPECTATION) == profile_lines(
        all_trials, None
    )
    assert profile_lines(all_trials, FIVE_TASK_EXPECTATION)[-1] == "suite profile: PASS"


def should_expect_as_many_trials_per_task_as_the_pilot_log_names_trial_ids(
    tmp_path: Path,
) -> None:
    _write_pilot(
        tmp_path,
        [
            ("task-a", "t1", "written", "pass"),
            ("task-a", "t2", "failed", "pass"),
            ("task-b", "t1", "skipped", "pass"),
            ("task-b", "t2", "written", "pass"),
            ("task-b", "t2", "written", "pass"),
        ],
    )
    expectation = pilot_expectation(tmp_path, _eval_root(tmp_path))
    assert expectation == ProfileExpectation(SUITE_TASK_IDS, 2)


def should_fail_a_pilot_folder_that_lacks_a_task_of_the_task_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pilot = tmp_path / "pilot"
    _write_pilot(
        pilot, [(each, "t1", "written", "pass") for each in SUITE_TASK_IDS[:4]]
    )
    exit_code, printed = _profile_main(pilot, _eval_root(tmp_path), capsys)
    assert exit_code == 1
    assert "  task find-incident-account: absent" in printed
    assert "tasks absent: find-incident-account" in printed


def should_pass_a_pilot_folder_that_holds_every_task(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pilot = tmp_path / "pilot"
    _write_pilot(pilot, [(each, "t1", "written", "pass") for each in SUITE_TASK_IDS])
    exit_code, printed = _profile_main(pilot, _eval_root(tmp_path), capsys)
    assert exit_code == 0
    assert "absent" not in printed
    assert printed.rstrip().endswith("suite profile: PASS")


def should_count_a_failed_pilot_trial_against_its_task(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pilot = tmp_path / "pilot"
    all_entries = [
        (each_task, each_trial, "written", "pass")
        for each_task in SUITE_TASK_IDS
        for each_trial in ("t1", "t2")
    ]
    all_entries[1] = (SUITE_TASK_IDS[0], "t2", "failed", "pass")
    _write_pilot(pilot, all_entries)
    exit_code, printed = _profile_main(pilot, _eval_root(tmp_path), capsys)
    assert exit_code == 1
    assert "fix-adapter-refunds passes 1/2 < 60.0%" in printed


def should_refuse_a_profile_whose_task_file_cannot_be_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pilot = tmp_path / "pilot"
    _write_pilot(pilot, [(each, "t1", "written", "pass") for each in SUITE_TASK_IDS])
    exit_code, printed = _profile_main(pilot, tmp_path / "no-eval-root", capsys)
    assert exit_code == 2
    assert printed.startswith("refused: the task file: ")


def _write_committed(
    eval_root: Path, trials_per_task: int, all_task_ids: tuple[str, ...]
) -> None:
    all_rows = []
    all_log_lines = []
    for each_task in all_task_ids:
        for each_number in range(1, trials_per_task + 1):
            all_rows.append(
                {
                    "harness": "claude-daytoday",
                    "arm": "baseline-s1",
                    "task_id": each_task,
                    "trial_id": f"t{each_number}",
                    "outcome": "pass",
                }
            )
            all_log_lines.append(_usage_line(each_task, f"t{each_number}"))
    (eval_root / "trials.jsonl").write_text(
        "".join(json.dumps(each) + "\n" for each in all_rows), encoding="utf-8"
    )
    log_path = eval_root / "run_logs" / "claude-daytoday" / "baseline-s1.jsonl"
    log_path.parent.mkdir(parents=True)
    log_path.write_text(
        "".join(json.dumps(each) + "\n" for each in all_log_lines), encoding="utf-8"
    )


def should_expect_the_suite_trial_count_of_each_task_in_the_committed_records(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    eval_root = _eval_root(tmp_path)
    _write_committed(eval_root, 3, SUITE_TASK_IDS)
    exit_code = main(["--records", "--eval-root", str(eval_root)], sys.stdout)
    printed = capsys.readouterr().out
    assert exit_code == 1
    assert "pooled passes 15/25 < 80.0%" in printed
    assert "fix-webhook-v2 passes 3/5 < 60.0%" not in printed


def should_read_the_owed_tasks_and_trial_count_from_the_suite_and_task_files(
    tmp_path: Path,
) -> None:
    eval_root = _eval_root(tmp_path)
    assert committed_expectation(eval_root, []) == ProfileExpectation(SUITE_TASK_IDS, 5)
    assert committed_expectation(
        eval_root, [_trial("task-a", "t1")]
    ) == ProfileExpectation(SUITE_TASK_IDS, 5)


def should_pass_the_committed_records_that_hold_every_owed_trial(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    eval_root = _eval_root(tmp_path)
    _write_committed(eval_root, 5, SUITE_TASK_IDS)
    exit_code = main(["--records", "--eval-root", str(eval_root)], sys.stdout)
    assert exit_code == 0
    assert capsys.readouterr().out.rstrip().endswith("suite profile: PASS")


def should_fail_committed_records_that_lack_a_task(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    eval_root = _eval_root(tmp_path)
    _write_committed(eval_root, 5, SUITE_TASK_IDS[:4])
    exit_code = main(["--records", "--eval-root", str(eval_root)], sys.stdout)
    printed = capsys.readouterr().out
    assert exit_code == 1
    assert "tasks absent: find-incident-account" in printed


def should_join_committed_rows_with_their_run_log_lines(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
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
    assert (
        main(["--records", "--eval-root", str(_eval_root(tmp_path))], sys.stdout) == 1
    )
    assert "tasks absent: " in capsys.readouterr().out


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
