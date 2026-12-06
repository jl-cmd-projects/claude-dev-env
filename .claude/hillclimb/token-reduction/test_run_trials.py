"""Drive the trial runner end to end with scripted streams and no network."""

from __future__ import annotations

import hashlib
import json
import logging
import platform
import sys
import types
from pathlib import Path

import pytest

import run_trials
from run_trials import default_grader, dry_run_arm, run_arm
from token_table_support.aggregate import build_rows
from token_table_support.records import load_records, load_trials, require_records_tree
from trial_support.dry_run import model_family
from trial_support.fixture_tree import fixture_hash_path, fixture_tree_hash
from trial_support.launcher import LaunchRequest, launch_argv
from trial_support.tests.scripted_streams import (
    BASELINE_MODEL,
    SIDECHAIN_MODEL,
    ScriptedLauncher,
    agreeing_stream,
    answer_grader,
    assistant_event,
    billed_usage,
    build_eval_root,
    placeholder_event,
    stream_text,
    terminal_event,
    two_request_events,
)
from trial_support.tests.windows_emulation import emulate_crlf_text_writes

RECORDS_PATH = "usage_records/claude-code/baseline/task-1/t1.jsonl"


def _run(root: Path, launcher: ScriptedLauncher, trial_count: int = 1, grader=answer_grader, task_id: str | None = None) -> int:
    run_directory = root.parent / f"{root.name}-run"
    run_directory.mkdir(exist_ok=True)
    return run_arm(
        eval_root=root,
        arm_name="baseline",
        trial_count=trial_count,
        task_id=task_id,
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=20261205,
        lock_directory=run_directory,
    )


def _manifest_rows(root: Path) -> list[dict[str, object]]:
    return [json.loads(each_line) for each_line in (root / "trials.jsonl").read_text().splitlines()]


def _log_entries(root: Path) -> list[dict[str, object]]:
    log_path = root.parent / f"{root.name}-run" / "run-log.jsonl"
    return [json.loads(each_line) for each_line in log_path.read_text().splitlines()]


def _assert_nothing_written(root: Path) -> None:
    assert (root / "trials.jsonl").read_text() == ""
    assert [each for each in root.rglob("*.jsonl") if each.name != "trials.jsonl"] == []


@pytest.fixture
def eval_root(tmp_path: Path) -> Path:
    root = tmp_path / "eval"
    root.mkdir()
    return build_eval_root(root)


def test_success_writes_records_and_row_the_table_builder_accepts(eval_root: Path, caplog: pytest.LogCaptureFixture) -> None:
    launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert _run(eval_root, launcher) == 0
    assert _manifest_rows(eval_root) == [
        {
            "harness": "claude-code",
            "arm": "baseline",
            "task_id": "task-1",
            "trial_id": "t1",
            "model": BASELINE_MODEL,
            "reasoning_effort": "high",
            "outcome": "pass",
            "output_tokens_final": True,
            "usage_records": RECORDS_PATH,
        }
    ]
    all_trials = load_trials(eval_root)
    require_records_tree(eval_root, all_trials)
    all_records = load_records(eval_root, all_trials[0])
    assert [each.generated_tokens for each in all_records] == [40, 25]
    assert build_rows(eval_root, all_trials)
    assert "build_table.py --write" in caplog.text


def test_run_log_keeps_version_hash_stream_path_exit_code_and_outcome_outside_the_root(eval_root: Path) -> None:
    launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
    _run(eval_root, launcher)
    run_entry, trial_entry = _log_entries(eval_root)
    assert run_entry["claude_version"] == "2.5.0 (Claude Code)"
    assert run_entry["platform_system"] == platform.system()
    assert run_entry["platform_release"] == platform.release()
    assert run_entry["python_version"] == sys.version
    assert run_entry["fixture_sha256"] == fixture_tree_hash(eval_root / "fixture")
    assert trial_entry["exit_code"] == 0 and trial_entry["wall_seconds"] == 1.5 and trial_entry["outcome"] == "pass"
    stream_path = Path(trial_entry["stream_path"])
    assert stream_path.is_file() and eval_root not in stream_path.parents
    assert "ANSWER" not in json.dumps(trial_entry)
    assert fixture_hash_path(eval_root, "claude-code").read_text().strip() == run_entry["fixture_sha256"]


