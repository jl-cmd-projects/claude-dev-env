"""Drive the meter preflight: one usable broker meter reading before the first brokered trial, or a distinct stop."""

from __future__ import annotations

import json
import site
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import run_trials
from trial_support.config.constants import (
    INVALID_INPUT_EXIT_CODE,
    METER_PREFLIGHT_MAX_DELAY_SECONDS,
    METER_PREFLIGHT_READ_ATTEMPTS,
    RUNNER_NO_METER_READING_EXIT_CODE,
    RUNNER_QUOTA_SPENT_EXIT_CODE,
)
from trial_support.meter_preflight import (
    BrokerExit,
    MeterPreflight,
    MeterPreflightRunFatal,
    live_meter_preflight,
    require_meter_reading,
    run_broker_process,
    wait_seconds,
)
from trial_support.tests.scripted_streams import (
    ScriptedLauncher,
    account_digest_of,
    agreeing_stream,
    answer_grader,
    build_eval_root,
    two_request_events,
)

ACCOUNT_NAME = "pinned-account"
PINNED_DIGEST = account_digest_of(ACCOUNT_NAME)
NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
REPOSITORY_BROKER = (
    Path(__file__).resolve().parents[3]
    / "packages"
    / "claude-dev-env"
    / "scripts"
    / "account_broker.py"
)
MAIN_ACCOUNT_DIGEST = account_digest_of("main")
RATE_LIMIT_REASON = "no account meter could be read (pinned-account (HTTP Error 429: Too Many Requests))"
ALL_ACCOUNT_ROOT_VARIABLES = (
    "CLAUDE_CONFIG_DIR",
    "LLM_SETTINGS_PROFILES_ROOT",
    "CLAUDE_CODE_REMOTE",
    "CODEX_HOME",
    "CODEX_ACCOUNT_PROFILES",
    "CODEX_PROFILES_ROOT",
    "CODEX_WEEKLY_FLOOR_DISABLED",
)


def _rate_limit_fields(retry_seconds: float) -> dict[str, object]:
    retry_text = (NOW + timedelta(seconds=retry_seconds)).isoformat()
    return {
        "reason": RATE_LIMIT_REASON,
        "resets_at": retry_text,
        "meter_unread": ["pinned-account"],
        "meter_unread_details": [
            {
                "account": "pinned-account",
                "unread_reason": "usage probe failed: HTTP Error 429: Too Many Requests",
                "http_status": 429,
                "retry_at": retry_text,
                "signed_out": False,
            }
        ],
        "retry_at": retry_text,
    }


def _unread_report(next_check_seconds: float) -> dict[str, object]:
    return {
        "product": "claude",
        "events": [{"type": "pick"}],
        "final_decision": {"action": "wait", "wait_cause": "meter_unread", **_rate_limit_fields(next_check_seconds)},
    }


def _served_report() -> dict[str, object]:
    attempt = {
        "type": "attempt",
        "account": ACCOUNT_NAME,
        "status": "served",
        "exit_code": 0,
    }
    return {
        "product": "claude",
        "events": [{"type": "pick"}, attempt],
        "final_decision": {"action": "run", "meter_unread": []},
    }


@dataclass
class ScriptedBroker:
    """Stand in for the broker process: write each scripted report where the argv names it and return its exit code."""

    all_replies: list[tuple[int | None, dict[str, object] | None]]
    all_argv: list[list[str]] = field(default_factory=list)

    def __call__(self, all_argv: list[str]) -> BrokerExit:
        self.all_argv.append(all_argv)
        exit_code, report = self.all_replies[
            min(len(self.all_argv), len(self.all_replies)) - 1
        ]
        if report is not None:
            Path(all_argv[all_argv.index("--report") + 1]).write_text(
                json.dumps(report), encoding="utf-8"
            )
        return BrokerExit(
            exit_code, "" if exit_code is not None else "no exit within 600 s"
        )


@dataclass
class RecordingSleep:
    all_seconds: list[float] = field(default_factory=list)

    def __call__(self, seconds: float) -> None:
        self.all_seconds.append(seconds)


