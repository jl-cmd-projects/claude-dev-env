"""Check one launched trial end to end against fake harness and broker processes with recorded streams."""

from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path

import pytest

from harness_launchers.launch import is_brokered, launch_trial, launch_words
from harness_launchers.tests.fake_runs import (
    ANTIGRAVITY_STREAM_FIXTURE,
    CODEX_STREAM_FIXTURE,
    FAKE_WORDS,
    SYNTHETIC_SIGNED_IN_ACCOUNT,
    agy_log_text,
    antigravity_suite,
    chatgpt_suite,
    codex_home_spec,
    codex_suite,
    launch_request,
    with_caps,
    write_spec,
)


def _broker_report(home: Path, account_name: str) -> dict[str, object]:
    return {
        "product": "codex",
        "final_decision": {"action": "run", "home": str(home), "wait_cause": None},
        "events": [{"type": "attempt", "account": account_name, "status": "completed"}],
    }


def should_route_only_a_brokered_codex_suite_through_the_broker() -> None:
    assert is_brokered(codex_suite("broker"))
    assert not is_brokered(codex_suite("direct"))
    assert is_brokered(chatgpt_suite())
    assert not is_brokered(antigravity_suite())


def should_name_the_trial_files_after_arm_task_and_trial(tmp_path: Path) -> None:
    request = launch_request(codex_suite("broker"), tmp_path, pin="0d6e4079e367")
    all_words = launch_words(request, ("codex",), ("py", "broker.py"))
    assert all_words[:7] == [
        "py",
        "broker.py",
        "run",
        "--product",
        "codex",
        "--report",
        str(tmp_path / "run" / "baseline+count-limit-failures+t1.broker-report.json"),
    ]
    assert (
        str(tmp_path / "run" / "baseline+count-limit-failures+t1.last-message.txt")
        in all_words
    )
    live_position = all_words.index(str(tmp_path / "run" / "baseline+count-limit-failures+t1.live.jsonl"))
    assert all_words[live_position + 1 : live_position + 4] == ["--freeze-codex-marketplaces", "codex", "exec"]


def should_return_the_rollout_and_final_message_of_a_direct_codex_trial(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    spec = codex_home_spec(tmp_path)
    record_path = write_spec(monkeypatch, tmp_path, **spec)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    request = launch_request(
        codex_suite("direct"), tmp_path, arm_name="request-compression"
    )
    launch = launch_trial(request, FAKE_WORDS)
    assert (launch.label, launch.exit_code, launch.turn_count) == ("ok", 0, 3)
    assert launch.telemetry_path == Path(str(spec["rollout_directory"])) / str(
        spec["rollout_name"]
    )
    assert launch.final_message == "ANSWER: 7"
    assert launch.account_digest == "direct"
    assert launch.stream_path.read_bytes() == CODEX_STREAM_FIXTURE.read_bytes()
    recorded = json.loads(record_path.read_text(encoding="utf-8"))
    assert recorded["stdin"].startswith("Use as few model requests")
    assert recorded["stdin"].endswith("Count them.")
    assert launch.codex_home == tmp_path / "codex-home"
    assert launch.refusal is None


def should_label_a_codex_trial_without_a_rollout_no_telemetry(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    write_spec(monkeypatch, tmp_path, stdout_source=str(CODEX_STREAM_FIXTURE))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "empty-home"))
    launch = launch_trial(launch_request(codex_suite("direct"), tmp_path), FAKE_WORDS)
    assert launch.label == "no-telemetry"
    assert launch.telemetry_path is None


def should_read_the_brokered_home_and_account(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    spec = codex_home_spec(tmp_path)
    write_spec(
        monkeypatch,
        tmp_path,
        **spec,
        report=_broker_report(tmp_path / "codex-home", "synthetic-account"),
        broker_exit_code=0,
    )
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "elsewhere"))
    request = launch_request(codex_suite("broker"), tmp_path)
    launch = launch_trial(request, ("codex",), FAKE_WORDS)
    assert (launch.label, launch.final_message) == ("ok", "ANSWER: 7")
    assert launch.telemetry_path is not None
    assert launch.telemetry_path.is_relative_to(tmp_path / "codex-home")
    assert (
        launch.account_digest == hashlib.sha256(b"synthetic-account").hexdigest()[:12]
    )


