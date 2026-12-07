"""Drive interleaved multi-arm runs: ordering, locks, resume, dry run, command line and arm digests."""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import pytest

import run_trials
from run_trials import run_arms
from token_table_support.records import load_trials, require_records_tree
from trial_support.config.constants import EVAL_ROOT
from trial_support.definitions import Task, load_arms, select_arm
from trial_support.dry_run import dry_run_arms
from trial_support.launcher import LaunchOutcome, LaunchRequest
from trial_support.order import interleaved_order, trial_order
from trial_support.preflight import held_run_lock
from trial_support.tests.scripted_streams import (
    ScriptedLauncher,
    agreeing_stream,
    answer_grader,
    build_eval_root,
    copy_arms_outside_the_ladder,
    two_request_events,
)
from trial_support.treatments import arm_digest

SEED = 11
PAIR = ["no-mcp-servers", "baseline"]
TASKS = [Task(f"task-{each}", "answer", "p", {}) for each in range(1, 5)]


def _run(root: Path, launcher: object, all_arm_names: list[str], trial_count: int = 2) -> int:
    run_directory = root.parent / f"{root.name}-run"
    run_directory.mkdir(exist_ok=True)
    return run_arms(
        eval_root=root,
        all_arm_names=all_arm_names,
        trial_count=trial_count,
        task_id=None,
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=SEED,
        lock_directory=run_directory,
    )


def _launched(launcher: ScriptedLauncher) -> list[tuple[str, str]]:
    all_launched = []
    for each in launcher.all_requests:
        arm_name = "no-mcp-servers" if each.mcp_config_path else "baseline"
        stream_stem = each.stream_path.name.split(".")[0]
        assert each.report_path.name.split(".")[0] == stream_stem
        launched_arm, task_id, trial_id = stream_stem.split("+")
        assert launched_arm == arm_name
        all_launched.append((arm_name, f"{task_id}-{trial_id}"))
    return all_launched


@pytest.fixture
def eval_root(tmp_path: Path) -> Path:
    root = tmp_path / "eval"
    root.mkdir()
    build_eval_root(root, task_count=2)
    copy_arms_outside_the_ladder(EVAL_ROOT / "arms.json", root)
    return root


def test_interleaved_order_is_deterministic_and_ignores_command_line_order() -> None:
    first = interleaved_order(TASKS, ["b", "a", "c"], 3, SEED)
    assert first == interleaved_order(TASKS, ["c", "a", "b"], 3, SEED)
    assert first != interleaved_order(TASKS, ["a", "b", "c"], 3, SEED + 1)
    assert sorted((arm, task.task_id, trial) for arm, task, trial in first) == sorted(
        (arm, task.task_id, f"t{number}") for arm in "abc" for task in TASKS for number in range(1, 4)
    )


def test_interleaved_order_keeps_the_single_arm_task_order_and_runs_arms_back_to_back() -> None:
    all_triples = interleaved_order(TASKS, PAIR, 3, SEED)
    single = [(task.task_id, trial) for task, trial in trial_order(TASKS, 3, SEED)]
    assert [(task.task_id, trial) for _, task, trial in all_triples[::2]] == single
    assert [(task.task_id, trial) for _, task, trial in all_triples[1::2]] == single
    all_arm_pairs = [tuple(arm for arm, _, _ in all_triples[each : each + 2]) for each in range(0, len(all_triples), 2)]
    assert {frozenset(each) for each in all_arm_pairs} == {frozenset(PAIR)}
    assert len(set(all_arm_pairs)) == 2


def test_interleaved_run_writes_both_arms_in_the_planned_order_with_arm_digests(eval_root: Path) -> None:
    launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
    assert _run(eval_root, launcher, PAIR) == 0
    all_planned = [(arm, f"{task.task_id}-{trial}") for arm, task, trial in interleaved_order(
        [Task("task-1", "answer", "p", {}), Task("task-2", "answer", "p", {})], PAIR, 2, SEED
    )]
    assert _launched(launcher) == all_planned
    assert len({each.stream_path for each in launcher.all_requests}) == len(all_planned)
    assert len({each.report_path for each in launcher.all_requests}) == len(all_planned)
    all_trials = load_trials(eval_root)
    require_records_tree(eval_root, all_trials)
    assert sorted({each.arm for each in all_trials}) == sorted(PAIR) and len(all_trials) == 8
    for each_name in PAIR:
        expected_digest = arm_digest(select_arm(load_arms(eval_root / "arms.json"), each_name))
        all_lines = (eval_root / "run_logs" / "claude-code" / f"{each_name}.jsonl").read_text().splitlines()
        assert [json.loads(each)["arm_digest"] for each in all_lines] == [expected_digest] * 4
    all_log_entries = [json.loads(each) for each in (eval_root.parent / "eval-run" / "run-log.jsonl").read_text().splitlines()]
    assert [each["arm"] for each in all_log_entries if each["kind"] == "run"] == PAIR
    assert all(each["interleaved_arms"] == sorted(PAIR) for each in all_log_entries if each["kind"] == "run")


