"""Drive the runner's integrity rules: turn-cap stops, drift, preflight, provenance and trial order."""

from __future__ import annotations

import json
import logging
import os
import platform
import random
import re
import shutil
import sys
from pathlib import Path

import pytest

import run_trials
from run_trials import dry_run_arm, run_arm
from token_table_support.aggregate import build_rows
from token_table_support.records import load_records, load_trials, require_records_tree
from trial_support import platform_seam
from trial_support.config.constants import EVAL_ROOT
from trial_support import trial as trial_module
from trial_support.definitions import load_arms, select_arm
from trial_support.provenance import broker_digest, grader_digest, grader_source_paths, runner_digest
from trial_support.tests.scripted_streams import (
    BASELINE_MODEL,
    SIDECHAIN_MODEL,
    ScriptedLauncher,
    account_digest_of,
    agreeing_stream,
    answer_grader,
    billed_usage,
    build_eval_root,
    stream_text,
    terminal_event,
    two_request_events,
)
from trial_support.treatments import arm_digest

SEED = 7
PROVENANCE_PATH = "run_logs/claude-code/baseline.jsonl"
ALL_PROVENANCE_KEYS = {
    "task_id",
    "trial_id",
    "started_utc",
    "wall_seconds",
    "terminal_subtype",
    "num_turns",
    "request_count",
    "first_request_context_length",
    "claude_version",
    "platform_system",
    "platform_release",
    "python_version",
    "order_seed",
    "account_digest",
    "arm_digest",
    "grader_digest",
    "runner_digest",
    "broker_digest",
}


def _run(root: Path, launcher: object, trial_count: int = 1, grader=answer_grader, is_direct: bool = False) -> int:
    run_directory = root.parent / f"{root.name}-run"
    run_directory.mkdir(exist_ok=True)
    return run_arm(
        eval_root=root,
        arm_name="baseline",
        trial_count=trial_count,
        task_id=None,
        is_direct=is_direct,
        launcher_factory=lambda is_direct: launcher,
        grader=grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=SEED,
        lock_directory=root.parent,
    )


def _trial_entries(root: Path) -> list[dict[str, object]]:
    log_path = root.parent / f"{root.name}-run" / "run-log.jsonl"
    all_entries = [json.loads(each_line) for each_line in log_path.read_text().splitlines()]
    return [each_entry for each_entry in all_entries if each_entry["kind"] == "trial"]


def _rows(root: Path) -> list[dict[str, object]]:
    return [json.loads(each_line) for each_line in (root / "trials.jsonl").read_text().splitlines()]


def _refusing_grader(*all_arguments: object) -> str:
    raise AssertionError("a turn-cap stop is not graded")


def _max_turns_stream(model_usage: dict[str, dict[str, int]] | None = None) -> str:
    all_events = two_request_events()
    return stream_text([*all_events, terminal_event(model_usage or billed_usage(all_events), "", "error_max_turns")])


@pytest.fixture
def eval_root(tmp_path: Path) -> Path:
    root = tmp_path / "eval"
    root.mkdir()
    return build_eval_root(root)


def test_turn_cap_stop_commits_a_fail_regardless_of_exit_code_and_is_error(eval_root: Path) -> None:
    assert _run(eval_root, ScriptedLauncher([_max_turns_stream()], exit_code=1), grader=_refusing_grader) == 0
    (row,) = _rows(eval_root)
    assert row["outcome"] == "fail" and row["output_tokens_final"] is True
    assert _trial_entries(eval_root)[0]["terminal_subtype"] == "error_max_turns"


def test_turn_cap_stop_with_input_mismatch_is_discarded(eval_root: Path, caplog: pytest.LogCaptureFixture) -> None:
    model_usage = billed_usage(two_request_events())
    model_usage[BASELINE_MODEL]["inputTokens"] += 1
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert _run(eval_root, ScriptedLauncher([_max_turns_stream(model_usage)], exit_code=1)) == 1
    assert _rows(eval_root) == []
    assert "missing task-1 t1: nonzero-exit" in caplog.text and "input-mismatch" in caplog.text


def test_unknown_terminal_subtype_is_discarded_even_after_exit_zero(eval_root: Path) -> None:
    all_events = two_request_events()
    scripted_stream = stream_text([*all_events, terminal_event(billed_usage(all_events), "", "error_during_execution")])
    assert _run(eval_root, ScriptedLauncher([scripted_stream])) == 1
    assert _rows(eval_root) == [] and _trial_entries(eval_root)[0]["failure"] == "unscorable-terminal-subtype"


