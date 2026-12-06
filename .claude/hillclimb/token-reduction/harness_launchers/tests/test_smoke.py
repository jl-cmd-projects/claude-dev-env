"""Check that a launched trial's telemetry reduces through the merged extractors and reports counts only."""

from __future__ import annotations

from pathlib import Path

import pytest

from extract_usage import UsageExtractionRunFatal
from harness_launchers.launch import TrialLaunch, launch_trial
from harness_launchers.smoke import extract_trial, harness_executable, smoke_summary
from harness_launchers.tests.fake_runs import (
    ANTIGRAVITY_STREAM_FIXTURE,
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
    assert harness_executable(codex_suite("broker")) == "codex"
    monkeypatch.setattr(
        "harness_launchers.smoke.shutil.which", lambda name: f"C:/bin/{name}.exe"
    )
    assert harness_executable(antigravity_suite()) == "C:/bin/agy.exe"
    assert harness_executable(codex_suite("direct")) == "C:/bin/codex.exe"
