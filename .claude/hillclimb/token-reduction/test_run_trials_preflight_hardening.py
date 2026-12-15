"""Hold the meter preflight to its exit contract on malformed reports, rejected sign-ins, held pipes and orphan records."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import run_trials
from trial_support import meter_preflight
from trial_support.broker_refusal import unread_details, wait_seconds
from trial_support.config.broker_source_constants import ALL_BROKER_DIGEST_PATHS
from trial_support.config.constants import (
    PACKAGE_ROOT,
    REPOSITORY_BROKER_SCRIPT,
    RUNNER_NO_METER_READING_EXIT_CODE,
    RUNNER_QUOTA_SPENT_EXIT_CODE,
    RUNNER_SIGN_IN_REJECTED_EXIT_CODE,
)
from trial_support.launcher import LaunchRequest, launch_argv, meter_preflight_argv
from trial_support.meter_preflight import (
    BrokerExit,
    MeterPreflight,
    run_broker_process,
)
from trial_support.provenance import broker_digest, read_broker_report
from trial_support.tests.scripted_streams import (
    BASELINE_MODEL,
    ScriptedLauncher,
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
DEEP_REPORT_BYTES = b"[" * 200000 + b"]" * 200000
RATE_LIMIT_INSIDE_A_500 = "no account meter could be read (pinned-account (HTTP Error 500: upstream said HTTP Error 429 earlier))"
RATE_LIMIT_TEXT_INSIDE_A_500_DETAIL = {
    "account": ACCOUNT_NAME,
    "unread_reason": "usage probe failed: HTTP Error 500: upstream said HTTP Error 429 earlier",
    "http_status": 500,
    "retry_at": (NOW + timedelta(seconds=3600)).isoformat(),
    "signed_out": False,
}
GRANDCHILD_SOURCE = """import subprocess, sys, time
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"], stdout=sys.stdout, stderr=sys.stderr)
sys.stderr.write("broker said this\\n")
sys.stderr.flush()
time.sleep(float(sys.argv[1]))
sys.exit(3)
"""
BROKER_CLOSURE_SOURCE = """import os, sys
from pathlib import Path
package_root = os.path.normcase(os.path.abspath(sys.argv[1]))
sys.path.insert(0, os.path.join(sys.argv[1], "scripts"))
import account_broker
import claude_chain_usage
try:
    claude_chain_usage.probe_account_meters(Path(sys.argv[2]) / "no-credentials.json")
except Exception:
    pass
for each_module in list(sys.modules.values()):
    module_path = getattr(each_module, "__file__", None)
    if module_path and os.path.normcase(os.path.abspath(module_path)).startswith(package_root + os.sep):
        print(os.path.relpath(os.path.abspath(module_path), sys.argv[1]).replace(os.sep, "/"))
