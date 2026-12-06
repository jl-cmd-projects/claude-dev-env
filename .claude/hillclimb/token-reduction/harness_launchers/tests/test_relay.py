"""Check that the relay copies each stdout line to the live file and to stdout, and passes the exit code through."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from harness_launchers.config.constants import RELAY_SCRIPT
from harness_launchers.relay import relay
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