def test_session_runs_in_a_fresh_fixture_copy_per_trial(eval_root: Path) -> None:
    def leave_a_file(workspace: Path) -> None:
        (workspace / "left_behind.txt").write_text("from an earlier trial")

    launcher = ScriptedLauncher([agreeing_stream(two_request_events())], workspace_edit=leave_a_file)
    assert _run(eval_root, launcher, trial_count=2) == 0
    first_request, second_request = launcher.all_requests
    assert first_request.workspace != second_request.workspace
    assert launcher.all_workspace_listings == [["README.md", "pkg", "pkg/retry.py"]] * 2
    assert not first_request.workspace.exists() and not second_request.workspace.exists()
    assert first_request.prompt == "Find the retry budget." and first_request.model == BASELINE_MODEL
    assert first_request.reasoning_effort == "high"
    assert first_request.setting_sources is None and first_request.max_turns == 60


def test_sidechain_requests_reconcile_under_their_own_model(eval_root: Path) -> None:
    all_events = [*two_request_events(), assistant_event("msg_side", SIDECHAIN_MODEL, (9, 50, 0, 12), "toolu_1")]
    assert _run(eval_root, ScriptedLauncher([agreeing_stream(all_events)])) == 0
    assert _manifest_rows(eval_root)[0]["output_tokens_final"] is True
    assert sorted(each.model for each in load_records(eval_root, load_trials(eval_root)[0])) == [
        BASELINE_MODEL,
        BASELINE_MODEL,
        SIDECHAIN_MODEL,
    ]


def test_generated_token_disagreement_keeps_the_trial_with_partial_output(eval_root: Path) -> None:
    all_events = two_request_events()
    model_usage = billed_usage(all_events)
    model_usage[BASELINE_MODEL]["outputTokens"] += 300
    assert _run(eval_root, ScriptedLauncher([stream_text([*all_events, terminal_event(model_usage)])])) == 0
    assert _manifest_rows(eval_root)[0]["output_tokens_final"] is False


@pytest.mark.parametrize(
    ("billed_field", "extra_model"),
    [("cacheReadInputTokens", None), ("inputTokens", None), (None, SIDECHAIN_MODEL)],
)
def test_input_side_disagreement_fails_and_reports_both_totals(
    eval_root: Path, caplog: pytest.LogCaptureFixture, billed_field: str | None, extra_model: str | None
) -> None:
    all_events = two_request_events()
    model_usage = billed_usage(all_events)
    if billed_field is not None:
        model_usage[BASELINE_MODEL][billed_field] += 1
    if extra_model is not None:
        all_events.append(assistant_event("msg_side", extra_model, (4, 0, 0, 2), "toolu_1"))
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert _run(eval_root, ScriptedLauncher([stream_text([*all_events, terminal_event(model_usage)])])) == 1
    _assert_nothing_written(eval_root)
    assert "input-mismatch" in caplog.text and "records {" in caplog.text and "versus modelUsage {" in caplog.text


@pytest.mark.parametrize(
    ("scripted_stream", "exit_code", "expected_label"),
    [
        (stream_text([placeholder_event("msg_x"), terminal_event({}, "API Error", "error_during_execution")]), 0, "api-error"),
        (stream_text([placeholder_event("msg_x")]), 0, "api-error"),
        (stream_text([{"type": "system", "subtype": "init"}]), 0, "no-usable-requests"),
        (stream_text(two_request_events()), 0, "no-result-event"),
        ("not json\n", 0, "unusable-stream"),
        (agreeing_stream(two_request_events()), None, "timeout"),
        (agreeing_stream(two_request_events()), 3, "broker-wait"),
        (agreeing_stream(two_request_events()), 1, "nonzero-exit"),
        (agreeing_stream([assistant_event("msg_o", "claude-other-1", (1, 1, 1, 1))]), 0, "served-model-mismatch"),
    ],
)
def test_unusable_sessions_write_nothing_and_exit_nonzero(
    eval_root: Path, caplog: pytest.LogCaptureFixture, scripted_stream: str, exit_code: int | None, expected_label: str
) -> None:
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert _run(eval_root, ScriptedLauncher([scripted_stream], exit_code=exit_code)) == 1
    _assert_nothing_written(eval_root)
    assert f"missing task-1 t1: {expected_label}" in caplog.text
    assert _log_entries(eval_root)[1]["failure"] == expected_label


def test_launch_error_and_grader_errors_write_nothing(eval_root: Path) -> None:
    def refuse_to_start(request: object) -> object:
        raise FileNotFoundError("claude")

    def broken_grader(task: dict[str, object], final_message_text: str, workspace_path: Path, *_: object) -> str:
        raise RuntimeError("grader crashed")

    assert _run(eval_root, refuse_to_start) == 1
    assert _run(eval_root, ScriptedLauncher([agreeing_stream(two_request_events())]), grader=broken_grader) == 1
    assert _run(eval_root, ScriptedLauncher([agreeing_stream(two_request_events())]), grader=lambda *_: "maybe") == 1
    _assert_nothing_written(eval_root)
    assert [each["failure"] for each in _log_entries(eval_root) if each["kind"] == "trial"] == [
        "launch-error",
        "grader-error",
        "grader-error",
    ]


