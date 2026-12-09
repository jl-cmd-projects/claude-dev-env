"""Check that the relay copies each stdout line to the live file and to stdout, and passes the exit code through."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from harness_launchers.config.constants import RELAY_SCRIPT
from harness_launchers.relay import (
    ascii_line,
    batch_argument_refusal,
    home_record_path,
    pid_record_path,
    relay,
)
from harness_launchers.tests.fake_runs import (
    CODEX_STREAM_FIXTURE,
    FAKE_HARNESS_SCRIPT,
    write_spec,
)


def should_copy_every_line_to_the_live_file_and_stdout(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    write_spec(monkeypatch, tmp_path, stdout_source=str(CODEX_STREAM_FIXTURE), exit_code=4)
    live_path = tmp_path / "live.jsonl"
    completed = subprocess.run(
        [sys.executable, str(RELAY_SCRIPT), str(live_path), sys.executable, str(FAKE_HARNESS_SCRIPT)],
        input=b"prompt",
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 4
    assert completed.stdout == CODEX_STREAM_FIXTURE.read_bytes()
    assert live_path.read_bytes() == CODEX_STREAM_FIXTURE.read_bytes()


def should_return_the_command_exit_code(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    write_spec(monkeypatch, tmp_path, stdout_source=str(CODEX_STREAM_FIXTURE), exit_code=7)
    live_path = tmp_path / "live.jsonl"
    assert relay(live_path, [sys.executable, str(FAKE_HARNESS_SCRIPT)]) == 7
    assert live_path.read_bytes() == CODEX_STREAM_FIXTURE.read_bytes()


def should_refuse_missing_words() -> None:
    completed = subprocess.run([sys.executable, str(RELAY_SCRIPT), "live.jsonl"], capture_output=True, check=False)
    assert completed.returncode == 2


def should_append_a_retry_and_record_the_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    write_spec(monkeypatch, tmp_path, stdout_source=str(CODEX_STREAM_FIXTURE))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "account-home"))
    live_path = tmp_path / "live.jsonl"
    for _ in range(2):
        subprocess.run(
            [sys.executable, str(RELAY_SCRIPT), str(live_path), sys.executable, str(FAKE_HARNESS_SCRIPT)],
            input=b"", capture_output=True, check=True,
        )
    assert live_path.read_bytes() == CODEX_STREAM_FIXTURE.read_bytes() * 2
    assert home_record_path(live_path).read_text(encoding="utf-8") == str(tmp_path / "account-home")


def should_exit_127_when_the_command_cannot_start(tmp_path: Path) -> None:
    live_path = tmp_path / "live.jsonl"
    assert relay(live_path, [str(tmp_path / "no-such-codex.exe")]) == 127


@pytest.mark.parametrize(
    ("command", "all_arguments", "expected_mark"),
    [
        ("C:/npm/codex.cmd", ["--cd", "C:/R&D"], "'&'"),
        ("C:/npm/codex.BAT", ["-c", 'a="b"'], "'\"'"),
        ("C:/npm/codex.exe", ["--cd", "C:/R&D"], None),
        ("C:/npm/codex.cmd", ["--cd", "C:/w"], None),
    ],
)
def should_refuse_only_batch_commands_with_cmd_metacharacters(
    command: str, all_arguments: list[str], expected_mark: str | None
) -> None:
    refusal = batch_argument_refusal(command, all_arguments)
    if expected_mark is None:
        assert refusal is None
    else:
        assert refusal is not None and expected_mark in refusal


def should_record_its_own_process_id(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    write_spec(monkeypatch, tmp_path, stdout_source=str(CODEX_STREAM_FIXTURE))
    live_path = tmp_path / "live.jsonl"
    relay_process = subprocess.Popen(
        [sys.executable, str(RELAY_SCRIPT), str(live_path), sys.executable, str(FAKE_HARNESS_SCRIPT)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
    )
    assert relay_process.wait(timeout=60) == 0
    assert pid_record_path(live_path).read_text(encoding="utf-8") == str(relay_process.pid)


def should_escape_every_character_outside_ascii_and_keep_the_event() -> None:
    event_line = json.dumps({"text": "a \u2014 b \u2192 c"}, ensure_ascii=False).encode("utf-8") + b"\n"
    escaped_line = ascii_line(event_line)
    assert escaped_line.decode("ascii").endswith("\n")
    assert json.loads(escaped_line) == {"text": "a \u2014 b \u2192 c"}
    assert ascii_line("plain \u2014\r\n".encode("utf-8")) == b"plain \\u2014\r\n"
    assert ascii_line(b'{"type": "turn.started"}\n') == b'{"type": "turn.started"}\n'


def _git_marketplace_home(tmp_path: Path) -> Path:
    home = tmp_path / "account-home"
    home.mkdir()
    (home / "config.toml").write_text(
        '[marketplaces.team-tools]\nsource_type = "git"\nsource = "https://example.invalid/team-tools.git"\n',
        encoding="utf-8",
    )
    (home / ".tmp" / "marketplaces" / "team-tools").mkdir(parents=True)
    return home


def should_start_codex_with_the_marketplace_overrides_of_its_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    record_path = write_spec(monkeypatch, tmp_path, stdout_source=str(CODEX_STREAM_FIXTURE))
    home = _git_marketplace_home(tmp_path)
    monkeypatch.setenv("CODEX_HOME", str(home))
    live_path = tmp_path / "live.jsonl"
    completed = subprocess.run(
        [
            sys.executable,
            str(RELAY_SCRIPT),
            str(live_path),
            "--freeze-codex-marketplaces",
            sys.executable,
            str(FAKE_HARNESS_SCRIPT),
            "exec",
            "--json",
            "-",
        ],
        input=b"prompt",
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0
    assert json.loads(record_path.read_text(encoding="utf-8"))["argv"] == [
        "--config",
        "marketplaces.team-tools.source_type=local",
        "--config",
        f"marketplaces.team-tools.source={home.as_posix()}/.tmp/marketplaces/team-tools",
        "exec",
        "--json",
        "-",
    ]
    assert live_path.read_bytes() == CODEX_STREAM_FIXTURE.read_bytes()


def should_pass_the_command_unchanged_without_the_freeze_flag(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    record_path = write_spec(monkeypatch, tmp_path, stdout_source=str(CODEX_STREAM_FIXTURE))
    monkeypatch.setenv("CODEX_HOME", str(_git_marketplace_home(tmp_path)))
    live_path = tmp_path / "live.jsonl"
    assert relay(live_path, [sys.executable, str(FAKE_HARNESS_SCRIPT), "exec", "-"]) == 0
    assert json.loads(record_path.read_text(encoding="utf-8"))["argv"] == ["exec", "-"]


def should_refuse_the_freeze_flag_without_a_command(tmp_path: Path) -> None:
    completed = subprocess.run(
        [sys.executable, str(RELAY_SCRIPT), str(tmp_path / "live.jsonl"), "--freeze-codex-marketplaces"],
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 2
