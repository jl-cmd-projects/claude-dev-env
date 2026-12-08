"""Drive the checkout guard: each trial records its source_commit, and a run refuses a checkout whose run inputs differ from it."""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

import run_trials
from token_table_support.aggregate import build_rows
from token_table_support.records import load_trials
from trial_support.checkout import clean_checkout_commit
from trial_support.definitions import TrialRunFatal
from trial_support.tests.git_checkout import commit_all, git
from trial_support.tests.scripted_streams import (
    ScriptedLauncher,
    agreeing_stream,
    answer_grader,
    build_eval_root,
    two_request_events,
)

COMMIT_PATTERN = re.compile(r"[0-9a-f]{40}")


def _new_root(root: Path) -> Path:
    root.mkdir(parents=True)
    return build_eval_root(root)


def _guarded_root(root: Path) -> Path:
    _new_root(root)
    for each_relative in (
        "grade.py",
        "grade_support/oracle.py",
        "token_table_support/records.py",
        "trial_support/trial.py",
        "comparison_support/decision.py",
        "comparison_support/config/constants.py",
        "run_trials.py",
        "extract_usage.py",
        "build_table.py",
        "results.md",
    ):
        (root / each_relative).parent.mkdir(parents=True, exist_ok=True)
        (root / each_relative).write_bytes(b"VALUE = 1\n")
    return root


@pytest.fixture
def checkout_root(tmp_path: Path) -> Path:
    root = _guarded_root(tmp_path / "eval")
    commit_all(root)
    return root


def _run(root: Path, launcher: ScriptedLauncher, source_check: Callable[[Path], str]) -> int:
    run_directory = root.parent / f"{root.name}-run"
    run_directory.mkdir(exist_ok=True)
    return run_trials.run_arms(
        eval_root=root,
        all_arm_names=["baseline"],
        trial_count=1,
        task_id=None,
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=20261205,
        lock_directory=run_directory,
        source_check=source_check,
    )


def test_a_clean_checkout_returns_its_head_commit(checkout_root: Path) -> None:
    head = clean_checkout_commit(checkout_root)
    assert COMMIT_PATTERN.fullmatch(head)
    assert head == git(checkout_root, "rev-parse", "HEAD").strip()


@pytest.mark.parametrize(
    "changed_path",
    [
        "arms.json",
        "tasks.json",
        "fixture/pkg/retry.py",
        "fixture/new_module.py",
        "grade.py",
        "grade_support/oracle.py",
        "token_table_support/records.py",
        "trial_support/trial.py",
        "trial_support/brand_new.py",
        "comparison_support/decision.py",
        "comparison_support/config/constants.py",
        "preregistration/claude-code/s1-0a1b2c3d.json",
        "run_trials.py",
        "shipped_arms.json",
        "extract_usage.py",
        ".claude/hillclimb/features-start-with-an-eval/session_eval_support/session.py",
        ".claude/hillclimb/rules-index/rules_eval_support/launch.py",
    ],
)
def test_a_change_to_a_run_input_is_refused_with_its_path(
    checkout_root: Path, changed_path: str
) -> None:
    (checkout_root / changed_path).parent.mkdir(parents=True, exist_ok=True)
    (checkout_root / changed_path).write_bytes(b"CHANGED = 2\n")
    with pytest.raises(TrialRunFatal, match=re.escape(changed_path)):
        clean_checkout_commit(checkout_root)


def test_a_staged_change_is_refused(checkout_root: Path) -> None:
    (checkout_root / "tasks.json").write_bytes(b"{}\n")
    git(checkout_root, "add", "tasks.json")
    with pytest.raises(TrialRunFatal, match="tasks.json"):
        clean_checkout_commit(checkout_root)


def _commit_ignore_rules(root: Path) -> None:
    (root / ".gitignore").write_bytes(b"eval*\n*.log\n__pycache__/\n*.py[co]\n.pytest_cache/\n")
    commit_all(root)


@pytest.mark.parametrize(
    "ignored_path",
    ["trial_support/evaluate.py", "grade_support/notes.log", "comparison_support/evaluation_rule.py"],
)
def test_an_untracked_run_input_the_gitignore_matches_is_refused(
    checkout_root: Path, ignored_path: str
) -> None:
    _commit_ignore_rules(checkout_root)
    (checkout_root / ignored_path).write_bytes(b"CHANGED = 2\n")
    with pytest.raises(TrialRunFatal, match=re.escape(ignored_path)):
        clean_checkout_commit(checkout_root)