def test_interleaved_run_resumes_only_the_missing_trials_of_each_arm(eval_root: Path) -> None:
    good = ScriptedLauncher([agreeing_stream(two_request_events())])

    def fail_one(request: LaunchRequest) -> LaunchOutcome:
        if request.mcp_config_path is not None and request.stream_path.name.startswith("no-mcp-servers+task-2+t2"):
            raise OSError("scripted launch failure")
        return good(request)

    assert _run(eval_root, fail_one, PAIR) == 1
    assert len(load_trials(eval_root)) == 7
    resumed = ScriptedLauncher([agreeing_stream(two_request_events())])
    assert _run(eval_root, resumed, list(reversed(PAIR))) == 0
    assert _launched(resumed) == [("no-mcp-servers", "task-2-t2")]
    assert len(load_trials(eval_root)) == 8


def test_provenance_lines_without_an_arm_digest_stay_readable(eval_root: Path) -> None:
    provenance_path = eval_root / "run_logs" / "claude-code" / "baseline.jsonl"
    provenance_path.parent.mkdir(parents=True)
    provenance_path.write_bytes(b'{"task_id": "task-9", "trial_id": "t1"}\n{"task_id": "task-1", "trial_id": "t1"}\n')
    assert _run(eval_root, ScriptedLauncher([agreeing_stream(two_request_events())]), ["baseline"], trial_count=1) == 0
    all_lines = [json.loads(each) for each in provenance_path.read_text().splitlines()]
    assert all_lines[0] == {"task_id": "task-9", "trial_id": "t1"}
    assert sorted(each["task_id"] for each in all_lines[1:]) == ["task-1", "task-2"]
    assert all("arm_digest" in each for each in all_lines[1:]) and len(all_lines) == 3


def test_a_held_lock_of_any_named_arm_refuses_the_whole_run(eval_root: Path) -> None:
    launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
    run_directory = eval_root.parent / "eval-run"
    run_directory.mkdir()
    with held_run_lock(run_directory, select_arm(load_arms(eval_root / "arms.json"), "no-mcp-servers")):
        assert _run(eval_root, launcher, PAIR) == 2
    assert launcher.all_requests == [] and (eval_root / "trials.jsonl").read_text() == ""


def test_interleaved_dry_run_labels_each_plan_line_and_prints_each_arm_argv(eval_root: Path, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert dry_run_arms(eval_root, PAIR, 1, None, True, lambda: "/opt/bin/claude", SEED) == 0
    all_plan_lines = [each for each in caplog.messages if each.startswith("plan: ")]
    assert sorted(all_plan_lines) == sorted(f"plan: {arm} task-{number} t1 run" for arm in PAIR for number in (1, 2))
    all_argv = [json.loads(each.removeprefix("argv: ")) for each in caplog.messages if each.startswith("argv: ")]
    assert sum("--strict-mcp-config" in each for each in all_argv) == 2 and len(all_argv) == 4
    assert 'interleave: arms ["baseline", "no-mcp-servers"]' in caplog.messages
    assert not (eval_root.parent / "<run-directory>").exists()


@pytest.mark.parametrize(
    "all_words",
    [
        ["--arm", "baseline", "--arm", "no-mcp-servers"],
        ["--arm", "baseline", "--interleave"],
        ["--arm", "baseline", "--arm", "baseline", "--interleave"],
    ],
)
def test_command_line_refuses_inconsistent_arm_lists(monkeypatch: pytest.MonkeyPatch, all_words: list[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["run_trials.py", *all_words, "--trials", "1", "--dry-run"])
    with pytest.raises(SystemExit) as stopped:
        run_trials.main()
    assert stopped.value.code == 2


@pytest.mark.parametrize(
    ("all_arm_names", "all_task_ids"),
    [(["lean", "LEAN"], ["task-a"]), (["lean"], ["task-a", "TASK-A"])],
    ids=["arms-differ-by-case", "tasks-differ-by-case"],
)
def test_ids_that_differ_only_in_letter_case_are_refused_before_any_launch(
    tmp_path: Path, all_arm_names: list[str], all_task_ids: list[str]
) -> None:
    root = tmp_path / "eval"
    root.mkdir()
    build_eval_root(root, task_count=1)
    arms_document = json.loads((root / "arms.json").read_text(encoding="utf-8"))
    arms_document["arms"] = [dict(arms_document["arms"][0], arm=each_name) for each_name in all_arm_names]
    (root / "arms.json").write_bytes(json.dumps(arms_document).encode("utf-8"))
    tasks_document = json.loads((root / "tasks.json").read_text(encoding="utf-8"))
    tasks_document["tasks"] = [dict(tasks_document["tasks"][0], task_id=each_id) for each_id in all_task_ids]
    (root / "tasks.json").write_bytes(json.dumps(tasks_document).encode("utf-8"))
    launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
    run_directory = tmp_path / "run"
    run_directory.mkdir()
    exit_code = run_trials.run_arms(
        root,
        all_arm_names,
        1,
        None,
        False,
        lambda is_direct: launcher,
        answer_grader,
        lambda: "2.5.0",
        run_directory,
        7,
        run_directory,
    )
    assert exit_code == 2
    assert launcher.all_requests == []
    assert (root / "trials.jsonl").read_bytes() == b""
