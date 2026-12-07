"""Check the product-aware broker exit labels and the ``run_trials.py --suite`` command line."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from trial_support.broker_refusal import classify_broker_exit
from trial_support.suite_cli import (
    live_seams_factory,
    parse_suite_arguments,
    run_suite_command,
)
from trial_support.suite_flag import is_suite_command
from trial_support.tests.suite_runs import (
    SYNTHETIC_ACCOUNT_DIGEST,
    FakeLaunch,
    FakeLauncher,
    SeamRecorder,
    build_suite_eval_root,
    fake_seams,
)

EVAL_ROOT = Path(__file__).resolve().parents[2]


def _codex_attempt(status: str) -> dict[str, object]:
    return {"type": "attempt", "account": "synthetic", "status": status}


def should_label_a_codex_child_that_ran_and_failed_without_stopping_the_run() -> None:
    refusal = classify_broker_exit(
        5, {"events": [_codex_attempt("command_failed")], "child_exit_code": 3}, "codex"
    )
    assert (refusal.label, refusal.runner_exit_code, refusal.has_claude_run) == (
        "codex-command-failed",
        None,
        True,
    )
    assert refusal.detail.endswith("codex exited 3")


def should_label_a_codex_child_the_relay_could_not_start_as_a_stop() -> None:
    refusal = classify_broker_exit(
        5,
        {"events": [_codex_attempt("command_failed")], "child_exit_code": 127},
        "codex",
    )
    assert (refusal.label, refusal.runner_exit_code, refusal.has_claude_run) == (
        "codex-not-started",
        5,
        False,
    )


def should_keep_the_claude_meaning_of_broker_exit_five() -> None:
    refusal = classify_broker_exit(
        5, {"events": [_codex_attempt("advisor_blocked")], "child_exit_code": 1}
    )
    assert refusal.label == "advisor-blocked"


def should_let_an_attempt_status_outrank_the_codex_exit() -> None:
    refusal = classify_broker_exit(
        5, {"events": [_codex_attempt("usage_limited")], "child_exit_code": 1}, "codex"
    )
    assert (refusal.label, refusal.runner_exit_code) == ("broker-usage-limited", 6)


@pytest.mark.parametrize(
    ("all_words", "expected"),
    [
        (["--suite", "codex-cli"], True),
        (["--suite=codex-cli"], True),
        (["--arm", "baseline"], False),
        (["--suites"], False),
    ],
)
def should_detect_a_suite_command_line(all_words: list[str], expected: bool) -> None:
    assert is_suite_command(all_words) is expected


def should_parse_a_suite_command_line() -> None:
    parsed = parse_suite_arguments(
        [
            "--suite",
            "chatgpt-codex-exec",
            "--ladder-step",
            "2",
            "--arm",
            "baseline",
            "--account-digest",
            "0d6e4079e367",
        ]
    )
    assert (parsed.suite, parsed.ladder_step, parsed.arm, parsed.account_digest) == (
        "chatgpt-codex-exec",
        2,
        ["baseline"],
        "0d6e4079e367",
    )


@pytest.mark.parametrize(
    "all_words",
    [
        ["--suite", "codex-cli"],
        ["--suite", "claude-web", "--ladder-step", "1"],
        ["--suite", "codex-cli", "--ladder-step", "1", "--trials", "5"],
        ["--suite", "codex-cli", "--ladder-step", "1", "--account-digest", "XYZ"],
        [
            "--suite",
            "codex-cli",
            "--ladder-step",
            "1",
            "--dry-run",
            "--write-preregistration",
        ],
        [
            "--suite",
            "codex-cli",
            "--ladder-step",
            "1",
            "--write-preregistration",
            "--arm",
            "baseline",
        ],
        ["--suite", "codex-cli", "--ladder-step", "1", "--capture", "c.json"],
        [
            "--suite",
            "claude-web",
            "--ladder-step",
            "1",
            "--dry-run",
            "--capture",
            "c.json",
        ],
        [
            "--suite",
            "claude-web",
            "--ladder-step",
            "1",
            "--arm",
            "baseline",
            "--capture",
            "c.json",
        ],
        [
            "--suite",
            "claude-web",
            "--ladder-step",
            "1",
            "--task-id",
            "t",
            "--capture",
            "c.json",
        ],
        [
            "--suite",
            "claude-web",
            "--ladder-step",
            "1",
            "--arm",
            "baseline",
            "--task-id",
            "t",
        ],
    ],
)
def should_refuse_a_malformed_suite_command_line(all_words: list[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        parse_suite_arguments(all_words)
    assert exit_info.value.code == 2


def should_route_a_suite_command_line_through_run_trials_to_the_suite_dry_run() -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "run_trials.py",
            "--suite",
            "antigravity-cli",
            "--ladder-step",
            "3",
            "--account-digest",
            "0d6e4079e367",
            "--task-id",
            "count-limit-failures",
            "--dry-run",
        ],
        cwd=EVAL_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "model claude-opus-5-5-high, effort high, family opus" in completed.stdout
    assert "plan: baseline-s3 count-limit-failures t1" in completed.stdout


def should_run_a_suite_dry_run_command_with_the_given_seams(tmp_path: Path) -> None:
    eval_root = build_suite_eval_root(tmp_path / "eval")
    launcher = FakeLauncher([FakeLaunch()])
    exit_code = run_suite_command(
        [
            "--suite",
            "codex-cli",
            "--ladder-step",
            "1",
            "--account-digest",
            SYNTHETIC_ACCOUNT_DIGEST,
            "--dry-run",
        ],
        eval_root,
        lambda: fake_seams(launcher, SeamRecorder()),
    )
    assert (exit_code, launcher.all_requests) == (0, [])
    assert (eval_root / "trials.jsonl").read_text(encoding="utf-8") == ""


def should_write_the_suite_preregistration_from_the_command(tmp_path: Path) -> None:
    eval_root = build_suite_eval_root(tmp_path / "eval")
    exit_code = run_suite_command(
        [
            "--suite",
            "chatgpt-codex-exec",
            "--ladder-step",
            "1",
            "--account-digest",
            SYNTHETIC_ACCOUNT_DIGEST,
            "--write-preregistration",
        ],
        eval_root,
        lambda: fake_seams(FakeLauncher([FakeLaunch()]), SeamRecorder()),
    )
    assert exit_code == 0
    (registered_file,) = (eval_root / "preregistration" / "chatgpt").glob("s1-*.json")
    assert registered_file.is_file()


def should_parse_a_claude_web_import() -> None:
    parsed = parse_suite_arguments(
        [
            "--suite",
            "claude-web",
            "--ladder-step",
            "1",
            "--arm",
            "baseline",
            "--task-id",
            "sum-settled-cents",
            "--capture",
            "C:/captures/one.json",
        ]
    )
    assert (parsed.suite, parsed.arm, parsed.task_id, parsed.capture) == (
        "claude-web",
        ["baseline"],
        "sum-settled-cents",
        Path("C:/captures/one.json"),
    )


def should_route_a_claude_web_dry_run_through_run_trials() -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "run_trials.py",
            "--suite=claude-web",
            "--ladder-step",
            "1",
            "--task-id",
            "sum-settled-cents",
            "--dry-run",
        ],
        cwd=EVAL_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "model claude-sonnet-5-5, effort medium, family sonnet" in completed.stdout
    assert "plan: baseline-s1 sum-settled-cents t1" in completed.stdout


def should_build_live_seams_with_the_given_grader_and_checkout(tmp_path: Path) -> None:
    def grader(*all_arguments: object) -> str:
        return "pass"

    seams = live_seams_factory(
        tmp_path / "account_broker.py",
        grader,
        lambda root: "e" * 40,
        lambda seconds: None,
    )()
    assert seams.grader is grader
    assert seams.source_check(tmp_path) == "e" * 40