@pytest.mark.parametrize(
    ("broker_exit_code", "expected_label"),
    [
        (5, "codex-command-failed"),
        (6, "broker-account-digest-refused"),
        (3, "broker-wait"),
    ],
)
def should_label_a_brokered_non_zero_exit(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    broker_exit_code: int,
    expected_label: str,
) -> None:
    report = {"product": "codex", "final_decision": {"action": "wait"}, "events": []}
    write_spec(
        monkeypatch,
        tmp_path,
        stdout_source=str(CODEX_STREAM_FIXTURE),
        report=report,
        broker_exit_code=broker_exit_code,
    )
    launch = launch_trial(
        launch_request(codex_suite("broker"), tmp_path), ("codex",), FAKE_WORDS
    )
    assert launch.label == expected_label
    assert launch.exit_code == broker_exit_code
    assert launch.refusal is not None and launch.refusal.label == expected_label


def should_return_the_stream_and_response_of_an_antigravity_trial(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    record_path = write_spec(
        monkeypatch, tmp_path, stdout_source=str(ANTIGRAVITY_STREAM_FIXTURE)
    )
    request = launch_request(antigravity_suite(), tmp_path)
    launch = launch_trial(request, FAKE_WORDS)
    assert (launch.label, launch.turn_count, launch.final_message) == (
        "ok",
        2,
        "ANSWER: 7\n",
    )
    assert launch.telemetry_path == launch.stream_path
    recorded = json.loads(record_path.read_text(encoding="utf-8"))
    assert recorded["argv"][-2:] == ["--print", "Count them."]
    assert recorded["argv"][recorded["argv"].index("--log-file") + 1] == str(
        (tmp_path / "run" / "baseline+count-limit-failures+t1.harness.log").resolve()
    )
    assert recorded["stdin"] == ""


def _signed_in_digest(account_name: str) -> str:
    return hashlib.sha256(account_name.encode("utf-8")).hexdigest()[:12]


@pytest.mark.parametrize("declared_account", [None, SYNTHETIC_SIGNED_IN_ACCOUNT])
def should_record_the_account_the_agy_log_names(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, declared_account: str | None
) -> None:
    write_spec(
        monkeypatch,
        tmp_path,
        stdout_source=str(ANTIGRAVITY_STREAM_FIXTURE),
        harness_log_text=agy_log_text(SYNTHETIC_SIGNED_IN_ACCOUNT),
    )
    declared_digest = None if declared_account is None else _signed_in_digest(declared_account)
    launch = launch_trial(launch_request(antigravity_suite(), tmp_path, pin=declared_digest), FAKE_WORDS)
    assert (launch.label, launch.account_digest) == ("ok", _signed_in_digest(SYNTHETIC_SIGNED_IN_ACCOUNT))


def should_label_an_antigravity_trial_on_another_account_than_declared(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    write_spec(
        monkeypatch,
        tmp_path,
        stdout_source=str(ANTIGRAVITY_STREAM_FIXTURE),
        harness_log_text=agy_log_text("other-agy@example.invalid"),
    )
    declared_digest = _signed_in_digest(SYNTHETIC_SIGNED_IN_ACCOUNT)
    launch = launch_trial(launch_request(antigravity_suite(), tmp_path, pin=declared_digest), FAKE_WORDS)
    assert launch.label == "account-mismatch"
    assert launch.account_digest == _signed_in_digest("other-agy@example.invalid")
    assert declared_digest in launch.detail


def should_record_no_account_when_an_undeclared_trial_log_names_none(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    write_spec(monkeypatch, tmp_path, stdout_source=str(ANTIGRAVITY_STREAM_FIXTURE))
    launch = launch_trial(launch_request(antigravity_suite(), tmp_path), FAKE_WORDS)
    assert (launch.label, launch.account_digest) == ("ok", None)


@pytest.mark.parametrize(
    "harness_log_text",
    ["", agy_log_text(SYNTHETIC_SIGNED_IN_ACCOUNT) + agy_log_text("other-agy@example.invalid")],
)
def should_label_a_declared_trial_whose_log_names_no_single_account(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, harness_log_text: str
) -> None:
    write_spec(
        monkeypatch, tmp_path, stdout_source=str(ANTIGRAVITY_STREAM_FIXTURE), harness_log_text=harness_log_text
    )
    declared_digest = _signed_in_digest(SYNTHETIC_SIGNED_IN_ACCOUNT)
    launch = launch_trial(launch_request(antigravity_suite(), tmp_path, pin=declared_digest), FAKE_WORDS)
    assert (launch.label, launch.account_digest) == ("account-mismatch", None)
    assert "no single account" in launch.detail


def should_label_an_antigravity_result_that_is_not_success(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    failed_stream = tmp_path / "failed.jsonl"
    failed_stream.write_text(
        ANTIGRAVITY_STREAM_FIXTURE.read_text(encoding="utf-8").replace(
            '"SUCCESS"', '"ERROR"'
        ),
        encoding="utf-8",
    )
    write_spec(monkeypatch, tmp_path, stdout_source=str(failed_stream))
    launch = launch_trial(launch_request(antigravity_suite(), tmp_path), FAKE_WORDS)
    assert launch.label == "session-error"


def should_label_a_direct_non_zero_exit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    write_spec(
        monkeypatch,
        tmp_path,
        stdout_source=str(ANTIGRAVITY_STREAM_FIXTURE),
        exit_code=2,
    )
    launch = launch_trial(launch_request(antigravity_suite(), tmp_path), FAKE_WORDS)
    assert (launch.label, launch.exit_code) == ("nonzero-exit", 2)


def should_label_a_turn_capped_trial(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    write_spec(
        monkeypatch,
        tmp_path,
        stdout_source=str(ANTIGRAVITY_STREAM_FIXTURE),
        seconds_per_line=0.2,
        seconds_after_stream=30,
    )
    launch = launch_trial(
        launch_request(with_caps(antigravity_suite(), 1, 60), tmp_path), FAKE_WORDS
    )
    assert launch.label == "turn-cap"
    assert launch.exit_code is None


def should_label_a_command_that_cannot_start(tmp_path: Path) -> None:
    launch = launch_trial(
        launch_request(antigravity_suite(), tmp_path),
        (str(tmp_path / "no-such-agy.exe"),),
    )
    assert launch.label == "launch-error"
    assert launch.telemetry_path is None


def should_stop_a_brokered_codex_trial_at_the_cap_and_still_find_its_rollout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    write_spec(
        monkeypatch,
        tmp_path,
        **codex_home_spec(tmp_path),
        seconds_per_line=0.2,
        seconds_after_stream=30,
        report=_broker_report(tmp_path / "codex-home", "synthetic-account"),
        broker_exit_code=0,
        broker_runs_child=True,
        broker_home=str(tmp_path / "codex-home"),
    )
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "elsewhere"))
    suite = with_caps(codex_suite("broker"), 1, 60)
    launch = launch_trial(launch_request(suite, tmp_path, pin="0d6e4079e367"), FAKE_WORDS, FAKE_WORDS)
    assert launch.label == "turn-cap"
    assert launch.wall_seconds < 30
    assert launch.telemetry_path is not None
    assert launch.telemetry_path.is_relative_to(tmp_path / "codex-home")
    assert launch.account_digest in {"0d6e4079e367", hashlib.sha256(b"synthetic-account").hexdigest()[:12]}


def should_resolve_a_relative_run_directory(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    write_spec(monkeypatch, tmp_path, **codex_home_spec(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.chdir(tmp_path)
    request = dataclasses.replace(launch_request(codex_suite("direct"), tmp_path), run_directory=Path("run"))
    launch = launch_trial(request, FAKE_WORDS)
    assert (launch.label, launch.final_message) == ("ok", "ANSWER: 7")
    assert launch.stream_path == tmp_path / "run" / "baseline+count-limit-failures+t1.stream.jsonl"


def should_refuse_a_batch_command_whose_argument_cmd_would_split(tmp_path: Path) -> None:
    risky_folder = tmp_path / "R&D"
    risky_folder.mkdir()
    request = launch_request(codex_suite("direct"), risky_folder)
    launch = launch_trial(request, (str(tmp_path / "codex.cmd"),))
    assert launch.label == "launch-error"
    assert "'&'" in launch.detail
    assert not launch.stream_path.exists()


def should_ignore_a_previous_trial_report_left_in_the_run_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    run_directory = tmp_path / "run"
    run_directory.mkdir()
    (run_directory / "baseline+count-limit-failures+t1.broker-report.json").write_text(
        json.dumps(_broker_report(tmp_path / "old-home", "old-account")), encoding="utf-8"
    )
    (run_directory / "baseline+count-limit-failures+t1.last-message.txt").write_text("ANSWER: old", encoding="utf-8")
    write_spec(
        monkeypatch,
        tmp_path,
        **codex_home_spec(tmp_path),
        seconds_per_line=0.2,
        seconds_after_stream=30,
        report=_broker_report(tmp_path / "codex-home", "synthetic-account"),
        broker_exit_code=0,
        broker_runs_child=True,
        broker_home=str(tmp_path / "codex-home"),
    )
    suite = with_caps(codex_suite("broker"), 1, 60)
    launch = launch_trial(launch_request(suite, tmp_path, pin="0d6e4079e367"), FAKE_WORDS, FAKE_WORDS)
    assert launch.label == "turn-cap"
    assert launch.telemetry_path is not None
    assert launch.telemetry_path.is_relative_to(tmp_path / "codex-home")
    assert launch.account_digest in {"0d6e4079e367", hashlib.sha256(b"synthetic-account").hexdigest()[:12]}
    assert launch.final_message != "ANSWER: old"


def should_label_a_relay_that_could_not_start_codex(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    report = {"product": "codex", "final_decision": {"action": "run"}, "events": [], "child_exit_code": 127}
    write_spec(
        monkeypatch, tmp_path, stdout_source=str(CODEX_STREAM_FIXTURE), report=report, broker_exit_code=5
    )
    launch = launch_trial(launch_request(codex_suite("broker"), tmp_path), ("codex",), FAKE_WORDS)
    assert launch.label == "codex-not-started"


def should_refuse_a_brokered_batch_command_before_the_broker_starts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    record_path = write_spec(monkeypatch, tmp_path, stdout_source=str(CODEX_STREAM_FIXTURE), report={}, broker_exit_code=0)
    risky_folder = tmp_path / "R&D"
    risky_folder.mkdir()
    launch = launch_trial(
        launch_request(codex_suite("broker"), risky_folder), (str(tmp_path / "codex.cmd"),), FAKE_WORDS
    )
    assert launch.label == "launch-error"
    assert not record_path.exists()


def should_label_a_trial_the_broker_moved_to_another_account(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    write_spec(
        monkeypatch,
        tmp_path,
        **codex_home_spec(tmp_path),
        report=_broker_report(tmp_path / "codex-home", "synthetic-account"),
        broker_exit_code=0,
        broker_runs_child=True,
        broker_attempts=2,
        broker_home=str(tmp_path / "codex-home"),
    )
    launch = launch_trial(launch_request(codex_suite("broker"), tmp_path), FAKE_WORDS, FAKE_WORDS)
    assert launch.label == "broker-retried"
    assert "2 times" in launch.detail


_GIT_MARKETPLACE_CONFIG = '[marketplaces.team-tools]\nsource_type = "git"\nsource = "https://example.invalid/team-tools.git"\n'


def _freeze_words(home: Path) -> list[str]:
    return [
        "--config",
        "marketplaces.team-tools.source_type=local",
        "--config",
        f"marketplaces.team-tools.source={home.as_posix()}/.tmp/marketplaces/team-tools",
    ]


def should_start_a_brokered_codex_trial_with_the_marketplaces_of_the_broker_home_frozen(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    broker_home = tmp_path / "codex-home"
    broker_home.mkdir()
    (broker_home / "config.toml").write_text(_GIT_MARKETPLACE_CONFIG, encoding="utf-8")
    (broker_home / ".tmp" / "marketplaces" / "team-tools").mkdir(parents=True)
    record_path = write_spec(
        monkeypatch,
        tmp_path,
        **codex_home_spec(tmp_path),
        report=_broker_report(broker_home, "synthetic-account"),
        broker_exit_code=0,
        broker_runs_child=True,
        broker_home=str(broker_home),
    )
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "elsewhere"))
    launch = launch_trial(launch_request(chatgpt_suite(), tmp_path, pin="0d6e4079e367"), FAKE_WORDS, FAKE_WORDS)
    assert (launch.label, launch.final_message) == ("ok", "ANSWER: 7")
    all_child_words = json.loads(record_path.read_text(encoding="utf-8"))["argv"]
    assert all_child_words[:5] == [*_freeze_words(broker_home), "exec"]


def should_start_a_direct_codex_trial_with_the_marketplaces_of_its_home_frozen(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    record_path = write_spec(monkeypatch, tmp_path, **codex_home_spec(tmp_path))
    home = tmp_path / "codex-home"
    home.mkdir()
    (home / "config.toml").write_text(_GIT_MARKETPLACE_CONFIG, encoding="utf-8")
    (home / ".tmp" / "marketplaces" / "team-tools").mkdir(parents=True)
    monkeypatch.setenv("CODEX_HOME", str(home))
    launch = launch_trial(launch_request(codex_suite("direct"), tmp_path), FAKE_WORDS)
    assert (launch.label, launch.final_message) == ("ok", "ANSWER: 7")
    all_recorded_words = json.loads(record_path.read_text(encoding="utf-8"))["argv"]
    assert all_recorded_words[:5] == [*_freeze_words(home), "exec"]
