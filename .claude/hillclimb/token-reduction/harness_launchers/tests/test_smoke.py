"""Check that a launched trial's telemetry reduces through the merged extractors and reports counts only."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from extract_usage import UsageExtractionRunFatal
from harness_launchers.launch import TrialLaunch, launch_trial
from harness_launchers.smoke import extract_trial, harness_executable, smoke_summary
from harness_launchers.tests.fake_runs import (
    ANTIGRAVITY_STREAM_FIXTURE,
    CODEX_ROLLOUT_FIXTURE,
    CODEX_STREAM_FIXTURE,
    FAKE_WORDS,
    antigravity_suite,
    codex_home_spec,
    codex_suite,
    launch_request,
    write_spec,
)


def should_reduce_a_codex_trial_against_its_exec_stream(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    write_spec(monkeypatch, tmp_path, **codex_home_spec(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    suite = codex_suite("direct")
    launch = launch_trial(launch_request(suite, tmp_path), FAKE_WORDS)
    extraction = extract_trial(suite, launch)
    summary = smoke_summary(launch, extraction, "pass")
    assert summary["request_count"] == 2
    assert summary["totals"] == {
        "input_tokens": 35675,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 43520,
        "output_tokens": 280,
    }
    assert summary["cumulative_input_tokens"] == 79195
    assert summary["account_digest"] == "direct"
    assert "exec turn.completed usage" in extraction.all_reconciliation_sources


def should_reduce_an_antigravity_trial_from_its_stream(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    write_spec(monkeypatch, tmp_path, stdout_source=str(ANTIGRAVITY_STREAM_FIXTURE))
    suite = antigravity_suite()
    launch = launch_trial(launch_request(suite, tmp_path), FAKE_WORDS)
    summary = smoke_summary(launch, extract_trial(suite, launch), "fail")
    assert summary["cumulative_input_tokens"] == 39278 + 38543
    assert (summary["label"], summary["outcome"], summary["turn_count"]) == (
        "ok",
        "fail",
        2,
    )


def should_refuse_a_trial_without_telemetry(tmp_path: Path) -> None:
    launch = TrialLaunch(
        "launch-error",
        "OSError",
        None,
        0.0,
        0,
        tmp_path / "s.jsonl",
        tmp_path / "e.txt",
        None,
        "",
        None,
    )
    with pytest.raises(UsageExtractionRunFatal, match="no telemetry file"):
        extract_trial(antigravity_suite(), launch)
    assert smoke_summary(launch, None, None)["cumulative_input_tokens"] == 0


def should_let_the_broker_resolve_codex_and_resolve_agy_on_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("harness_launchers.smoke.shutil.which", lambda name: None)
    assert harness_executable(codex_suite("broker")) is None
    monkeypatch.setattr(
        "harness_launchers.smoke.shutil.which", lambda name: f"C:/bin/{name}.exe"
    )
    assert harness_executable(antigravity_suite()) == "C:/bin/agy.exe"
    assert harness_executable(codex_suite("direct")) == "C:/bin/codex.exe"
    assert harness_executable(codex_suite("broker")) == "codex"


def should_reduce_a_turn_capped_codex_trial_from_its_rollout_alone(tmp_path: Path) -> None:
    capped_stream = tmp_path / "capped.jsonl"
    capped_stream.write_bytes(b"".join(CODEX_STREAM_FIXTURE.read_bytes().splitlines(keepends=True)[:5]))
    launch = TrialLaunch(
        "turn-cap", "stopped", None, 1.0, 61, capped_stream, tmp_path / "e.txt", CODEX_ROLLOUT_FIXTURE, "", "direct"
    )
    extraction = extract_trial(codex_suite("direct"), launch)
    assert "exec turn.completed usage" not in extraction.all_reconciliation_sources
    assert smoke_summary(launch, extraction, "fail")["cumulative_input_tokens"] == 79195


@pytest.mark.parametrize(
    ("all_step_words", "expected_message"),
    [([], b"--ladder-step"), (["--ladder-step", "4"], b"the ladder has no step 4")],
)
def should_refuse_a_run_without_a_step_of_the_suite_ladder(all_step_words: list[str], expected_message: bytes) -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "harness_launchers.smoke", "--harness", "antigravity-cli", *all_step_words, "--arm",
         "baseline", "--task-id", "count-limit-failures", "--out", "unused-folder"],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 2
    assert expected_message in completed.stderr
    assert not (Path(__file__).resolve().parents[2] / "unused-folder").exists()


@pytest.mark.parametrize("harness", ["codex-cli", "chatgpt-codex-exec"])
def should_refuse_a_brokered_run_without_an_account_pin(harness: str) -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "harness_launchers.smoke", "--harness", harness, "--ladder-step", "1", "--arm",
         "baseline", "--task-id", "count-limit-failures", "--out", "unused-folder"],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 2
    assert b"pass --account-digest" in completed.stderr
    assert not (Path(__file__).resolve().parents[2] / "unused-folder").exists()


def should_refuse_an_arm_the_suite_lacks() -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "harness_launchers.smoke", "--harness", "antigravity-cli", "--ladder-step", "1", "--arm",
         "no-user-config", "--task-id", "count-limit-failures", "--out", "unused-folder"],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 2
    assert b"is not in the suite" in completed.stderr
    assert not (Path(__file__).resolve().parents[2] / "unused-folder").exists()


def should_count_the_finished_steps_of_a_turn_capped_antigravity_trial(tmp_path: Path) -> None:
    capped_stream = tmp_path / "capped.jsonl"
    all_fixture_lines = ANTIGRAVITY_STREAM_FIXTURE.read_bytes().splitlines(keepends=True)
    capped_stream.write_bytes(b"".join(all_fixture_lines[:-1]) + all_fixture_lines[-1][:20])
    launch = TrialLaunch(
        "turn-cap", "stopped", None, 1.0, 61, capped_stream, tmp_path / "e.txt", capped_stream, "", "direct"
    )
    extraction = extract_trial(antigravity_suite(), launch)
    assert extraction.is_stopped_before_session_total
    assert extraction.all_reconciliation_sources == ()
    assert smoke_summary(launch, extraction, "fail")["cumulative_input_tokens"] == 39278 + 38543
