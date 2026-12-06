"""Shared fixture paths, suites and fake-harness spec writers for the launcher tests."""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

import pytest

from harness_launchers.launch import HarnessLaunchRequest
from harness_suites.config.constants import (
    ANTIGRAVITY_SUITE_PATH,
    CHATGPT_SUITE_PATH,
    CODEX_SUITE_PATH,
)
from harness_suites.suite import HarnessSuite, load_suite

FIXTURE_FOLDER = Path(__file__).resolve().parent / "fixtures"
FAKE_HARNESS_SCRIPT = FIXTURE_FOLDER / "fake_harness.py"
CODEX_STREAM_FIXTURE = FIXTURE_FOLDER / "codex_exec_stream.jsonl"
ANTIGRAVITY_STREAM_FIXTURE = FIXTURE_FOLDER / "antigravity_stream.jsonl"
CODEX_ROLLOUT_FIXTURE = (
    Path(__file__).resolve().parents[2]
    / "harness_extractors"
    / "tests"
    / "fixtures"
    / "codex_rollout.jsonl"
)
FIXTURE_THREAD = "thread-fixture-1"
FAKE_WORDS = (sys.executable, str(FAKE_HARNESS_SCRIPT))


SYNTHETIC_SIGNED_IN_ACCOUNT = "synthetic-agy@example.invalid"


def codex_suite(account_route: str = "direct") -> HarnessSuite:
    suite = load_suite(CODEX_SUITE_PATH, 1)
    return dataclasses.replace(suite, account_route=account_route)


def chatgpt_suite() -> HarnessSuite:
    return load_suite(CHATGPT_SUITE_PATH, 1)


def antigravity_suite(ladder_step: int = 1) -> HarnessSuite:
    return load_suite(ANTIGRAVITY_SUITE_PATH, ladder_step)


def agy_log_text(account_name: str) -> str:
    return (
        "I1206 00:00:00.000000       1 server.go:1] starting\n"
        f"I1206 00:00:01.000000       1 server_oauth.go:221] applyAuthResult: email={account_name}, authMethod=consumer, quotaProject=\n"
    )


def with_caps(
    suite: HarnessSuite, max_turns: int, timeout_seconds: int
) -> HarnessSuite:
    return dataclasses.replace(suite, max_turns=max_turns, timeout_seconds=timeout_seconds)


def launch_request(
    suite: HarnessSuite,
    tmp_path: Path,
    arm_name: str = "baseline",
    pin: str | None = None,
) -> HarnessLaunchRequest:
    workspace = tmp_path / "workspace"
    run_directory = tmp_path / "run"
    workspace.mkdir(exist_ok=True)
    run_directory.mkdir(exist_ok=True)
    arm = suite.arm_named(arm_name)
    return HarnessLaunchRequest(
        suite,
        arm,
        "count-limit-failures",
        arm.prompt_prefix + "Count them.",
        "t1",
        workspace,
        run_directory,
        pin,
    )


def write_spec(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **all_spec_fields: object
) -> Path:
    record_path = tmp_path / "record.json"
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(
        json.dumps({"record_path": str(record_path), **all_spec_fields}),
        encoding="utf-8",
    )
    monkeypatch.setenv("FAKE_HARNESS_SPEC", str(spec_path))
    return record_path


def codex_home_spec(tmp_path: Path) -> dict[str, object]:
    home = tmp_path / "codex-home"
    return {
        "stdout_source": str(CODEX_STREAM_FIXTURE),
        "rollout_source": str(CODEX_ROLLOUT_FIXTURE),
        "rollout_directory": str(home / "sessions" / "2026" / "12" / "06"),
        "rollout_name": f"rollout-2026-12-06T00-00-00-{FIXTURE_THREAD}.jsonl",
        "last_message": "ANSWER: 7",
    }
