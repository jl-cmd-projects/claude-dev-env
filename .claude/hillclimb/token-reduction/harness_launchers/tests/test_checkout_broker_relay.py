"""Drive the checkout's account broker through the relay with a fake ``codex`` child.

The broker is ``packages/claude-dev-env/scripts/account_broker.py`` from this
checkout, started as its own process. Only its Codex roster and meter reads are
synthetic. The launcher, the relay, the broker's choice of account, its Codex
home per attempt, its held stdout, its report and its exit code all run as in a
brokered trial. The broker prints the held stdout again through its own text
stream, so on Windows the stream file ends its lines with CRLF while the live
file keeps the bytes ``codex`` printed.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

from harness_launchers.config.constants import REPOSITORY_BROKER_SCRIPT
from harness_launchers.launch import TrialLaunch, launch_trial
from harness_launchers.relay import home_record_path
from harness_launchers.tests.fake_runs import (
    CODEX_ROLLOUT_FIXTURE,
    CODEX_STREAM_FIXTURE,
    FAKE_WORDS,
    FIXTURE_FOLDER,
    FIXTURE_THREAD,
    codex_suite,
    launch_request,
    write_spec,
)

CHECKOUT_BROKER_WORDS = (sys.executable, str(FIXTURE_FOLDER / "checkout_broker.py"))
ALL_ACCOUNT_NAMES = ("synthetic-alpha", "synthetic-beta")
ALL_ISOLATED_VARIABLES = (
    "CODEX_ACCOUNT_PROFILES",
    "CODEX_PROFILES_ROOT",
    "CODEX_HOME",
    "CLAUDE_CONFIG_DIR",
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDECODE",
)


def _digest(account_name: str) -> str:
    return hashlib.sha256(account_name.encode("utf-8")).hexdigest()[:12]


def _account_home(tmp_path: Path, account_name: str) -> Path:
    return (tmp_path / "profiles" / account_name).resolve()


def _isolate_broker(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, all_roster: tuple[str, ...]) -> None:
    user_home = tmp_path / "user-home"
    readings = tmp_path / "readings"
    user_home.mkdir()
    readings.mkdir()
    for each_variable in ALL_ISOLATED_VARIABLES:
        monkeypatch.delenv(each_variable, raising=False)
    monkeypatch.setenv("HOME", str(user_home))
    monkeypatch.setenv("USERPROFILE", str(user_home))
    monkeypatch.setenv("CLAUDE_USAGE_READINGS_DIR", str(readings))
    broker_spec = tmp_path / "broker-spec.json"
    broker_spec.write_text(
        json.dumps(
            {
                "broker_directory": str(REPOSITORY_BROKER_SCRIPT.parent),
                "accounts": [
                    {"name": each_name, "home": str(_account_home(tmp_path, each_name))}
                    for each_name in all_roster
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("CHECKOUT_BROKER_SPEC", str(broker_spec))


def _launch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    rollout_account: str,
    pin: str | None,
    exit_code: int = 0,
    all_roster: tuple[str, ...] = ALL_ACCOUNT_NAMES,
) -> TrialLaunch:
    _isolate_broker(monkeypatch, tmp_path, all_roster)
    write_spec(
        monkeypatch,
        tmp_path,
        stdout_source=str(CODEX_STREAM_FIXTURE),
        rollout_source=str(CODEX_ROLLOUT_FIXTURE),
        rollout_directory=str(_account_home(tmp_path, rollout_account) / "sessions" / "2026" / "12" / "06"),
        rollout_name=f"rollout-2026-12-06T00-00-00-{FIXTURE_THREAD}.jsonl",
        last_message="ANSWER: 7",
        exit_code=exit_code,
    )
    request = launch_request(codex_suite("broker"), tmp_path, pin=pin)
    return launch_trial(request, FAKE_WORDS, CHECKOUT_BROKER_WORDS)


def _report(tmp_path: Path) -> dict[str, object]:
    report_path = tmp_path / "run" / "baseline+count-limit-failures+t1.broker-report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert isinstance(report, dict)
    return report


def _live_path(tmp_path: Path) -> Path:
    return tmp_path / "run" / "baseline+count-limit-failures+t1.live.jsonl"


@pytest.mark.parametrize("pinned_account", ALL_ACCOUNT_NAMES)
def should_run_a_pinned_trial_on_the_pinned_account_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, pinned_account: str
) -> None:
    launch = _launch(monkeypatch, tmp_path, pinned_account, _digest(pinned_account))
    assert (launch.label, launch.exit_code, launch.detail) == ("ok", 0, "")
    assert launch.account_digest == _digest(pinned_account)
    assert launch.final_message == "ANSWER: 7"
    assert launch.stream_path.read_bytes().splitlines() == CODEX_STREAM_FIXTURE.read_bytes().splitlines()
    assert _live_path(tmp_path).read_bytes() == CODEX_STREAM_FIXTURE.read_bytes()
    pinned_home = _account_home(tmp_path, pinned_account)
    assert Path(home_record_path(_live_path(tmp_path)).read_text(encoding="utf-8")).resolve() == pinned_home
    assert launch.telemetry_path is not None
    assert launch.telemetry_path.resolve().is_relative_to(pinned_home)
    assert _report(tmp_path)["child_exit_code"] == 0


def should_record_the_account_the_broker_chose_for_an_unpinned_trial(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    only_account = ALL_ACCOUNT_NAMES[1]
    launch = _launch(monkeypatch, tmp_path, only_account, None, all_roster=(only_account,))
    assert (launch.label, launch.account_digest) == ("ok", _digest(only_account))
    chosen_home = Path(home_record_path(_live_path(tmp_path)).read_text(encoding="utf-8")).resolve()
    assert chosen_home == _account_home(tmp_path, only_account)


def should_label_a_codex_child_that_exits_non_zero_after_it_ran(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    launch = _launch(monkeypatch, tmp_path, ALL_ACCOUNT_NAMES[0], _digest(ALL_ACCOUNT_NAMES[0]), exit_code=3)
    assert (launch.label, launch.exit_code) == ("codex-command-failed", 5)
    assert _report(tmp_path)["child_exit_code"] == 3


def should_label_a_pin_the_broker_does_not_know(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    launch = _launch(monkeypatch, tmp_path, ALL_ACCOUNT_NAMES[0], _digest("synthetic-unknown"))
    assert (launch.label, launch.exit_code) == ("broker-unknown-account-digest", 6)
    assert not _live_path(tmp_path).exists()