def test_workspace_copy_that_differs_from_the_fixture_hash_is_refused(eval_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    original_copy = trial_module.copy_fixture

    def drifting_copy(fixture_directory: Path) -> Path:
        workspace = original_copy(fixture_directory)
        (workspace / "pkg" / "retry.py").write_text("BUDGET = 6\n")
        return workspace

    monkeypatch.setattr(trial_module, "copy_fixture", drifting_copy)
    launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
    assert _run(eval_root, launcher) == 1
    assert launcher.all_requests == [] and _trial_entries(eval_root)[0]["failure"] == "fixture-drift"


def test_fixture_change_during_a_trial_refuses_it_before_grading(eval_root: Path) -> None:
    def change_fixture(workspace: Path) -> None:
        (eval_root / "fixture" / "pkg" / "retry.py").write_text("BUDGET = 6\n")

    launcher = ScriptedLauncher([agreeing_stream(two_request_events())], workspace_edit=change_fixture)
    assert _run(eval_root, launcher, grader=_refusing_grader) == 1
    assert _rows(eval_root) == [] and _trial_entries(eval_root)[0]["failure"] == "fixture-drift"


@pytest.mark.parametrize("damage", ["no trailing newline", "crlf", "not json", "blank line", "bad schema"])
def test_malformed_manifest_refuses_the_run_and_the_dry_run(eval_root: Path, damage: str) -> None:
    assert _run(eval_root, ScriptedLauncher([agreeing_stream(two_request_events())])) == 0
    manifest_path = eval_root / "trials.jsonl"
    manifest_text = manifest_path.read_text()
    damaged_text = {
        "no trailing newline": manifest_text.rstrip("\n"),
        "crlf": manifest_text.replace("\n", "\r\n"),
        "not json": manifest_text + "not json\n",
        "blank line": manifest_text + "\n",
        "bad schema": manifest_text.replace('"outcome": "pass"', '"outcome": "maybe"'),
    }[damage]
    manifest_path.write_bytes(damaged_text.encode())
    launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
    assert _run(eval_root, launcher, trial_count=2) == 2
    assert launcher.all_requests == []
    assert dry_run_arm(eval_root, "baseline", 2, None, False, lambda: "/opt/bin/claude", SEED) == 2


def test_held_arm_lock_refuses_the_run(eval_root: Path) -> None:
    lock_path = eval_root.parent / "token-reduction-claude-code-baseline.lock"
    descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT)
    try:
        assert platform_seam.try_lock_exclusive(descriptor)
        launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
        assert _run(eval_root, launcher) == 2
        assert launcher.all_requests == []
        platform_seam.unlock(descriptor)
        assert _run(eval_root, launcher) == 0
    finally:
        os.close(descriptor)


def test_committed_trial_appends_one_sanitized_provenance_line(eval_root: Path) -> None:
    account_name = "someone@example.test"
    launcher = ScriptedLauncher([agreeing_stream(two_request_events())], broker_account=account_name)
    assert _run(eval_root, launcher) == 0
    provenance_text = (eval_root / PROVENANCE_PATH).read_text()
    (line,) = [json.loads(each_line) for each_line in provenance_text.splitlines()]
    assert set(line) == ALL_PROVENANCE_KEYS
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", line["started_utc"])
    assert (line["task_id"], line["trial_id"], line["wall_seconds"]) == ("task-1", "t1", 1.5)
    assert (line["terminal_subtype"], line["num_turns"], line["request_count"]) == ("success", 3, 2)
    assert line["first_request_context_length"] == 103 and line["order_seed"] == SEED
    assert line["claude_version"] == "2.5.0 (Claude Code)" and line["python_version"] == platform.python_version()
    assert (line["platform_system"], line["platform_release"]) == (platform.system(), platform.release())
    assert line["account_digest"] == account_digest_of(account_name)
    assert line["arm_digest"] == arm_digest(select_arm(load_arms(eval_root / "arms.json"), "baseline"))
    assert line["broker_digest"] == broker_digest()
    assert line["grader_digest"] == grader_digest()
    assert line["runner_digest"] == runner_digest()
    assert account_name not in provenance_text and str(eval_root.parent) not in provenance_text
    all_trials = load_trials(eval_root)
    require_records_tree(eval_root, all_trials)
    assert build_rows(eval_root, all_trials)


def test_direct_run_records_the_direct_account_digest_and_failures_add_no_line(eval_root: Path) -> None:
    assert _run(eval_root, ScriptedLauncher(["not json\n"]), is_direct=True) == 1
    assert not (eval_root / PROVENANCE_PATH).exists()
    assert _run(eval_root, ScriptedLauncher([agreeing_stream(two_request_events())]), is_direct=True) == 0
    assert json.loads((eval_root / PROVENANCE_PATH).read_text())["account_digest"] == "direct"


def test_trials_run_trial_major_with_a_seeded_task_order(tmp_path: Path) -> None:
    root = build_eval_root(tmp_path, task_count=4)
    assert _run(root, ScriptedLauncher([agreeing_stream(two_request_events())]), trial_count=2) == 0
    all_expected: list[tuple[str, str]] = []
    for each_number in (1, 2):
        all_task_ids = [f"task-{each}" for each in range(1, 5)]
        random.Random(SEED + each_number).shuffle(all_task_ids)
        all_expected.extend((each_task_id, f"t{each_number}") for each_task_id in all_task_ids)
    assert [(each["task_id"], each["trial_id"]) for each in _trial_entries(root)] == all_expected
    run_entry = json.loads((tmp_path.parent / f"{tmp_path.name}-run" / "run-log.jsonl").read_text().splitlines()[0])
    assert run_entry["order_seed"] == SEED