def test_resume_skips_finished_trials_and_runs_missing_ones(eval_root: Path) -> None:
    assert _run(eval_root, ScriptedLauncher([agreeing_stream(two_request_events())])) == 0
    second_launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
    assert _run(eval_root, second_launcher, trial_count=2) == 0
    assert len(second_launcher.all_requests) == 1
    assert [each["trial_id"] for each in _manifest_rows(eval_root)] == ["t1", "t2"]


def test_row_without_records_is_reported_and_not_rerun(eval_root: Path) -> None:
    assert _run(eval_root, ScriptedLauncher([agreeing_stream(two_request_events())])) == 0
    (eval_root / RECORDS_PATH).unlink()
    launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
    assert _run(eval_root, launcher) == 1
    assert launcher.all_requests == []


def test_fixture_change_after_earlier_trials_refuses_the_run(eval_root: Path) -> None:
    assert _run(eval_root, ScriptedLauncher([agreeing_stream(two_request_events())])) == 0
    (eval_root / "fixture" / "pkg" / "retry.py").write_text("BUDGET = 6\n")
    launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
    assert _run(eval_root, launcher, trial_count=2) == 2
    assert launcher.all_requests == [] and len(_manifest_rows(eval_root)) == 1


def test_failed_first_run_stores_no_fixture_hash(eval_root: Path) -> None:
    assert _run(eval_root, ScriptedLauncher(["not json\n"])) == 1
    assert not fixture_hash_path(eval_root, "claude-code").exists()


def test_disagreeing_arms_and_unknown_task_are_refused(eval_root: Path) -> None:
    arms_document = json.loads((eval_root / "arms.json").read_text())
    second_arm = {**arms_document["arms"][0], "arm": "lean", "reasoning_effort": "low"}
    (eval_root / "arms.json").write_text(json.dumps({"arms": [*arms_document["arms"], second_arm]}))
    launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
    assert _run(eval_root, launcher) == 2
    (eval_root / "arms.json").write_text(json.dumps(arms_document))
    assert _run(eval_root, launcher, task_id="no-such-task") == 2
    assert launcher.all_requests == []


