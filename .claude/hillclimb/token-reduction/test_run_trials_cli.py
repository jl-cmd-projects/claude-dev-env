"""Drive ``run_trials.py``'s command line in a child process with a scripted broker passed through ``main``'s test seam."""

from __future__ import annotations

import inspect
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

import run_trials
from trial_support.checkout import clean_checkout_commit
from trial_support.config.constants import (
    EVAL_ROOT,
    REPOSITORY_BROKER_SCRIPT,
    RUNNER_NO_METER_READING_EXIT_CODE,
    RUNNER_QUOTA_SPENT_EXIT_CODE,
    RUNNER_SIGN_IN_REJECTED_EXIT_CODE,
)
from trial_support.tests.git_checkout import commit_all
from trial_support.tests.scripted_streams import account_digest_of, build_eval_root

PINNED_DIGEST = "0123456789ab"
CHILD_TIMEOUT_SECONDS = 300
FAKE_BROKER_SOURCE = """import json, os, sys
from pathlib import Path
scenario = json.loads(Path(os.environ["CLI_TEST_SCENARIO"]).read_text(encoding="utf-8"))
call_log = Path(scenario["call_log"])
all_calls = call_log.read_text(encoding="utf-8").splitlines() if call_log.exists() else []
with call_log.open("a", encoding="utf-8", newline="\\n") as call_file:
    call_file.write(json.dumps(sys.argv[1:]) + "\\n")
all_replies = scenario["replies"]
reply = all_replies[min(len(all_calls), len(all_replies) - 1)]
report_path = Path(sys.argv[sys.argv.index("--report") + 1])
report_path.write_text(json.dumps(reply["report"]), encoding="utf-8")
sys.exit(reply["exit"])
"""
INSTALLED_BROKER_SOURCE = """import sys
from pathlib import Path
Path(__file__).with_name("installed-broker-ran").write_text("ran", encoding="utf-8")
sys.exit(0)
"""
CHILD_SOURCE = """import os, sys
from pathlib import Path
import run_trials
sleep_log = Path(os.environ["CLI_TEST_SLEEP_LOG"])
def record_sleep(seconds):
    with sleep_log.open("a", encoding="utf-8") as sleep_file:
        sleep_file.write(f"{seconds}\\n")
seam = {
    "eval_root": Path(os.environ["CLI_TEST_EVAL_ROOT"]),
    "sleep": record_sleep,
    "config_probe": lambda account_digest, is_direct: "0a1b2c3d4e5f",
}
if os.environ.get("CLI_TEST_BROKER"):
    seam["broker_script"] = Path(os.environ["CLI_TEST_BROKER"])
sys.exit(run_trials.main(**seam))
"""
ALL_ACCOUNT_ROOT_VARIABLES = (
    "CLAUDE_CONFIG_DIR",
    "LLM_SETTINGS_PROFILES_ROOT",
    "CLAUDE_CODE_REMOTE",
    "CODEX_HOME",
    "CODEX_ACCOUNT_PROFILES",
    "CODEX_PROFILES_ROOT",
    "CODEX_WEEKLY_FLOOR_DISABLED",
)
NO_ROOM = {
    "final_decision": {
        "action": "wait",
        "wait_cause": "no_room",
        "resets_at": "2026-12-07T00:00:00+00:00",
        "meter_unread_details": [],
        "retry_at": None,
    }
}
SERVED_PREFLIGHT = {
    "events": [
        {"type": "attempt", "account": "pinned", "status": "served", "exit_code": 0}
    ],
    "final_decision": {"action": "run"},
}


def _unread(
    http_status: int, signed_out: bool, retry_at: str | None
) -> dict[str, object]:
    detail = {
        "account": "pinned",
        "unread_reason": f"usage probe failed: HTTP Error {http_status}: x",
        "http_status": http_status,
        "retry_at": retry_at,
        "signed_out": signed_out,
    }
    return {
        "events": [{"type": "pick"}],
        "final_decision": {
            "action": "wait",
            "wait_cause": "meter_unread",
            "meter_unread_details": [detail],
            "retry_at": retry_at,
        },
    }


