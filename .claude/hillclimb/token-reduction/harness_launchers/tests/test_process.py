"""Check the capped runner: byte-exact capture, stdin delivery, the turn cap and the wall-clock cap."""

from __future__ import annotations

import dataclasses
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from harness_launchers.codex import codex_turn_key, is_thread_start
from harness_launchers.process import CappedCommand, run_capped
from harness_launchers.tests.fake_runs import (
    CODEX_STREAM_FIXTURE,
    FAKE_WORDS,
    write_spec,
)


def _command(tmp_path: Path, max_turns: int, timeout_seconds: float) -> CappedCommand:
    return CappedCommand(
        all_words=FAKE_WORDS,
        working_directory=tmp_path,
        input_bytes="prompt ✓".encode(),
        stream_path=tmp_path / "stream.jsonl",
        stderr_path=tmp_path / "stderr.txt",
        timeout_seconds=timeout_seconds,
        max_turns=max_turns,
        turn_key=codex_turn_key,
    )


def should_capture_the_stream_byte_for_byte_and_deliver_stdin(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    record_path = write_spec(
        monkeypatch, tmp_path, stdout_source=str(CODEX_STREAM_FIXTURE), exit_code=3
    )
    run = run_capped(_command(tmp_path, max_turns=60, timeout_seconds=60))
    assert run.exit_code == 3
    assert run.stop_cause is None
    assert run.turn_count == 3
    assert (tmp_path / "stream.jsonl").read_bytes() == CODEX_STREAM_FIXTURE.read_bytes()
    assert json.loads(record_path.read_text(encoding="utf-8"))["stdin"] == "prompt ✓"


def should_stop_the_session_one_turn_past_the_cap(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    write_spec(
        monkeypatch,
        tmp_path,
        stdout_source=str(CODEX_STREAM_FIXTURE),
        seconds_per_line=0.2,
        seconds_after_stream=30,
    )
    run = run_capped(_command(tmp_path, max_turns=1, timeout_seconds=60))
    assert run.stop_cause == "turn-cap"
    assert run.exit_code is None
    assert run.turn_count >= 2
    assert run.wall_seconds < 30


def should_stop_the_session_at_the_wall_clock_cap(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    write_spec(
        monkeypatch,
        tmp_path,
        stdout_source=str(CODEX_STREAM_FIXTURE),
        seconds_after_stream=60,
    )
    started = time.monotonic()
    run = run_capped(_command(tmp_path, max_turns=60, timeout_seconds=2))
    assert run.stop_cause == "timeout"
    assert run.exit_code is None
    assert time.monotonic() - started < 30
    assert (tmp_path / "stream.jsonl").read_bytes() == CODEX_STREAM_FIXTURE.read_bytes()


def should_raise_when_the_command_cannot_start(tmp_path: Path) -> None:
    command = _command(tmp_path, max_turns=60, timeout_seconds=5)
    missing = dataclasses.replace(command, all_words=(str(tmp_path / "no-such-program.exe"),))
    with pytest.raises(OSError):
        run_capped(missing)


def should_label_a_stream_past_the_cap_turn_cap_even_when_the_session_ends_first(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    write_spec(monkeypatch, tmp_path, stdout_source=str(CODEX_STREAM_FIXTURE))
    run = run_capped(_command(tmp_path, max_turns=1, timeout_seconds=60))
    assert run.stop_cause == "turn-cap"
    assert run.exit_code is None
    assert run.turn_count == 3


def should_count_turns_from_the_live_file_while_stdout_is_held(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    live_path = tmp_path / "live.jsonl"
    write_spec(
        monkeypatch,
        tmp_path,
        stdout_source=str(CODEX_STREAM_FIXTURE),
        live_copy_path=str(live_path),
        seconds_per_line=0.2,
        seconds_after_stream=30,
    )
    command = dataclasses.replace(_command(tmp_path, max_turns=1, timeout_seconds=60), live_turn_path=live_path)
    run = run_capped(command)
    assert run.stop_cause == "turn-cap"
    assert run.wall_seconds < 30
    assert (tmp_path / "stream.jsonl").read_bytes() == b""


def should_count_each_session_from_its_own_start(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    two_sessions = tmp_path / "two.jsonl"
    first_session = CODEX_STREAM_FIXTURE.read_bytes()
    two_sessions.write_bytes(first_session + first_session.replace(b"item_", b"retry_item_"))
    write_spec(monkeypatch, tmp_path, stdout_source=str(two_sessions))
    command = dataclasses.replace(_command(tmp_path, max_turns=3, timeout_seconds=60), session_start=is_thread_start)
    run = run_capped(command)
    assert (run.stop_cause, run.exit_code, run.turn_count) == (None, 0, 3)


def should_stop_the_recorded_group_leader_with_the_session(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    write_spec(monkeypatch, tmp_path, stdout_source=str(CODEX_STREAM_FIXTURE), seconds_after_stream=60)
    detached = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(120)"], start_new_session=sys.platform != "win32"
    )
    pid_path = tmp_path / "leader.pid"
    pid_path.write_text(str(detached.pid), encoding="utf-8")
    command = dataclasses.replace(_command(tmp_path, max_turns=60, timeout_seconds=2), group_leader_pid_path=pid_path)
    try:
        run = run_capped(command)
        assert run.stop_cause == "timeout"
        assert detached.wait(timeout=30) is not None
    finally:
        detached.kill()
