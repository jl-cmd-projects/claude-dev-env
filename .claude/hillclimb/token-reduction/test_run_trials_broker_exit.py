"""Label each account broker exit code from the broker's contract and its report."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import run_trials
from trial_support.tests.scripted_streams import (
    ScriptedLauncher,
    answer_grader,
    build_eval_root,
)
from trial_support.trial import broker_exit_label

UNUSABLE_STREAM = "not json\n"


def _wait_report(wait_cause: str | None) -> dict[str, object]:
    return {"product": "claude", "events": [{"type": "pick"}], "final_decision": {"action": "wait", "wait_cause": wait_cause}}


def _attempt_report(status: str, claude_exit_code: int) -> dict[str, object]:
    attempt = {"type": "attempt", "account": "acct", "status": status, "exit_code": claude_exit_code}
    return {"product": "claude", "events": [{"type": "pick"}, attempt], "final_decision": {"action": "run"}}


def _run(root: Path, launcher: ScriptedLauncher, is_direct: bool = False) -> int:
    run_directory = root.parent / "run"
    run_directory.mkdir(exist_ok=True)
    return run_trials.run_arms(
        eval_root=root,
        all_arm_names=["baseline"],
        trial_count=1,
        task_id=None,
        is_direct=is_direct,
        launcher_factory=lambda each_is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=7,
        lock_directory=run_directory,
    )


def _failure_entry(root: Path) -> dict[str, object]:
    all_entries = [json.loads(each) for each in (root.parent / "run" / "run-log.jsonl").read_text(encoding="utf-8").splitlines()]
    return next(each for each in all_entries if each.get("kind") == "trial")


@pytest.mark.parametrize(
    ("exit_code", "broker_report", "expected_label", "expected_detail"),
    [
        (3, _wait_report("meter_unread"), "broker-wait-meter-unread", "wait_cause meter_unread"),
        (3, _wait_report("no_room"), "broker-wait-no-room", "wait_cause no_room"),
        (3, _wait_report("outside_roster_spent"), "broker-wait-outside-roster-spent", "wait_cause outside_roster_spent"),
        (3, _wait_report(None), "broker-wait", "no known wait_cause"),
        (3, {}, "broker-wait", "no known wait_cause"),
        (4, {"product": "claude", "events": [], "final_decision": None}, "broker-no-usable-account", "no account passed sign-in"),
        (4, _attempt_report("advisor_blocked", 2), "advisor-blocked", "claude exited 2"),
        (5, _attempt_report("advisor_blocked", 7), "advisor-blocked", "claude exited 7"),
        (6, {"product": "claude", "events": [{"type": "unknown_account_digest"}]}, "broker-unknown-account-digest", "no roster account"),
        (
            6,
            {"product": "claude", "events": [{"type": "ambiguous_account_digest", "account_digest": "0d6e4079e367"}]},
            "broker-ambiguous-account-digest",
            "two or more roster accounts",
        ),
        (6, {}, "broker-account-digest-refused", "neither an unknown nor an ambiguous digest"),
        (1, {}, "nonzero-exit", "session exited 1"),
    ],
)
def test_brokered_exit_is_labeled_from_the_report(
    tmp_path: Path, exit_code: int, broker_report: dict[str, object], expected_label: str, expected_detail: str
) -> None:
    assert broker_exit_label(exit_code, broker_report)[0] == expected_label
    root = tmp_path / "eval"
    root.mkdir()
    build_eval_root(root)
    launcher = ScriptedLauncher([UNUSABLE_STREAM], exit_code=exit_code, broker_report=broker_report)
    assert _run(root, launcher) == 1
    failure_entry = _failure_entry(root)
    assert failure_entry["failure"] == expected_label
    assert expected_detail in str(failure_entry["detail"])
    assert (root / "trials.jsonl").read_bytes() == b""


def test_direct_launch_labels_every_nonzero_exit_nonzero_exit(tmp_path: Path) -> None:
    root = tmp_path / "eval"
    root.mkdir()
    build_eval_root(root)
    launcher = ScriptedLauncher([UNUSABLE_STREAM], exit_code=5, broker_report=_attempt_report("advisor_blocked", 7))
    assert _run(root, launcher, is_direct=True) == 1
    assert _failure_entry(root)["failure"] == "nonzero-exit"