def test_default_grader_calls_grade_trial_from_the_grade_module(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    all_calls: list[tuple[object, ...]] = []
    grade_module = types.ModuleType("grade")
    grade_module.grade_trial = lambda *all_arguments: all_calls.append(all_arguments) or "fail"
    monkeypatch.setitem(sys.modules, "grade", grade_module)
    assert default_grader({"task_id": "a"}, "ANSWER: 4", tmp_path, tmp_path / "fixture", ("pkg",)) == "fail"
    assert all_calls == [({"task_id": "a"}, "ANSWER: 4", tmp_path, tmp_path / "fixture", ("pkg",))]


def test_run_log_and_fixture_hash_stay_lf_under_windows_text_writes(eval_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    emulate_crlf_text_writes(monkeypatch)
    assert _run(eval_root, ScriptedLauncher([agreeing_stream(two_request_events())])) == 0
    log_path = eval_root.parent / f"{eval_root.name}-run" / "run-log.jsonl"
    for each_path in (log_path, eval_root / "trials.jsonl", fixture_hash_path(eval_root, "claude-code"), eval_root / RECORDS_PATH):
        assert b"\r" not in each_path.read_bytes()


def _tree_snapshot(root: Path) -> dict[str, bytes]:
    return {each.relative_to(root).as_posix(): each.read_bytes() for each in sorted(root.rglob("*")) if each.is_file()}


def _dry_run(root: Path, resolved_claude: str | None = "/opt/bin/claude", trial_count: int = 2) -> int:
    return dry_run_arm(
        eval_root=root,
        arm_name="baseline",
        trial_count=trial_count,
        task_id=None,
        is_direct=False,
        claude_resolver=lambda: resolved_claude,
        order_seed=20261205,
    )


def test_dry_run_prints_the_matrix_and_argv_and_writes_nothing(eval_root: Path, caplog: pytest.LogCaptureFixture) -> None:
    before = _tree_snapshot(eval_root.parent)
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert _dry_run(eval_root) == 0
    assert _tree_snapshot(eval_root.parent) == before
    assert "plan: task-1 t1 run" in caplog.text and "plan: task-1 t2 run" in caplog.text
    request = LaunchRequest(
        workspace=Path("<workspace>"),
        prompt="",
        model=BASELINE_MODEL,
        reasoning_effort="high",
        extra_cli_arguments=(),
        setting_sources=None,
        max_turns=60,
        stream_path=Path("<run-directory>") / "baseline+task-1+t1.stream.jsonl",
        report_path=Path("<run-directory>") / "baseline+task-1+t1.broker-report.json",
        timeout_seconds=1800,
    )
    assert f"argv: {json.dumps(launch_argv(request, False, '/opt/bin/claude'))}" in caplog.text
    assert "--setting-sources" not in caplog.text


def test_dry_run_prints_the_model_family_and_prompt_metadata(eval_root: Path, caplog: pytest.LogCaptureFixture) -> None:
    prompt_bytes = b"Find the retry budget."
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert _dry_run(eval_root) == 0
    assert f"model {BASELINE_MODEL}, effort high, family fable," in caplog.text
    expected_prompt_line = (
        f"prompt: {len(prompt_bytes)} chars, {len(prompt_bytes)} UTF-8 bytes, prefix 0 chars,"
        f" sha256 {hashlib.sha256(prompt_bytes).hexdigest()[:12]}"
    )
    assert caplog.text.count(expected_prompt_line) == 2
    assert "Find the retry budget." not in caplog.text


@pytest.mark.parametrize(
    ("model", "expected_family"),
    [("claude-fable-5-2", "fable"), ("claude-fable", "fable"), ("claude-haiku-5-5", "haiku"), ("gpt-5", "unknown")],
)
def test_model_family_is_the_word_after_claude(model: str, expected_family: str) -> None:
    assert model_family(model) == expected_family


def test_dry_run_marks_finished_trials_as_skipped(eval_root: Path, caplog: pytest.LogCaptureFixture) -> None:
    assert _run(eval_root, ScriptedLauncher([agreeing_stream(two_request_events())])) == 0
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert _dry_run(eval_root) == 0
    assert "plan: task-1 t1 skip" in caplog.text and "plan: task-1 t2 run" in caplog.text


def test_dry_run_refuses_an_unresolved_launcher_and_a_changed_fixture(eval_root: Path) -> None:
    assert _dry_run(eval_root, resolved_claude=None) == 2
    assert _run(eval_root, ScriptedLauncher([agreeing_stream(two_request_events())])) == 0
    (eval_root / "fixture" / "pkg" / "retry.py").write_text("BUDGET = 6\n")
    assert _dry_run(eval_root) == 2


def test_dry_run_flag_creates_no_run_directory(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def refuse_mkdtemp(*all_arguments: object, **all_options: object) -> str:
        raise AssertionError("a dry run must not create a run directory")

    root = build_eval_root(tmp_path)
    monkeypatch.setattr(run_trials, "EVAL_ROOT", root)
    monkeypatch.setattr(run_trials.tempfile, "mkdtemp", refuse_mkdtemp)
    monkeypatch.setattr(run_trials, "resolve_claude", lambda: "/opt/bin/claude")
    monkeypatch.setattr(run_trials.summary_logger, "handlers", [])
    monkeypatch.setattr(run_trials.summary_logger, "propagate", True)
    monkeypatch.setattr(sys, "argv", ["run_trials.py", "--arm", "baseline", "--trials", "1", "--dry-run"])
    assert run_trials.main() == 0


def test_run_log_write_error_exits_three_and_never_one(eval_root: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    def refuse_log(log_path: Path, all_log_fields: dict[str, object]) -> None:
        raise PermissionError(13, "Permission denied", str(log_path))

    monkeypatch.setattr(run_trials, "_append_log", refuse_log)
    launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
    with caplog.at_level(logging.ERROR, logger="run_trials.summary"):
        assert _run(eval_root, launcher) == 3
    assert "fatal:" in caplog.text and "run-log.jsonl" in caplog.text
    assert launcher.all_requests == []


def test_orphan_removal_error_exits_three(eval_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse_removal(*all_arguments: object) -> list[str]:
        raise OSError(16, "Device or resource busy", "usage_records/claude-code/baseline/task-1/t9.jsonl")

    monkeypatch.setattr(run_trials, "remove_orphan_records", refuse_removal)
    launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
    assert _run(eval_root, launcher) == 3
    assert launcher.all_requests == []


def test_run_directory_error_exits_three(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse_directory(*all_arguments: object, **all_options: object) -> str:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(run_trials.tempfile, "mkdtemp", refuse_directory)
    monkeypatch.setattr(sys, "argv", ["run_trials.py", "--arm", "baseline", "--trials", "1"])
    assert run_trials.main() == 3