@dataclass
class CommandLine:
    tmp_path: Path
    eval_root: Path
    environment: dict[str, str]

    @property
    def all_calls(self) -> list[list[str]]:
        call_log = self.tmp_path / "calls.jsonl"
        if not call_log.exists():
            return []
        return [
            json.loads(each)
            for each in call_log.read_text(encoding="utf-8").splitlines()
        ]

    @property
    def all_sleeps(self) -> list[float]:
        sleep_log = self.tmp_path / "sleeps.txt"
        return (
            [float(each) for each in sleep_log.read_text(encoding="utf-8").split()]
            if sleep_log.exists()
            else []
        )

    def run_log(self) -> list[dict[str, object]]:
        (run_directory,) = sorted(
            (self.tmp_path / "temp").glob("token-reduction-run-*")
        )
        return [
            json.loads(each)
            for each in (run_directory / "run-log.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]

    def run(self, *all_arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-c", CHILD_SOURCE, *all_arguments],
            cwd=EVAL_ROOT,
            env=self.environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=CHILD_TIMEOUT_SECONDS,
            check=False,
        )

    def records_are_unchanged(self) -> bool:
        return (self.eval_root / "trials.jsonl").read_bytes() == b"" and not (
            self.eval_root / "usage_records"
        ).exists()


def _command_line(
    tmp_path: Path, all_replies: list[dict[str, object]] | None
) -> CommandLine:
    home = tmp_path / "home with spaces"
    temp_folder = tmp_path / "temp"
    readings = tmp_path / "readings"
    for each_folder in (
        home / ".claude" / "scripts",
        temp_folder,
        readings,
        tmp_path / "eval",
    ):
        each_folder.mkdir(parents=True)
    eval_root = build_eval_root(tmp_path / "eval")
    commit_all(eval_root)
    environment = {
        **os.environ,
        "HOME": str(home),
        "USERPROFILE": str(home),
        "TEMP": str(temp_folder),
        "TMP": str(temp_folder),
        "TMPDIR": str(temp_folder),
        "CLAUDE_USAGE_READINGS_DIR": str(readings),
        "CLI_TEST_EVAL_ROOT": str(eval_root),
        "CLI_TEST_SLEEP_LOG": str(tmp_path / "sleeps.txt"),
    }
    for each_variable in ALL_ACCOUNT_ROOT_VARIABLES:
        environment.pop(each_variable, None)
    environment.pop("CLI_TEST_BROKER", None)
    if all_replies is not None:
        broker_script = tmp_path / "fake broker" / "account_broker.py"
        broker_script.parent.mkdir()
        broker_script.write_text(FAKE_BROKER_SOURCE, encoding="utf-8")
        scenario = tmp_path / "scenario.json"
        scenario.write_text(
            json.dumps(
                {"call_log": str(tmp_path / "calls.jsonl"), "replies": all_replies}
            ),
            encoding="utf-8",
        )
        environment["CLI_TEST_BROKER"] = str(broker_script)
        environment["CLI_TEST_SCENARIO"] = str(scenario)
    return CommandLine(tmp_path, eval_root, environment)


def test_pinned_quota_refusal_at_the_preflight_exits_6(tmp_path: Path) -> None:
    command_line = _command_line(tmp_path, [{"exit": 3, "report": NO_ROOM}])
    completed = command_line.run(
        "--arm", "baseline", "--trials", "3", "--account-digest", PINNED_DIGEST
    )
    assert completed.returncode == RUNNER_QUOTA_SPENT_EXIT_CODE, (
        completed.stdout + completed.stderr
    )
    (call,) = command_line.all_calls
    assert call[call.index("--account-digest") + 1] == PINNED_DIGEST
    assert call[call.index("--") + 2 :] == ["-c", ""]
    assert "run again after 2026-12-07T00:00:00+00:00" in completed.stdout
    assert [each["kind"] for each in command_line.run_log()][-1] == "meter_preflight"
    assert command_line.records_are_unchanged()


def test_malformed_wait_cause_at_the_preflight_exits_5(tmp_path: Path) -> None:
    command_line = _command_line(
        tmp_path,
        [{"exit": 3, "report": {"final_decision": {"wait_cause": ["no_room"]}}}],
    )
    completed = command_line.run(
        "--arm", "baseline", "--trials", "3", "--account-digest", PINNED_DIGEST
    )
    assert completed.returncode == RUNNER_NO_METER_READING_EXIT_CODE, (
        completed.stdout + completed.stderr
    )
    assert "Traceback" not in completed.stderr


def test_unpinned_brokered_run_runs_the_preflight_without_a_pin(tmp_path: Path) -> None:
    command_line = _command_line(tmp_path, [{"exit": 3, "report": NO_ROOM}])
    completed = command_line.run("--arm", "baseline", "--trials", "3")
    assert completed.returncode == RUNNER_QUOTA_SPENT_EXIT_CODE, (
        completed.stdout + completed.stderr
    )
    assert "--account-digest" not in command_line.all_calls[0]
    assert "no roster account has room" in completed.stdout


def test_rate_limited_launch_waits_launches_the_same_trial_again_then_a_refused_sign_in_stops_with_exit_7(
    tmp_path: Path,
) -> None:
    command_line = _command_line(
        tmp_path,
        [
            {"exit": 0, "report": SERVED_PREFLIGHT},
            {"exit": 3, "report": _unread(429, False, "2000-01-01T00:00:00+00:00")},
            {"exit": 3, "report": _unread(403, True, None)},
        ],
    )
    completed = command_line.run(
        "--arm", "baseline", "--trials", "3", "--account-digest", PINNED_DIGEST
    )
    assert completed.returncode == RUNNER_SIGN_IN_REJECTED_EXIT_CODE, (
        completed.stdout + completed.stderr
    )
    all_calls = command_line.all_calls
    assert len(all_calls) == 3
    assert (
        all_calls[1][all_calls[1].index("--report") + 1]
        == all_calls[2][all_calls[2].index("--report") + 1]
    )
    assert all_calls[1][all_calls[1].index("--") + 1 :][:2] == ["claude", "-p"]
    assert command_line.all_sleeps == [60.0]
    all_entries = command_line.run_log()
    assert [
        each["kind"]
        for each in all_entries
        if each["kind"] in ("trial", "broker_refusal")
    ] == [
        "broker_refusal",
        "broker_refusal",
    ]
    assert (
        "broker-sign-in-refused" in completed.stdout
        and "3 scheduled trials not launched" in completed.stdout
    )
    assert command_line.records_are_unchanged()


def test_default_broker_is_the_checkout_broker_and_never_the_installed_copy(
    tmp_path: Path,
) -> None:
    command_line = _command_line(tmp_path, None)
    installed_broker = (
        Path(command_line.environment["HOME"])
        / ".claude"
        / "scripts"
        / "account_broker.py"
    )
    installed_broker.write_text(INSTALLED_BROKER_SOURCE, encoding="utf-8")
    completed = command_line.run(
        "--arm",
        "baseline",
        "--trials",
        "1",
        "--account-digest",
        account_digest_of("no-such-account"),
    )
    assert completed.returncode == RUNNER_NO_METER_READING_EXIT_CODE, (
        completed.stdout + completed.stderr
    )
    assert "broker-unknown-account-digest" in completed.stdout
    assert not installed_broker.with_name("installed-broker-ran").exists()
    assert command_line.records_are_unchanged()


@pytest.mark.parametrize(
    ("seam_name", "expected_default"),
    [
        ("eval_root", EVAL_ROOT),
        ("broker_script", REPOSITORY_BROKER_SCRIPT),
        ("sleep", time.sleep),
        ("checkout", clean_checkout_commit),
    ],
)
def test_main_seams_default_to_what_the_command_line_runs(seam_name: str, expected_default: object) -> None:
    assert inspect.signature(run_trials.main).parameters[seam_name].default == expected_default


def test_a_checkout_differing_from_head_in_a_run_input_exits_2_before_the_broker_runs(tmp_path: Path) -> None:
    command_line = _command_line(tmp_path, [{"exit": 3, "report": NO_ROOM}])
    arms_path = command_line.eval_root / "arms.json"
    arms_path.write_bytes(arms_path.read_bytes() + b"\n")
    completed = command_line.run("--arm", "baseline", "--trials", "1", "--account-digest", PINNED_DIGEST)
    assert completed.returncode == 2, completed.stdout + completed.stderr
    assert "the checkout differs from HEAD" in completed.stdout and "arms.json" in completed.stdout
    assert command_line.all_calls == []
    assert command_line.records_are_unchanged()