@pytest.fixture(autouse=True)
def isolated_broker_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    home = tmp_path / "home"
    readings = tmp_path / "published-readings"
    home.mkdir()
    readings.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("PYTHONUSERBASE", site.getuserbase())
    monkeypatch.setenv("CLAUDE_USAGE_READINGS_DIR", str(readings))
    for each_variable in ALL_ACCOUNT_ROOT_VARIABLES:
        monkeypatch.delenv(each_variable, raising=False)
    return home


@pytest.fixture
def eval_root(tmp_path: Path) -> Path:
    root = tmp_path / "eval"
    root.mkdir()
    return build_eval_root(root)


def _run(
    root: Path,
    launcher: ScriptedLauncher,
    broker: ScriptedBroker,
    sleep: RecordingSleep,
    is_direct: bool = False,
    recollect_trial_id: str | None = None,
) -> int:
    run_directory = root.parent / "run"
    run_directory.mkdir(exist_ok=True)
    return run_trials.run_arms(
        eval_root=root,
        all_arm_names=["baseline"],
        trial_count=1,
        task_id="task-1" if recollect_trial_id else None,
        is_direct=is_direct,
        launcher_factory=lambda each_is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=7,
        lock_directory=run_directory,
        recollect_trial_id=recollect_trial_id,
        account_digest=None if is_direct else PINNED_DIGEST,
        meter_preflight=MeterPreflight(broker, sleep, lambda: NOW),
    )


