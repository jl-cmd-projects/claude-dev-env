"""Drive the runner's commit safety: builder round trip, orphan records removal and the broker account rule."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from run_trials import run_arm
from token_table_support.aggregate import build_rows
from token_table_support.records import load_trials
from trial_support.tests.scripted_streams import (
    BASELINE_MODEL,
    SIDECHAIN_MODEL,
    ScriptedLauncher,
    agreeing_stream,
    answer_grader,
    assistant_event,
    billed_usage,
    build_eval_root,
    stream_text,
    terminal_event,
    two_request_events,
)

ORPHAN_PATH = "usage_records/claude-code/baseline/task-1/t2.jsonl"
OTHER_ARM_ORPHAN_PATH = "usage_records/claude-code/other-arm/task-1/t1.jsonl"


def _run(root: Path, launcher: ScriptedLauncher, trial_count: int = 1, is_direct: bool = False) -> int:
    run_directory = root.parent / f"{root.name}-run"
    run_directory.mkdir(exist_ok=True)
    return run_arm(
        eval_root=root,
        arm_name="baseline",
        trial_count=trial_count,
        task_id=None,
        is_direct=is_direct,
        launcher_factory=lambda is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=7,
        lock_directory=run_directory,
    )


def _trial_entries(root: Path) -> list[dict[str, object]]:
    log_path = root.parent / f"{root.name}-run" / "run-log.jsonl"
    all_entries = [json.loads(each_line) for each_line in log_path.read_text().splitlines()]
    return [each_entry for each_entry in all_entries if each_entry["kind"] == "trial"]


def _assert_nothing_committed(root: Path) -> None:
    assert (root / "trials.jsonl").read_text() == ""
    assert not (root / "usage_records").exists() or not any((root / "usage_records").rglob("*.jsonl"))
    assert not (root / "run_logs").exists()


@pytest.fixture
def eval_root(tmp_path: Path) -> Path:
    root = tmp_path / "eval"
    root.mkdir()
    return build_eval_root(root)


@pytest.mark.parametrize(
    ("side_model", "side_input_tokens", "expected_text"),
    [("..", 4, "model must match"), ("claude-side", 10**15 + 1, "input_tokens must be an integer")],
)
def test_billed_model_the_table_builder_refuses_discards_the_trial(
    eval_root: Path, side_model: str, side_input_tokens: int, expected_text: str
) -> None:
    all_events = two_request_events()
    model_usage = billed_usage(all_events)
    model_usage[side_model] = {"inputTokens": side_input_tokens, "cacheCreationInputTokens": 0, "cacheReadInputTokens": 0, "outputTokens": 1}
    assert _run(eval_root, ScriptedLauncher([stream_text([*all_events, terminal_event(model_usage)])])) == 1
    (entry,) = _trial_entries(eval_root)
    assert entry["failure"] == "table-builder-refused" and expected_text in str(entry["detail"])
    _assert_nothing_committed(eval_root)


def test_sidechain_majority_trial_commits_and_builds(eval_root: Path) -> None:
    all_events = [
        assistant_event("msg_main", BASELINE_MODEL, (3, 100, 0, 5)),
        *(assistant_event(f"msg_side_{each}", SIDECHAIN_MODEL, (1, 10, 0, 2), "toolu_1") for each in range(3)),
    ]
    assert _run(eval_root, ScriptedLauncher([agreeing_stream(all_events)])) == 0
    (row,) = build_rows(eval_root, load_trials(eval_root))
    assert row.mean_requests == 4


def test_brokered_trial_whose_report_names_no_account_is_discarded(eval_root: Path) -> None:
    assert _run(eval_root, ScriptedLauncher([agreeing_stream(two_request_events())], broker_account=None)) == 1
    (entry,) = _trial_entries(eval_root)
    assert entry["failure"] == "broker-account-missing"
    _assert_nothing_committed(eval_root)
    assert _run(eval_root, ScriptedLauncher([agreeing_stream(two_request_events())], broker_account=None), is_direct=True) == 0


def test_startup_removes_orphan_records_of_the_arm_being_run(eval_root: Path, caplog: pytest.LogCaptureFixture) -> None:
    assert _run(eval_root, ScriptedLauncher([agreeing_stream(two_request_events())])) == 0
    committed_records = (eval_root / "usage_records/claude-code/baseline/task-1/t1.jsonl").read_bytes()
    for each_path in (ORPHAN_PATH, OTHER_ARM_ORPHAN_PATH):
        (eval_root / each_path).parent.mkdir(parents=True, exist_ok=True)
        (eval_root / each_path).write_bytes(committed_records)
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert _run(eval_root, ScriptedLauncher([]), trial_count=1) == 0
    assert not (eval_root / ORPHAN_PATH).exists()
    assert (eval_root / OTHER_ARM_ORPHAN_PATH).exists()
    assert f"removed orphan records file {ORPHAN_PATH}" in caplog.text
    assert (eval_root / "usage_records/claude-code/baseline/task-1/t1.jsonl").read_bytes() == committed_records