def test_python_build_output_under_a_run_input_is_not_refused(checkout_root: Path) -> None:
    _commit_ignore_rules(checkout_root)
    for each_relative in (
        "trial_support/__pycache__/trial.cpython-313.pyc",
        "grade_support/oracle.pyc",
        "trial_support/.pytest_cache/v/cache/lastfailed",
    ):
        (checkout_root / each_relative).parent.mkdir(parents=True, exist_ok=True)
        (checkout_root / each_relative).write_bytes(b"\x00")
    assert clean_checkout_commit(checkout_root) == git(checkout_root, "rev-parse", "HEAD").strip()


@pytest.mark.parametrize(
    "changed_path",
    [
        "trials.jsonl",
        "usage_records/claude-code/baseline/task-1/t1.jsonl",
        "run_logs/claude-code/baseline.jsonl",
        "results.md",
        "build_table.py",
    ],
)
def test_records_and_tables_may_differ_from_the_commit(
    checkout_root: Path, changed_path: str
) -> None:
    (checkout_root / changed_path).parent.mkdir(parents=True, exist_ok=True)
    (checkout_root / changed_path).write_bytes(b"{}\n")
    assert COMMIT_PATTERN.fullmatch(clean_checkout_commit(checkout_root))


def test_a_folder_outside_any_repository_is_refused(tmp_path: Path) -> None:
    root = _guarded_root(tmp_path / "loose")
    with pytest.raises(TrialRunFatal, match="checkout"):
        clean_checkout_commit(root)


def test_each_trial_and_the_run_log_record_the_source_commit(tmp_path: Path) -> None:
    root = _new_root(tmp_path / "eval")
    source_commit = "a" * 40
    assert (
        _run(
            root,
            ScriptedLauncher([agreeing_stream(two_request_events())]),
            lambda eval_root: source_commit,
        )
        == 0
    )
    (provenance_line,) = (
        (root / "run_logs/claude-code/baseline.jsonl")
        .read_bytes()
        .decode("utf-8")
        .splitlines()
    )
    assert json.loads(provenance_line)["source_commit"] == source_commit
    run_log = (
        (tmp_path / "eval-run" / "run-log.jsonl")
        .read_bytes()
        .decode("utf-8")
        .splitlines()
    )
    assert json.loads(run_log[0])["source_commit"] == source_commit
    assert build_rows(root, load_trials(root))


def test_a_refused_checkout_launches_nothing_and_writes_nothing(tmp_path: Path) -> None:
    root = _new_root(tmp_path / "eval")

    def refuse(eval_root: Path) -> str:
        raise TrialRunFatal("the checkout differs from HEAD in arms.json")

    launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
    assert _run(root, launcher, refuse) == 2
    assert launcher.all_requests == []
    assert (root / "trials.jsonl").read_bytes() == b""
    assert not (root / "run_logs").exists() and not (root / "usage_records").exists()


def test_a_live_run_from_a_dirty_checkout_exits_2(checkout_root: Path) -> None:
    (checkout_root / "arms.json").write_bytes(
        (checkout_root / "arms.json").read_bytes() + b"\n"
    )
    launcher = ScriptedLauncher([agreeing_stream(two_request_events())])
    assert _run(checkout_root, launcher, clean_checkout_commit) == 2
    assert launcher.all_requests == []


def test_a_live_run_from_a_clean_checkout_records_its_head(checkout_root: Path) -> None:
    head = clean_checkout_commit(checkout_root)
    assert (
        _run(
            checkout_root,
            ScriptedLauncher([agreeing_stream(two_request_events())]),
            clean_checkout_commit,
        )
        == 0
    )
    (provenance_line,) = (
        (checkout_root / "run_logs/claude-code/baseline.jsonl")
        .read_bytes()
        .decode("utf-8")
        .splitlines()
    )
    assert json.loads(provenance_line)["source_commit"] == head


def test_command_line_runs_the_checkout_guard_before_the_first_launch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _new_root(tmp_path / "eval")
    all_checked: list[Path] = []

    def refuse(eval_root: Path) -> str:
        all_checked.append(eval_root)
        raise TrialRunFatal("the checkout differs from HEAD in tasks.json")

    monkeypatch.setattr(
        sys, "argv", ["run_trials.py", "--arm", "baseline", "--trials", "1", "--direct"]
    )
    monkeypatch.setattr(
        run_trials.tempfile, "mkdtemp", lambda prefix: str(tmp_path / "run")
    )
    monkeypatch.setattr(run_trials.tempfile, "gettempdir", lambda: str(tmp_path))
    (tmp_path / "run").mkdir()
    monkeypatch.setattr(run_trials.summary_logger, "handlers", [])
    monkeypatch.setattr(run_trials.summary_logger, "propagate", True)
    assert (
        run_trials.main(eval_root=root, checkout=refuse, config_probe=lambda account_digest, is_direct: "0" * 12)
        == 2
    )
    assert all_checked == [root]
    assert (root / "trials.jsonl").read_bytes() == b""