def _log_entries(root: Path) -> list[dict[str, object]]:
    return [
        json.loads(each)
        for each in (root.parent / "run" / "run-log.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]


def _launcher() -> ScriptedLauncher:
    return ScriptedLauncher(
        [agreeing_stream(two_request_events())], broker_account=ACCOUNT_NAME
    )


def test_rate_limited_first_read_waits_for_the_broker_check_then_runs_the_trial(
    eval_root: Path,
) -> None:
    broker = ScriptedBroker([(3, _unread_report(300)), (0, _served_report())])
    sleep = RecordingSleep()
    launcher = _launcher()
    assert _run(eval_root, launcher, broker, sleep) == 0
    assert sleep.all_seconds == [305.0]
    assert len(launcher.all_requests) == 1
    first_argv = broker.all_argv[0]
    separator_position = first_argv.index("--")
    assert first_argv[2] == "run"
    assert first_argv[separator_position - 2 : separator_position] == [
        "--account-digest",
        PINNED_DIGEST,
    ]
    assert first_argv[separator_position + 1 :] == [sys.executable, "-c", ""]
    all_trial_entries = [
        each for each in _log_entries(eval_root) if each.get("kind") == "trial"
    ]
    assert [each["status"] for each in all_trial_entries] == ["written"]
    assert [
        each
        for each in _log_entries(eval_root)
        if each.get("kind") == "meter_preflight"
    ] == [
        {
            "kind": "meter_preflight",
            "account_digest": PINNED_DIGEST,
            "exit_code": 0,
            "reads": 2,
        }
    ]


def test_meter_that_stays_unread_stops_with_exit_5_before_any_trial(
    eval_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    broker = ScriptedBroker([(3, _unread_report(7200))])
    sleep = RecordingSleep()
    launcher = _launcher()
    assert _run(eval_root, launcher, broker, sleep) == RUNNER_NO_METER_READING_EXIT_CODE
    assert len(broker.all_argv) == METER_PREFLIGHT_READ_ATTEMPTS
    assert sleep.all_seconds == [METER_PREFLIGHT_MAX_DELAY_SECONDS] * (
        METER_PREFLIGHT_READ_ATTEMPTS - 1
    )
    assert launcher.all_requests == []
    assert (eval_root / "trials.jsonl").read_bytes() == b""
    assert not [each for each in _log_entries(eval_root) if each.get("kind") == "trial"]
    assert "rate-limited the meter read (HTTP 429)" in caplog.text
    assert "broker-wait" not in caplog.text


@pytest.mark.parametrize(
    ("event_type", "expected_label"),
    [
        ("ambiguous_account_digest", "broker-ambiguous-account-digest"),
        ("unknown_account_digest", "broker-unknown-account-digest"),
    ],
)
def test_refused_digest_stops_with_exit_5_and_names_its_cause(
    eval_root: Path,
    caplog: pytest.LogCaptureFixture,
    event_type: str,
    expected_label: str,
) -> None:
    report = {
        "product": "claude",
        "events": [{"type": event_type, "account_digest": PINNED_DIGEST}],
        "final_decision": None,
    }
    broker = ScriptedBroker([(6, report)])
    sleep = RecordingSleep()
    launcher = _launcher()
    assert _run(eval_root, launcher, broker, sleep) == RUNNER_NO_METER_READING_EXIT_CODE
    assert len(broker.all_argv) == 1 and sleep.all_seconds == []
    assert launcher.all_requests == []
    assert expected_label in caplog.text


@pytest.mark.parametrize(
    ("all_decision_fields", "all_expected_texts", "unexpected_text"),
    [
        (
            {
                "action": "wait",
                "wait_cause": "no_room",
                "reason": "no account has room (pinned-account spent); next reset at 2026-12-06T17:00:00+00:00",
                "resets_at": "2026-12-06T17:00:00+00:00",
            },
            (f"account {PINNED_DIGEST} has no room (wait_cause no_room)", "run again after 2026-12-06T17:00:00+00:00"),
            "outside the roster",
        ),
        (
            {
                "action": "wait",
                "wait_cause": "no_room",
                "reason": "no account has room (pinned-account spent); next check at 2026-12-06T13:00:00+00:00",
                "resets_at": "2026-12-06T13:00:00+00:00",
            },
            (f"account {PINNED_DIGEST} has no room (wait_cause no_room)", "run again after 2026-12-06T13:00:00+00:00"),
            "outside the roster",
        ),
        (
            {"action": "wait", "wait_cause": "outside_roster_spent"},
            ("an account outside the roster is spent (wait_cause outside_roster_spent)",),
            "run again after None",
        ),
    ],
)
def test_spent_quota_stops_with_exit_6_distinct_from_an_unread_meter(
    eval_root: Path,
    caplog: pytest.LogCaptureFixture,
    all_decision_fields: dict[str, object],
    all_expected_texts: tuple[str, ...],
    unexpected_text: str,
) -> None:
    broker = ScriptedBroker([(3, {"product": "claude", "events": [], "final_decision": all_decision_fields})])
    launcher = _launcher()
    assert _run(eval_root, launcher, broker, RecordingSleep()) == RUNNER_QUOTA_SPENT_EXIT_CODE
    assert len(broker.all_argv) == 1
    assert launcher.all_requests == []
    assert all(each_text in caplog.text for each_text in all_expected_texts)
    assert unexpected_text not in caplog.text


def test_unpinned_spent_quota_names_the_whole_roster(tmp_path: Path) -> None:
    report = {"product": "claude", "events": [], "final_decision": {"action": "wait", "wait_cause": "no_room"}}
    preflight = MeterPreflight(ScriptedBroker([(3, report)]), RecordingSleep(), lambda: NOW)
    with pytest.raises(MeterPreflightRunFatal) as refusal:
        require_meter_reading(preflight, tmp_path, None)
    assert refusal.value.exit_code == RUNNER_QUOTA_SPENT_EXIT_CODE
    assert refusal.value.message.startswith("no roster account has room (wait_cause no_room)")


def test_unknown_broker_exit_names_the_broker_and_its_stderr(tmp_path: Path) -> None:
    preflight = MeterPreflight(
        lambda all_argv: BrokerExit(2, "unrecognized arguments: --account-digest"), RecordingSleep(), lambda: NOW
    )
    with pytest.raises(MeterPreflightRunFatal) as refusal:
        require_meter_reading(preflight, tmp_path, PINNED_DIGEST)
    assert refusal.value.exit_code == RUNNER_NO_METER_READING_EXIT_CODE
    assert "account broker exited 2; broker stderr: unrecognized arguments: --account-digest" in refusal.value.message
    assert "session exited" not in refusal.value.message


def test_broker_that_never_finishes_stops_with_exit_5(eval_root: Path) -> None:
    launcher = _launcher()
    assert (
        _run(eval_root, launcher, ScriptedBroker([(None, None)]), RecordingSleep())
        == RUNNER_NO_METER_READING_EXIT_CODE
    )
    assert launcher.all_requests == []


def test_direct_run_skips_the_preflight(eval_root: Path) -> None:
    broker = ScriptedBroker([(3, _unread_report(300))])
    assert (
        _run(
            eval_root,
            ScriptedLauncher(
                [agreeing_stream(two_request_events())], broker_account=None
            ),
            broker,
            RecordingSleep(),
            is_direct=True,
        )
        == 0
    )
    assert broker.all_argv == []


def test_run_with_every_trial_present_skips_the_preflight(eval_root: Path) -> None:
    assert (
        _run(
            eval_root,
            _launcher(),
            ScriptedBroker([(0, _served_report())]),
            RecordingSleep(),
        )
        == 0
    )
    broker = ScriptedBroker([(3, _unread_report(300))])
    assert _run(eval_root, _launcher(), broker, RecordingSleep()) == 0
    assert broker.all_argv == []


def test_refused_preflight_under_recollect_keeps_the_committed_trial(
    eval_root: Path,
) -> None:
    assert (
        _run(
            eval_root,
            _launcher(),
            ScriptedBroker([(0, _served_report())]),
            RecordingSleep(),
        )
        == 0
    )
    committed_rows = (eval_root / "trials.jsonl").read_bytes()
    launcher = _launcher()
    broker = ScriptedBroker(
        [(6, {"product": "claude", "events": [{"type": "unknown_account_digest"}]})]
    )
    exit_code = _run(
        eval_root, launcher, broker, RecordingSleep(), recollect_trial_id="t1"
    )
    assert exit_code == RUNNER_NO_METER_READING_EXIT_CODE
    assert (eval_root / "trials.jsonl").read_bytes() == committed_rows
    assert launcher.all_requests == []


def test_recollect_of_a_trial_with_no_row_refuses_before_the_preflight(eval_root: Path) -> None:
    broker = ScriptedBroker([(0, _served_report())])
    assert _run(eval_root, _launcher(), broker, RecordingSleep(), recollect_trial_id="t1") == INVALID_INPUT_EXIT_CODE
    assert broker.all_argv == []


def test_recollect_with_a_carriage_return_in_the_run_log_refuses_before_the_preflight(eval_root: Path) -> None:
    assert _run(eval_root, _launcher(), ScriptedBroker([(0, _served_report())]), RecordingSleep()) == 0
    run_log_path = eval_root / "run_logs" / "claude-code" / "baseline.jsonl"
    run_log_path.write_bytes(run_log_path.read_bytes().replace(b"\n", b"\r\n"))
    broker = ScriptedBroker([(0, _served_report())])
    assert _run(eval_root, _launcher(), broker, RecordingSleep(), recollect_trial_id="t1") == INVALID_INPUT_EXIT_CODE
    assert broker.all_argv == []


def test_failed_preflight_child_is_named_apart_from_claude(tmp_path: Path) -> None:
    attempt = {"type": "attempt", "account": ACCOUNT_NAME, "status": "advisor_blocked", "exit_code": 1}
    report = {"product": "claude", "events": [{"type": "pick"}, attempt], "final_decision": {"action": "run"}}
    preflight = MeterPreflight(ScriptedBroker([(5, report)]), RecordingSleep(), lambda: NOW)
    with pytest.raises(MeterPreflightRunFatal) as refusal:
        require_meter_reading(preflight, tmp_path, PINNED_DIGEST)
    assert refusal.value.exit_code == RUNNER_NO_METER_READING_EXIT_CODE
    assert "preflight-child-failed: account broker exited 5; the no-op Python child failed" in refusal.value.message
    assert "claude exited" not in refusal.value.message


TIMED_OUT_FIELDS = {
    "resets_at": (NOW + timedelta(seconds=3600)).isoformat(),
    "meter_unread_details": [
        {"account": "pinned-account", "unread_reason": "timed out", "http_status": None, "retry_at": None, "signed_out": False}
    ],
    "retry_at": (NOW + timedelta(seconds=3600)).isoformat(),
}


@pytest.mark.parametrize(
    ("wait_index", "all_decision_fields", "expected_seconds"),
    [
        (0, {}, 60.0),
        (2, {}, 240.0),
        (0, _rate_limit_fields(300.0), 305.0),
        (1, _rate_limit_fields(30.0), 120.0),
        (0, _rate_limit_fields(7200.0), 1230.0),
        (5, {}, 1230.0),
        (0, TIMED_OUT_FIELDS, 60.0),
        (0, {"reason": RATE_LIMIT_REASON, "resets_at": (NOW + timedelta(seconds=300)).isoformat()}, 60.0),
    ],
    ids=["first", "third", "hold-300", "hold-30", "hold-capped", "backoff-capped", "timeout-no-hold", "reason-text-only"],
)
def test_wait_is_the_backoff_raised_to_a_rate_limit_hold_and_capped(
    wait_index: int, all_decision_fields: dict[str, object], expected_seconds: float
) -> None:
    assert wait_seconds(wait_index, all_decision_fields, NOW) == expected_seconds


def test_command_line_preflight_starts_the_broker_process_and_sleeps_on_the_wall_clock() -> (
    None
):
    preflight = live_meter_preflight()
    assert preflight.broker_process is run_broker_process
    assert preflight.sleep is time.sleep
    assert abs((preflight.clock() - datetime.now(timezone.utc)).total_seconds()) < 60


def _write_published_reading(readings_folder: Path, account_name: str) -> None:
    reading = {
        "read_at": datetime.now(timezone.utc).isoformat(),
        "accounts": [
            {
                "name": account_name,
                "meters": {"session_percent_left": 80.0, "weekly_percent_left": 70.0},
            }
        ],
    }
    (readings_folder / "meters-preflight.json").write_text(
        json.dumps(reading), encoding="utf-8"
    )


def _repository_broker_process(all_argv: list[str]) -> BrokerExit:
    return run_broker_process([all_argv[0], str(REPOSITORY_BROKER), *all_argv[2:]])


def test_repository_broker_reads_a_published_meter_and_the_preflight_passes(
    tmp_path: Path, isolated_broker_home: Path
) -> None:
    _write_published_reading(tmp_path / "published-readings", "main")
    run_directory = tmp_path / "run"
    run_directory.mkdir()
    preflight = MeterPreflight(
        _repository_broker_process, RecordingSleep(), lambda: datetime.now(timezone.utc)
    )
    assert require_meter_reading(preflight, run_directory, MAIN_ACCOUNT_DIGEST) == 1
    report = json.loads(
        (run_directory / "meter-preflight+read1.broker-report.json").read_text(
            encoding="utf-8"
        )
    )
    assert report["final_decision"]["action"] == "run"
    assert report["pinned_account_digest"] == MAIN_ACCOUNT_DIGEST
    state = json.loads(
        (isolated_broker_home / ".claude" / "account-broker" / "state.json").read_text(
            encoding="utf-8"
        )
    )
    assert [
        each["meters"]["weekly_percent_left"] for each in state["meters"].values()
    ] == [70.0]


def test_repository_broker_refuses_an_unknown_digest_and_the_preflight_names_it(
    tmp_path: Path,
) -> None:
    run_directory = tmp_path / "run"
    run_directory.mkdir()
    sleep = RecordingSleep()
    preflight = MeterPreflight(
        _repository_broker_process, sleep, lambda: datetime.now(timezone.utc)
    )
    with pytest.raises(MeterPreflightRunFatal) as refusal:
        require_meter_reading(
            preflight, run_directory, account_digest_of("no-such-account")
        )
    assert refusal.value.exit_code == RUNNER_NO_METER_READING_EXIT_CODE
    assert "broker-unknown-account-digest" in refusal.value.message
    assert sleep.all_seconds == []