"""


def _unread_detail(
    account: str, http_status: int | None, signed_out: bool, retry_seconds: float | None = None
) -> dict[str, object]:
    return {
        "account": account,
        "unread_reason": f"usage probe failed: HTTP Error {http_status}: x" if http_status else "timed out",
        "http_status": http_status,
        "retry_at": None if retry_seconds is None else (NOW + timedelta(seconds=retry_seconds)).isoformat(),
        "signed_out": signed_out,
    }


def _unread_report(
    reason: str,
    next_check_seconds: float = 3600.0,
    all_details: list[object] | None = None,
) -> dict[str, object]:
    all_entries = [] if all_details is None else all_details
    all_retry_texts = sorted(
        each["retry_at"] for each in all_entries if isinstance(each, dict) and isinstance(each.get("retry_at"), str)
    )
    return {
        "product": "claude",
        "events": [{"type": "pick"}],
        "final_decision": {
            "action": "wait",
            "wait_cause": "meter_unread",
            "reason": reason,
            "resets_at": (NOW + timedelta(seconds=next_check_seconds)).isoformat(),
            "meter_unread": [each.get("account") for each in all_entries if isinstance(each, dict)],
            "meter_unread_details": all_entries,
            "retry_at": all_retry_texts[0] if all_retry_texts else None,
        },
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
        "final_decision": {"action": "run"},
    }


@dataclass
class ScriptedBroker:
    """Stand in for the broker process: write each scripted report bytes where the argv names it."""

    all_replies: list[tuple[int, dict[str, object] | bytes]]
    all_argv: list[list[str]] = field(default_factory=list)

    def __call__(self, all_argv: list[str]) -> BrokerExit:
        self.all_argv.append(all_argv)
        exit_code, report = self.all_replies[
            min(len(self.all_argv), len(self.all_replies)) - 1
        ]
        report_bytes = (
            report if isinstance(report, bytes) else json.dumps(report).encode("utf-8")
        )
        Path(all_argv[all_argv.index("--report") + 1]).write_bytes(report_bytes)
        return BrokerExit(exit_code, "")


@dataclass
class RecordingSleep:
    all_seconds: list[float] = field(default_factory=list)

    def __call__(self, seconds: float) -> None:
        self.all_seconds.append(seconds)


@pytest.fixture(autouse=True)
def isolated_broker_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    home = tmp_path / "home"
    readings = tmp_path / "published-readings"
    home.mkdir()
    readings.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("CLAUDE_USAGE_READINGS_DIR", str(readings))


@pytest.fixture
def eval_root(tmp_path: Path) -> Path:
    root = tmp_path / "eval"
    root.mkdir()
    return build_eval_root(root)


def _snapshot(root: Path) -> dict[str, bytes]:
    return {
        each.relative_to(root).as_posix(): each.read_bytes()
        for each in sorted(root.rglob("*"))
        if each.is_file()
    }


def _run(
    root: Path,
    launcher: ScriptedLauncher,
    broker: ScriptedBroker,
    sleep: RecordingSleep,
) -> int:
    run_directory = root.parent / "run"
    run_directory.mkdir(exist_ok=True)
    return run_trials.run_arms(
        eval_root=root,
        all_arm_names=["baseline"],
        trial_count=1,
        task_id=None,
        is_direct=False,
        launcher_factory=lambda each_is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=7,
        lock_directory=run_directory,
        account_digest=PINNED_DIGEST,
        meter_preflight=MeterPreflight(broker, sleep, lambda: NOW),
    )


def _launcher() -> ScriptedLauncher:
    return ScriptedLauncher(
        [agreeing_stream(two_request_events())], broker_account=ACCOUNT_NAME
    )


@pytest.mark.parametrize(
    "report",
    [
        {"final_decision": {"wait_cause": ["meter_unread"]}},
        {"final_decision": {"wait_cause": {"meter_unread": 1}}},
        {
            "final_decision": {
                "wait_cause": ["no_room"],
                "reason": ["HTTP Error 429"],
                "resets_at": 7,
            }
        },
        {"final_decision": ["meter_unread"]},
        DEEP_REPORT_BYTES,
    ],
    ids=[
        "wait-cause-list",
        "wait-cause-dict",
        "every-field-wrong-type",
        "decision-list",
        "deeply-nested",
    ],
)
def test_malformed_report_stops_with_runner_exit_5_and_changes_no_record(
    eval_root: Path, report: dict[str, object] | bytes
) -> None:
    launcher = _launcher()
    broker = ScriptedBroker([(3, report)])
    before = _snapshot(eval_root)
    assert (
        _run(eval_root, launcher, broker, RecordingSleep())
        == RUNNER_NO_METER_READING_EXIT_CODE
    )
    assert len(broker.all_argv) == 1
    assert launcher.all_requests == []
    assert _snapshot(eval_root) == before


@pytest.mark.parametrize(
    ("exit_code", "report", "expected_label"),
    [
        (3, {"final_decision": {"wait_cause": ["no_room"]}}, "broker-wait"),
        (3, {"final_decision": {"wait_cause": {"no_room": 1}}}, "broker-wait"),
        (
            6,
            {"events": [{"type": ["unknown_account_digest"]}]},
            "broker-account-digest-refused",
        ),
        (
            6,
            {
                "events": [
                    {"type": {"ambiguous_account_digest": 1}},
                    {"type": "unknown_account_digest"},
                ]
            },
            "broker-unknown-account-digest",
        ),
    ],
)
def test_trial_label_reads_a_malformed_report_value_as_absent(
    exit_code: int, report: dict[str, object], expected_label: str
) -> None:
    assert broker_exit_label(exit_code, report)[0] == expected_label


def test_deeply_nested_report_reads_as_empty(tmp_path: Path) -> None:
    report_path = tmp_path / "deep.broker-report.json"
    report_path.write_bytes(DEEP_REPORT_BYTES)
    assert read_broker_report(report_path) == {}


@pytest.mark.parametrize(
    ("all_details", "expected"),
    [
        ([_unread_detail("a", 429, False, 300.0)], [(429, NOW + timedelta(seconds=300), False)]),
        ([_unread_detail("a", 401, True)], [(401, None, True)]),
        ([RATE_LIMIT_TEXT_INSIDE_A_500_DETAIL], [(500, NOW + timedelta(seconds=3600), False)]),
        ([7, "x", None], [(None, None, False)] * 3),
        (
            [{"http_status": "429", "retry_at": 1800, "signed_out": "true"}, {"http_status": True, "signed_out": 1}],
            [(None, None, False), (None, None, False)],
        ),
        ([{"retry_at": "not a time"}], [(None, None, False)]),
        ("not a list", []),
    ],
    ids=["rate-limited", "signed-out", "429-text-in-a-500", "not-objects", "wrong-types", "bad-time", "not-a-list"],
)
def test_unread_details_read_each_wrong_type_as_absent(
    all_details: object, expected: list[tuple[int | None, datetime | None, bool]]
) -> None:
    assert [
        (each.http_status, each.retry_at, each.is_signed_out)
        for each in unread_details({"meter_unread_details": all_details})
    ] == expected


def test_rate_limit_text_inside_another_status_keeps_the_plain_backoff(
    eval_root: Path,
) -> None:
    broker = ScriptedBroker(
        [
            (3, _unread_report(RATE_LIMIT_INSIDE_A_500, all_details=[RATE_LIMIT_TEXT_INSIDE_A_500_DETAIL])),
            (0, _served_report()),
        ]
    )
    sleep = RecordingSleep()
    assert _run(eval_root, _launcher(), broker, sleep) == 0
    assert sleep.all_seconds == [60.0]


def test_reason_text_alone_never_names_a_rate_limit_or_a_sign_in() -> None:
    all_decision_fields = _unread_report(
        "no account meter could be read (a (HTTP Error 429: Too Many Requests), b (HTTP Error 401: x))", 300.0
    )["final_decision"]
    assert wait_seconds(0, all_decision_fields, NOW) == 60.0
    assert broker_exit_label(3, {"final_decision": all_decision_fields})[0] == "broker-wait-meter-unread"


@pytest.mark.parametrize(
    "all_details",
    [
        [_unread_detail(ACCOUNT_NAME, 401, True)],
        [_unread_detail(ACCOUNT_NAME, 403, True)],
        [_unread_detail(ACCOUNT_NAME, None, True)],
    ],
    ids=["http-401", "http-403", "no-token"],
)
@pytest.mark.parametrize("broker_exit_code", [3, 4])
def test_rejected_sign_in_stops_at_once_with_runner_exit_7(
    eval_root: Path, caplog: pytest.LogCaptureFixture, all_details: list[object], broker_exit_code: int
) -> None:
    launcher = _launcher()
    broker = ScriptedBroker(
        [(broker_exit_code, _unread_report(f"no account meter could be read ({ACCOUNT_NAME} (x))", all_details=all_details))]
    )
    sleep = RecordingSleep()
    before = _snapshot(eval_root)
    assert _run(eval_root, launcher, broker, sleep) == RUNNER_SIGN_IN_REJECTED_EXIT_CODE
    assert len(broker.all_argv) == 1 and sleep.all_seconds == []
    assert launcher.all_requests == []
    assert _snapshot(eval_root) == before
    assert "signed out" in caplog.text and "sign the account in again" in caplog.text
    assert "the meter went unread" not in caplog.text


def test_one_rejected_and_one_rate_limited_account_still_waits(eval_root: Path) -> None:
    reason = "no account meter could be read (a (HTTP Error 401: Unauthorized), b (HTTP Error 429: Too Many Requests))"
    all_details = [_unread_detail("a", 401, True), _unread_detail("b", 429, False, 300.0)]
    broker = ScriptedBroker([(3, _unread_report(reason, 3600.0, all_details)), (0, _served_report())])
    sleep = RecordingSleep()
    assert _run(eval_root, _launcher(), broker, sleep) == 0
    assert sleep.all_seconds == [305.0]


def test_refusal_keeps_an_orphan_records_file(eval_root: Path) -> None:
    orphan = (
        eval_root / "usage_records" / "claude-code" / "baseline" / "task-1" / "t1.jsonl"
    )
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b'{"orphan": true}\n')
    broker = ScriptedBroker([(3, {"final_decision": {"wait_cause": "no_room"}})])
    before = _snapshot(eval_root)
    assert (
        _run(eval_root, _launcher(), broker, RecordingSleep())
        == RUNNER_QUOTA_SPENT_EXIT_CODE
    )
    assert _snapshot(eval_root) == before


def test_passed_preflight_then_removes_the_orphan_records_file(eval_root: Path) -> None:
    orphan = (
        eval_root / "usage_records" / "claude-code" / "baseline" / "task-1" / "t9.jsonl"
    )
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b'{"orphan": true}\n')
    assert (
        _run(
            eval_root,
            _launcher(),
            ScriptedBroker([(0, _served_report())]),
            RecordingSleep(),
        )
        == 0
    )
    assert not orphan.exists()


def _script(tmp_path: Path) -> Path:
    script_path = tmp_path / "broker_with_grandchild.py"
    script_path.write_text(GRANDCHILD_SOURCE, encoding="utf-8")
    return script_path


def test_broker_timeout_returns_within_its_bound_while_a_grandchild_holds_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(meter_preflight, "METER_PREFLIGHT_TIMEOUT_SECONDS", 2)
    started = time.monotonic()
    broker_exit = run_broker_process([sys.executable, str(_script(tmp_path)), "60"])
    assert (
        broker_exit.exit_code is None and "no exit within 2 s" in broker_exit.error_text
    )
    assert time.monotonic() - started < 8


def test_broker_exit_returns_at_once_while_a_grandchild_holds_stderr(
    tmp_path: Path,
) -> None:
    started = time.monotonic()
    broker_exit = run_broker_process([sys.executable, str(_script(tmp_path)), "0"])
    assert broker_exit == BrokerExit(3, "broker said this")
    assert time.monotonic() - started < 8


def test_runner_exit_codes_are_named_apart_from_the_broker_codes() -> None:
    assert (
        RUNNER_NO_METER_READING_EXIT_CODE,
        RUNNER_QUOTA_SPENT_EXIT_CODE,
        RUNNER_SIGN_IN_REJECTED_EXIT_CODE,
    ) == (5, 6, 7)
    module_text = " ".join((run_trials.__doc__ or "").split())
    assert "broker exit 6 is an unknown or ambiguous digest" in module_text.replace(
        "``", ""
    )
    assert "runner exit 6 is spent quota" in module_text.replace("``", "")


def test_brokered_launch_and_preflight_run_the_checkout_broker(tmp_path: Path) -> None:
    request = LaunchRequest(
        workspace=tmp_path,
        prompt="p",
        model=BASELINE_MODEL,
        reasoning_effort="high",
        extra_cli_arguments=(),
        setting_sources=None,
        max_turns=60,
        stream_path=tmp_path / "s.jsonl",
        report_path=tmp_path / "r.json",
        timeout_seconds=1800,
        account_digest=PINNED_DIGEST,
    )
    for each_argv in (
        launch_argv(request, False, None),
        meter_preflight_argv(tmp_path / "r.json", PINNED_DIGEST),
    ):
        assert each_argv[:2] == [sys.executable, str(REPOSITORY_BROKER_SCRIPT)]
    assert REPOSITORY_BROKER_SCRIPT.is_file()
    assert REPOSITORY_BROKER_SCRIPT == PACKAGE_ROOT / "scripts" / "account_broker.py"


def _broker_loaded_paths(tmp_path: Path) -> list[str]:
    completed = subprocess.run(
        [sys.executable, "-c", BROKER_CLOSURE_SOURCE, str(PACKAGE_ROOT), str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    return sorted(set(completed.stdout.split()))


def test_broker_digest_lists_every_file_the_broker_loads_for_a_claude_meter_read(tmp_path: Path) -> None:
    all_loaded = _broker_loaded_paths(tmp_path)
    assert ".agents/skills/usage-pause/scripts/resolve_usage_window.py" in all_loaded
    assert [each for each in all_loaded if each not in ALL_BROKER_DIGEST_PATHS] == []
    assert sorted(ALL_BROKER_DIGEST_PATHS) == all_loaded
    assert len(broker_digest()) == 12 and broker_digest() == broker_digest()


@pytest.mark.parametrize(
    "relative_path",
    [
        ".agents/skills/usage-pause/scripts/resolve_usage_window.py",
        ".agents/skills/usage-pause/scripts/usage_pause_constants/__init__.py",
        ".agents/skills/usage-pause/scripts/usage_pause_constants/resolve_usage_window_constants.py",
        "scripts/account_broker.py",
    ],
)
def test_broker_digest_changes_when_a_loaded_file_changes(tmp_path: Path, relative_path: str) -> None:
    package_copy = tmp_path / "claude-dev-env"
    for each_relative in ALL_BROKER_DIGEST_PATHS:
        each_target = package_copy / each_relative
        each_target.parent.mkdir(parents=True, exist_ok=True)
        each_target.write_bytes((PACKAGE_ROOT / each_relative).read_bytes())
    assert broker_digest(package_copy) == broker_digest()
    changed = package_copy / relative_path
    changed.write_bytes(changed.read_bytes() + b"\n")
    assert broker_digest(package_copy) != broker_digest()