def test_grader_gets_the_pristine_fixture_and_changes_outside_production_are_logged(eval_root: Path) -> None:
    all_calls: list[tuple[object, ...]] = []

    def recording_grader(*all_arguments: object) -> str:
        all_calls.append(all_arguments[3:])
        return "pass"

    def edit_workspace(workspace: Path) -> None:
        (workspace / "notes.txt").write_text("scratch")
        (workspace / "pkg" / "retry.py").write_text("BUDGET = 5\nFIXED = 1\n")

    launcher = ScriptedLauncher([agreeing_stream(two_request_events())], workspace_edit=edit_workspace)
    assert _run(eval_root, launcher, grader=recording_grader) == 0
    assert all_calls == [(eval_root / "fixture", ("pkg",))]
    assert _trial_entries(eval_root)[0]["changed_outside_production"] == ["notes.txt"]


def test_model_billed_without_requests_is_written_as_an_aggregate_record(eval_root: Path) -> None:
    all_events = two_request_events()
    model_usage = billed_usage(all_events)
    model_usage[SIDECHAIN_MODEL] = {"inputTokens": 400, "cacheCreationInputTokens": 0, "cacheReadInputTokens": 0, "outputTokens": 9}
    assert _run(eval_root, ScriptedLauncher([stream_text([*all_events, terminal_event(model_usage)])])) == 0
    all_records = load_records(eval_root, load_trials(eval_root)[0])
    assert [each.message_id for each in all_records] == ["msg_a", "msg_b", f"modelusage.{SIDECHAIN_MODEL}"]
    assert _trial_entries(eval_root)[0]["modelusage_records"] == {SIDECHAIN_MODEL: model_usage[SIDECHAIN_MODEL]}


def test_dry_run_arm_prints_the_seed_and_the_trial_major_order(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    root = build_eval_root(tmp_path, task_count=3)
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert dry_run_arm(root, "baseline", 2, None, False, lambda: "/opt/bin/claude", SEED) == 0
    assert f"order seed: {SEED}" in caplog.text
    all_planned = re.findall(r"plan: (task-\d) (t\d) run", caplog.text)
    all_task_ids = ["task-1", "task-2", "task-3"]
    random.Random(SEED + 1).shuffle(all_task_ids)
    assert all_planned[:3] == [(each_task_id, "t1") for each_task_id in all_task_ids]
    assert [each[1] for each in all_planned] == ["t1"] * 3 + ["t2"] * 3


@pytest.mark.parametrize(("all_seed_words", "expected_seed"), [([], 20261205), (["--seed", "11"], 11)])
def test_seed_flag_reaches_the_dry_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], all_seed_words: list[str], expected_seed: int
) -> None:
    monkeypatch.setattr(run_trials, "EVAL_ROOT", build_eval_root(tmp_path))
    monkeypatch.setattr(run_trials, "resolve_claude", lambda: "/opt/bin/claude")
    monkeypatch.setattr(run_trials.summary_logger, "handlers", [])
    monkeypatch.setattr(sys, "argv", ["run_trials.py", "--arm", "baseline", "--trials", "1", "--dry-run", *all_seed_words])
    assert run_trials.main() == 0
    assert f"order seed: {expected_seed}\n" in capsys.readouterr().out


def test_grader_digest_covers_every_eval_root_module_the_grader_imports(tmp_path: Path) -> None:
    all_relative_names = {each_path.relative_to(EVAL_ROOT).as_posix() for each_path in grader_source_paths()}
    assert {"grade.py", "grade_support/oracle.py", "token_table_support/strict_json.py"} <= all_relative_names
    assert "trial_support/platform_seam.py" in all_relative_names
    assert not any("/tests/" in each_name for each_name in all_relative_names)
    code_root = tmp_path / "code"
    code_root.mkdir()
    shutil.copy2(EVAL_ROOT / "grade.py", code_root / "grade.py")
    shutil.copy2(EVAL_ROOT / "tasks.json", code_root / "tasks.json")
    for each_package in ("grade_support", "token_table_support", "trial_support", "fixture"):
        shutil.copytree(EVAL_ROOT / each_package, code_root / each_package, ignore=shutil.ignore_patterns("__pycache__"))
    digest_before = grader_digest(code_root)
    assert digest_before == grader_digest()
    strict_json_path = code_root / "token_table_support" / "strict_json.py"
    strict_json_path.write_bytes(strict_json_path.read_bytes().replace(b"object_pairs_hook=_unique_key_object", b"object_pairs_hook=_unique_key_object, strict=True"))
    assert grader_digest(code_root) != digest_before
