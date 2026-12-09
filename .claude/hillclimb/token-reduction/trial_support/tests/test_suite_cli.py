"""Check the product-aware broker exit labels and the ``run_trials.py --suite`` command line."""

from __future__ import annotations

import dataclasses
import json
import subprocess
import sys
from pathlib import Path

import pytest

import run_trials
from trial_support.suite_cli import (
    live_seams_factory,
    parse_suite_arguments,
    run_suite_command,
)
from trial_support.suite_flag import is_suite_command
from trial_support.suite_preregistration import suite_runner_digest
from trial_support.tests.suite_runs import (
    SYNTHETIC_ACCOUNT_DIGEST,
    FakeLaunch,
    FakeLauncher,
    SeamRecorder,
    build_suite_eval_root,
    fake_seams,
)
from trial_support.tests.web_captures import (
    build_web_eval_root,
    web_request,
    web_seams,
)
from trial_support.web_suite_run import write_web_preregistration_file

EVAL_ROOT = Path(__file__).resolve().parents[2]
WEB_DRY_RUN_WORDS = [
    "run_trials.py",
    "--suite=claude-web",
    "--ladder-step",
    "1",
    "--task-id",
    "sum-settled-cents",
    "--dry-run",
]
MOVED_RUNNER_DIGEST = "0" * 12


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
            "codex-cli",
            "--ladder-step",
            "2",
            "--arm",
            "baseline",
            "--account-digest",
            "0d6e4079e367",
        ]
    )
    assert (parsed.suite, parsed.ladder_step, parsed.arm, parsed.account_digest) == (
        "codex-cli",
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
            "--write-preregistration",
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
            "codex-cli",
            "--ladder-step",
            "1",
            "--account-digest",
            SYNTHETIC_ACCOUNT_DIGEST,
            "--task-id",
            "count-limit-failures",
            "--dry-run",
        ],
        cwd=EVAL_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode in (0, 2), completed.stdout + completed.stderr
    assert completed.stdout.startswith(
        "dry run: suite codex-cli (records codex-cli), step 1, model gpt-6.2-sol, effort medium, family sol"
    ), completed.stdout + completed.stderr


def should_run_a_suite_dry_run_command_with_the_given_seams(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO", logger="run_trials.summary")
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
    assert "plan: baseline-s1 count-limit-failures t1 run" in caplog.messages


def should_write_the_suite_preregistration_from_the_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "trial_support.suite_cli.tempfile.gettempdir", lambda: str(tmp_path)
    )
    eval_root = build_suite_eval_root(tmp_path / "eval")
    exit_code = run_suite_command(
        [
            "--suite",
            "codex-cli",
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
    (registered_file,) = (eval_root / "preregistration" / "codex-cli").glob("s1-*.json")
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


def should_parse_a_claude_web_pilot_check() -> None:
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
            "--dry-run",
            "--capture",
            "C:/captures/pilot.json",
        ]
    )
    assert (parsed.dry_run, parsed.arm, parsed.capture) == (
        True,
        ["baseline"],
        Path("C:/captures/pilot.json"),
    )


def _web_step_one_root(tmp_path: Path) -> Path:
    root = build_web_eval_root(tmp_path / "eval")
    request = dataclasses.replace(
        web_request(root, arm_name=None, task_id=None), ladder_step=1
    )
    assert write_web_preregistration_file(request, web_seams()) == 0
    return root


def _run_trials_web_dry_run(
    root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> tuple[int, str]:
    monkeypatch.setattr(run_trials.summary_logger, "handlers", [])
    monkeypatch.setattr(run_trials.summary_logger, "propagate", True)
    monkeypatch.setattr(sys, "argv", WEB_DRY_RUN_WORDS)
    exit_code = run_trials.main(root)
    return exit_code, capsys.readouterr().out


def should_route_a_claude_web_dry_run_through_run_trials(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _web_step_one_root(tmp_path)
    exit_code, printed_text = _run_trials_web_dry_run(root, monkeypatch, capsys)
    assert exit_code == 0, printed_text
    assert "model claude-sonnet-5-5, effort medium, family sonnet" in printed_text
    assert "pre-registration: matches" in printed_text
    assert "plan: baseline-s1 sum-settled-cents t1 run" in printed_text


def should_refuse_a_claude_web_dry_run_whose_pinned_runner_digest_moved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = _web_step_one_root(tmp_path)
    (registered_file,) = (root / "preregistration" / "claude-web").glob("s1-*.json")
    all_fields = json.loads(registered_file.read_text(encoding="utf-8"))
    assert all_fields["runner_digest"] == suite_runner_digest()
    all_fields["runner_digest"] = MOVED_RUNNER_DIGEST
    registered_file.write_text(
        json.dumps(all_fields, indent=2) + "\n", encoding="utf-8"
    )
    exit_code, printed_text = _run_trials_web_dry_run(root, monkeypatch, capsys)
    assert exit_code == 2, printed_text
    assert (
        f"runner_digest pre-registered {MOVED_RUNNER_DIGEST!r},"
        f" current {suite_runner_digest()!r}"
    ) in printed_text
    assert "plan: " not in printed_text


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
