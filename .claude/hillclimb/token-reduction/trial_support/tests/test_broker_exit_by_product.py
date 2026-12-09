"""Check that the broker's exit 5 means one thing for Claude and another for Codex."""

from __future__ import annotations

from harness_launchers.config.constants import RELAY_START_FAILED_EXIT_CODE
from trial_support.broker_refusal import classify_broker_exit
from trial_support.config.suite_constants import CHILD_NOT_STARTED_EXIT_CODE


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


def should_read_the_same_not_started_exit_the_relay_returns() -> None:
    assert CHILD_NOT_STARTED_EXIT_CODE == RELAY_START_FAILED_EXIT_CODE
