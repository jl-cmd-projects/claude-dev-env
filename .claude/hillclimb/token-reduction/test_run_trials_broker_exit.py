"""Label each account broker refusal by its cause, wait out a rate-limit hold, and stop at once on a cause a wait cannot fix."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import run_trials
from trial_support.config.constants import (
    METER_PREFLIGHT_MAX_DELAY_SECONDS,
    METER_PREFLIGHT_READ_ATTEMPTS,
    MISSING_TRIALS_EXIT_CODE,
    RUNNER_MODEL_BLOCKED_EXIT_CODE,
    RUNNER_NO_METER_READING_EXIT_CODE,
    RUNNER_QUOTA_SPENT_EXIT_CODE,
    RUNNER_SIGN_IN_REJECTED_EXIT_CODE,
    SUCCESS_EXIT_CODE,
)
from trial_support.meter_preflight import BrokerExit, MeterPreflight
from trial_support.tests.scripted_streams import (
    ScriptedLaunch,
    ScriptedLauncher,
    SequencedLauncher,
    account_digest_of,
    agreeing_stream,
    answer_grader,
    build_eval_root,
    two_request_events,
)
from trial_support.trial import broker_exit_label

ACCOUNT_NAME = "pinned-account"
PINNED_DIGEST = account_digest_of(ACCOUNT_NAME)
NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
UNUSABLE_STREAM = "not json\n"
EMPTY_STREAM = ""
TASK_COUNT = 5
TRIAL_COUNT = 7


def _detail(http_status: int | None, signed_out: bool, retry_seconds: float | None = None) -> dict[str, object]:
    return {
        "account": ACCOUNT_NAME,
        "unread_reason": f"usage probe failed: HTTP Error {http_status}: x" if http_status else "no usable token",
        "http_status": http_status,
        "retry_at": None if retry_seconds is None else (NOW + timedelta(seconds=retry_seconds)).isoformat(),
        "signed_out": signed_out,
    }


def _wait_report(wait_cause: object, all_details: list[object] | None = None) -> dict[str, object]:
    all_entries = [] if all_details is None else all_details
    all_retry_texts = sorted(
        each["retry_at"] for each in all_entries if isinstance(each, dict) and isinstance(each.get("retry_at"), str)
    )
    return {
        "product": "claude",
        "events": [{"type": "pick"}],
        "final_decision": {
            "action": "wait",
            "wait_cause": wait_cause,
            "reason": "the reason text the runner never reads",
            "resets_at": (NOW + timedelta(hours=1)).isoformat(),
            "meter_unread_details": all_entries,
            "retry_at": all_retry_texts[0] if all_retry_texts else None,
        },
    }


def _attempt_report(status: str, claude_exit_code: int | None, **all_extra: object) -> dict[str, object]:
    attempt = {"type": "attempt", "account": ACCOUNT_NAME, "status": status, "exit_code": claude_exit_code, **all_extra}
    return {"product": "claude", "events": [{"type": "pick"}, attempt], "final_decision": {"action": "run"}}


def _no_usable_report(all_details: list[object], all_attempt_statuses: tuple[str, ...] = ()) -> dict[str, object]:
    all_events: list[object] = [{"type": "pick"}]
    all_events.extend(
        {"type": "attempt", "account": ACCOUNT_NAME, "status": each, "exit_code": 1} for each in all_attempt_statuses
    )
    report = _wait_report("meter_unread", all_details)
    return {**report, "events": all_events}


SERVED = ScriptedLaunch(0, agreeing_stream(two_request_events()), _attempt_report("served", 0))


@dataclass
class RecordingSleep:
    all_seconds: list[float] = field(default_factory=list)

    def __call__(self, seconds: float) -> None:
        self.all_seconds.append(seconds)


def _served_preflight(all_argv: list[str]) -> BrokerExit:
    Path(all_argv[all_argv.index("--report") + 1]).write_text(
        json.dumps(_attempt_report("served", 0)), encoding="utf-8"
    )
    return BrokerExit(0, "")


@pytest.fixture
def eval_root(tmp_path: Path) -> Path:
    root = tmp_path / "eval"
    root.mkdir()
    return build_eval_root(root, task_count=TASK_COUNT)


def _run(
    root: Path,
    launcher: object,
    sleep: RecordingSleep | None = None,
    trial_count: int = 1,
    is_direct: bool = False,
    task_id: str | None = "task-1",
) -> int:
    run_directory = root.parent / "run"
    run_directory.mkdir(exist_ok=True)
    return run_trials.run_arms(
        eval_root=root,
        all_arm_names=["baseline"],
        trial_count=trial_count,
        task_id=task_id,
        is_direct=is_direct,
        launcher_factory=lambda each_is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=7,
        lock_directory=run_directory,
        account_digest=None if is_direct else PINNED_DIGEST,
        meter_preflight=MeterPreflight(_served_preflight, sleep or RecordingSleep(), lambda: NOW),
    )


def _log_entries(root: Path) -> list[dict[str, object]]:
    return [json.loads(each) for each in (root.parent / "run" / "run-log.jsonl").read_text(encoding="utf-8").splitlines()]


def _entries_of(root: Path, kind: str) -> list[dict[str, object]]:
    return [each for each in _log_entries(root) if each.get("kind") == kind]


def _manifest_rows(root: Path) -> list[str]:
    return [each for each in (root / "trials.jsonl").read_text(encoding="utf-8").splitlines() if each]


@pytest.mark.parametrize(
    ("exit_code", "broker_report", "expected_label", "expected_detail"),
    [
        (3, _wait_report("meter_unread"), "broker-wait-meter-unread", "wait_cause meter_unread"),
        (3, _wait_report("meter_unread", [_detail(429, False, 300.0)]), "broker-wait-meter-unread", "(HTTP 429)"),
        (3, _wait_report("meter_unread", [_detail(403, True)]), "broker-sign-in-refused", "rejected the sign-in (HTTP 403)"),
        (3, _wait_report("no_room"), "broker-wait-no-room", "wait_cause no_room"),
        (3, _wait_report("outside_roster_spent"), "broker-wait-outside-roster-spent", "wait_cause outside_roster_spent"),
        (3, _wait_report(None), "broker-wait", "no known wait_cause"),
        (3, {}, "broker-wait", "no known wait_cause"),
        (
            3,
            _attempt_report("usage_limited", 1, spent_until="2026-12-07T00:00:00+00:00"),
            "broker-usage-limited",
            "holds the account until 2026-12-07T00:00:00+00:00",
        ),
        (4, _attempt_report("model_blocked", 1), "broker-model-blocked", "refused the arm's model"),
        (4, _attempt_report("sign_in_failed", 1), "broker-sign-in-refused", "claude reported a sign-in failure"),
        (4, _no_usable_report([_detail(401, True)]), "broker-sign-in-refused", "rejected the sign-in (HTTP 401)"),
        (4, _no_usable_report([_detail(None, True)]), "broker-sign-in-refused", "no usable sign-in token"),
        (4, {"product": "claude", "events": [], "final_decision": None}, "broker-no-usable-account", "names no cause"),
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
def test_broker_exit_is_labeled_by_its_cause_from_the_structured_fields(
    exit_code: int, broker_report: dict[str, object], expected_label: str, expected_detail: str
) -> None:
    label, detail = broker_exit_label(exit_code, broker_report)
    assert (label, expected_detail in detail) == (expected_label, True)


def test_model_block_is_never_labeled_a_sign_in_failure() -> None:
    label, detail = broker_exit_label(4, _attempt_report("model_blocked", 1))
    assert label != "broker-no-usable-account" and "sign-in" not in detail


@pytest.mark.parametrize(
    ("exit_code", "broker_report", "expected_label"),
    [
        (5, _attempt_report("advisor_blocked", 7), "advisor-blocked"),
        (4, _attempt_report("advisor_blocked", 2), "advisor-blocked"),
        (3, _attempt_report("served", 0), "broker-wait"),
        (124, _attempt_report("timeout", 124), "nonzero-exit"),
    ],
)
def test_a_failure_after_claude_ran_is_recorded_and_the_run_goes_on(
    eval_root: Path, exit_code: int, broker_report: dict[str, object], expected_label: str
) -> None:
    launcher = SequencedLauncher([ScriptedLaunch(exit_code, UNUSABLE_STREAM, broker_report), SERVED])
    assert _run(eval_root, launcher, trial_count=2) == MISSING_TRIALS_EXIT_CODE
    assert len(launcher.all_requests) == 2
    assert [each["failure"] for each in _entries_of(eval_root, "trial")] == [expected_label, None]
    assert _entries_of(eval_root, "broker_refusal") == []
    assert len(_manifest_rows(eval_root)) == 1


@pytest.mark.parametrize("refusal_exit_code", [3, 4])
def test_sign_in_refused_mid_run_stops_the_arm_at_once_and_records_no_discard(
    eval_root: Path, caplog: pytest.LogCaptureFixture, refusal_exit_code: int
) -> None:
    refused = ScriptedLaunch(refusal_exit_code, EMPTY_STREAM, _no_usable_report([_detail(403, True)]))
    launcher = SequencedLauncher([SERVED] * 14 + [refused])
    sleep = RecordingSleep()
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        exit_code = _run(eval_root, launcher, sleep, trial_count=TRIAL_COUNT, task_id=None)
    assert exit_code == RUNNER_SIGN_IN_REJECTED_EXIT_CODE
    assert len(launcher.all_requests) == 15 and sleep.all_seconds == []
    all_trial_entries = _entries_of(eval_root, "trial")
    assert [each["status"] for each in all_trial_entries] == ["written"] * 14
    assert len(_manifest_rows(eval_root)) == 14
    (refusal_entry,) = _entries_of(eval_root, "broker_refusal")
    assert refusal_entry["failure"] == "broker-sign-in-refused" and refusal_entry["wait_seconds"] is None
    assert "21 scheduled trials not launched" in caplog.text and "broker-wait" not in caplog.text


def test_sign_in_failure_reported_by_claude_records_the_trial_then_stops(eval_root: Path) -> None:
    launcher = SequencedLauncher([SERVED, ScriptedLaunch(4, UNUSABLE_STREAM, _attempt_report("sign_in_failed", 1))])
    assert _run(eval_root, launcher, trial_count=3) == RUNNER_SIGN_IN_REJECTED_EXIT_CODE
    assert len(launcher.all_requests) == 2
    assert [each["failure"] for each in _entries_of(eval_root, "trial")] == [None, "broker-sign-in-refused"]


def test_model_block_mid_run_records_its_own_label_and_stops_with_runner_exit_8(
    eval_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    blocked = ScriptedLaunch(4, UNUSABLE_STREAM, _attempt_report("model_blocked", 1))
    launcher = SequencedLauncher([SERVED, blocked])
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert _run(eval_root, launcher, trial_count=4) == RUNNER_MODEL_BLOCKED_EXIT_CODE
    assert len(launcher.all_requests) == 2
    blocked_entry = _entries_of(eval_root, "trial")[1]
    assert blocked_entry["failure"] == "broker-model-blocked"
    assert "sign-in" not in str(blocked_entry["detail"])
    assert "2 scheduled trials not launched" in caplog.text


def test_usage_limit_mid_run_records_the_trial_and_stops_with_runner_exit_6(eval_root: Path) -> None:
    limited = ScriptedLaunch(3, UNUSABLE_STREAM, _attempt_report("usage_limited", 1, spent_until="2026-12-09T15:00:00+00:00"))
    launcher = SequencedLauncher([SERVED, limited])
    assert _run(eval_root, launcher, trial_count=4) == RUNNER_QUOTA_SPENT_EXIT_CODE
    assert len(launcher.all_requests) == 2
    assert [each["failure"] for each in _entries_of(eval_root, "trial")] == [None, "broker-usage-limited"]


def test_spent_quota_before_claude_starts_stops_with_runner_exit_6_and_records_nothing(eval_root: Path) -> None:
    launcher = SequencedLauncher([SERVED, ScriptedLaunch(3, EMPTY_STREAM, _wait_report("no_room"))])
    assert _run(eval_root, launcher, trial_count=4) == RUNNER_QUOTA_SPENT_EXIT_CODE
    assert len(launcher.all_requests) == 2
    assert [each["status"] for each in _entries_of(eval_root, "trial")] == ["written"]
    assert [each["failure"] for each in _entries_of(eval_root, "broker_refusal")] == ["broker-wait-no-room"]


def test_rate_limit_hold_mid_run_waits_until_retry_at_and_launches_the_same_trial_again(
    eval_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    held = ScriptedLaunch(3, EMPTY_STREAM, _wait_report("meter_unread", [_detail(429, False, 300.0)]))
    launcher = SequencedLauncher([SERVED, held, SERVED])
    sleep = RecordingSleep()
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert _run(eval_root, launcher, sleep, trial_count=2) == SUCCESS_EXIT_CODE
    assert sleep.all_seconds == [305.0]
    assert [each.stream_path.name for each in launcher.all_requests[1:]] == ["baseline+task-1+t2.stream.jsonl"] * 2
    assert [each["status"] for each in _entries_of(eval_root, "trial")] == ["written", "written"]
    (refusal_entry,) = _entries_of(eval_root, "broker_refusal")
    assert (refusal_entry["trial_id"], refusal_entry["launch"], refusal_entry["wait_seconds"]) == ("t2", 1, 305.0)
    assert "broker-wait-meter-unread" not in [each.get("failure") for each in _entries_of(eval_root, "trial")]


def test_unread_meter_without_structured_fields_waits_on_the_plain_backoff(eval_root: Path) -> None:
    held = ScriptedLaunch(3, EMPTY_STREAM, {"final_decision": {"wait_cause": "meter_unread", "retry_at": "soon"}})
    launcher = SequencedLauncher([held, SERVED])
    sleep = RecordingSleep()
    assert _run(eval_root, launcher, sleep) == SUCCESS_EXIT_CODE
    assert sleep.all_seconds == [60.0]


def test_rate_limit_that_outlasts_every_wait_stops_with_runner_exit_5_and_records_nothing(eval_root: Path) -> None:
    held = ScriptedLaunch(3, EMPTY_STREAM, _wait_report("meter_unread", [_detail(429, False, 7200.0)]))
    launcher = SequencedLauncher([SERVED, held])
    sleep = RecordingSleep()
    assert _run(eval_root, launcher, sleep, trial_count=3) == RUNNER_NO_METER_READING_EXIT_CODE
    assert sleep.all_seconds == [METER_PREFLIGHT_MAX_DELAY_SECONDS] * (METER_PREFLIGHT_READ_ATTEMPTS - 1)
    assert len(launcher.all_requests) == 1 + METER_PREFLIGHT_READ_ATTEMPTS
    assert [each["status"] for each in _entries_of(eval_root, "trial")] == ["written"]
    assert [each["launch"] for each in _entries_of(eval_root, "broker_refusal")] == list(
        range(1, METER_PREFLIGHT_READ_ATTEMPTS + 1)
    )


@pytest.mark.parametrize(
    ("exit_code", "broker_report", "expected_label"),
    [
        (3, {"final_decision": {"wait_cause": ["meter_unread"]}}, "broker-wait"),
        (3, {}, "broker-wait"),
        (4, {"product": "claude", "events": [], "final_decision": None}, "broker-no-usable-account"),
        (6, {"events": [{"type": "unknown_account_digest"}]}, "broker-unknown-account-digest"),
        (2, {}, "nonzero-exit"),
        (127, _attempt_report("start_failed", 127), "nonzero-exit"),
    ],
)
def test_any_other_refusal_before_claude_starts_stops_with_runner_exit_5(
    eval_root: Path, exit_code: int, broker_report: dict[str, object], expected_label: str
) -> None:
    launcher = SequencedLauncher([SERVED, ScriptedLaunch(exit_code, EMPTY_STREAM, broker_report)])
    sleep = RecordingSleep()
    assert _run(eval_root, launcher, sleep, trial_count=3) == RUNNER_NO_METER_READING_EXIT_CODE
    assert len(launcher.all_requests) == 2 and sleep.all_seconds == []
    assert [each["status"] for each in _entries_of(eval_root, "trial")] == ["written"]
    assert [each["failure"] for each in _entries_of(eval_root, "broker_refusal")] == [expected_label]


def test_direct_launch_labels_every_nonzero_exit_nonzero_exit(eval_root: Path) -> None:
    launcher = ScriptedLauncher([UNUSABLE_STREAM], exit_code=5, broker_report=_attempt_report("advisor_blocked", 7))
    assert _run(eval_root, launcher, is_direct=True) == MISSING_TRIALS_EXIT_CODE
    assert _entries_of(eval_root, "trial")[0]["failure"] == "nonzero-exit"
