"""Run one headless harness session under a wall-clock cap and a turn cap, with its stdout captured to a file.

::

    session prints its JSONL stream and exits      ->  CappedRun(exit_code=0, stop_cause=None)
    session passes max_turns distinct turn keys    ->  tree ended; CappedRun(None, stop_cause="turn-cap")
    session runs past timeout_seconds              ->  tree ended; CappedRun(None, stop_cause="timeout")

Neither Codex CLI nor Antigravity CLI offers a turn-cap flag, so the cap is
enforced here. Each stdout line goes to the stream file byte for byte. The
harness's turn-key function reads each line, and a line whose key is new
counts as a turn. Stderr goes to its own file, so the stream holds only the
harness's JSONL. The prompt bytes go to stdin from a separate thread.

A line that ``session_start`` accepts, such as Codex's ``thread.started``,
starts the count again, so a broker retry on another account counts its own
turns.

A wrapper such as the account broker can hold the session's stdout until the
session ends. Then ``live_turn_path`` names a file a relay writes each line to
as the session prints it, and the turns are counted from that file instead.

A wrapper can also start the session in a process group of its own, as the
account broker does on Linux and macOS, so a tree kill of the wrapper misses
it. Then ``group_leader_pid_path`` names a file holding the pid of the process
that leads that group, and a stop ends that group too.

The verdict comes from the whole stream once it is read. A stream with more
than ``max_turns`` turns is ``turn-cap`` even when the session ended before the
runner could stop it, so the label never depends on thread timing.
"""

from __future__ import annotations

import contextlib
import importlib
import json
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import IO

from harness_launchers.config.constants import (
    DECODE_ERROR_HANDLER,
    EXIT_POLL_SECONDS,
    LABEL_TIMEOUT,
    LABEL_TURN_CAP,
    PROCESS_TREE_MODULE_NAME,
    PROCESS_TREE_SUPPORT_ROOT,
    READER_GRACE_SECONDS,
    TEXT_ENCODING,
)

TurnKey = Callable[[dict[str, object]], str | None]
SessionStart = Callable[[dict[str, object]], bool]


@dataclass(frozen=True)
class CappedCommand:
    all_words: tuple[str, ...]
    working_directory: Path
    input_bytes: bytes
    stream_path: Path
    stderr_path: Path
    timeout_seconds: float
    max_turns: int
    turn_key: TurnKey
    live_turn_path: Path | None = None
    group_leader_pid_path: Path | None = None
    session_start: SessionStart | None = None


@dataclass(frozen=True)
class CappedRun:
    exit_code: int | None
    wall_seconds: float
    stop_cause: str | None
    turn_count: int


def _process_tree_module() -> ModuleType:
    if str(PROCESS_TREE_SUPPORT_ROOT) not in sys.path:
        sys.path.append(str(PROCESS_TREE_SUPPORT_ROOT))
    return importlib.import_module(PROCESS_TREE_MODULE_NAME)


def _decoded_line(line_bytes: bytes) -> dict[str, object] | None:
    try:
        decoded = json.loads(line_bytes.decode(TEXT_ENCODING, DECODE_ERROR_HANDLER))
    except ValueError:
        return None
    return decoded if isinstance(decoded, dict) else None


class _TurnCounter:
    def __init__(self, command: CappedCommand) -> None:
        self.command = command
        self.all_turn_keys: set[str] = set()
        self.turn_cap_reached = threading.Event()

    def count_line(self, line_bytes: bytes) -> None:
        """Add the line's turn key, and flag the cap once the distinct keys pass ``max_turns``.

        Args:
            line_bytes: One stream line.
        """
        all_line_fields = _decoded_line(line_bytes)
        if all_line_fields is None:
            return
        session_start = self.command.session_start
        if session_start is not None and session_start(all_line_fields):
            self.all_turn_keys.clear()
            return
        turn_key = self.command.turn_key(all_line_fields)
        if turn_key is None:
            return
        self.all_turn_keys.add(turn_key)
        if len(self.all_turn_keys) > self.command.max_turns:
            self.turn_cap_reached.set()


def _copy_stdout(
    source: IO[bytes], stream_file: IO[bytes], counter: _TurnCounter, is_counting: bool
) -> None:
    for each_line in source:
        stream_file.write(each_line)
        stream_file.flush()
        if is_counting:
            counter.count_line(each_line)


def _tail_live_file(
    live_path: Path, counter: _TurnCounter, session_ended: threading.Event
) -> None:
    read_position = 0
    pending_bytes = b""
    while True:
        is_last_pass = session_ended.is_set()
        with contextlib.suppress(OSError), live_path.open("rb") as live_file:
            live_file.seek(read_position)
            fresh_bytes = live_file.read()
            read_position += len(fresh_bytes)
            pending_bytes += fresh_bytes
        *all_complete_lines, pending_bytes = pending_bytes.split(b"\n")
        for each_line in all_complete_lines:
            counter.count_line(each_line)
        if is_last_pass:
            return
        time.sleep(EXIT_POLL_SECONDS)


def _write_input(process: subprocess.Popen[bytes], input_bytes: bytes) -> None:
    if process.stdin is None:
        return
    with contextlib.suppress(OSError):
        process.stdin.write(input_bytes)
    with contextlib.suppress(OSError):
        process.stdin.close()


def _watch(
    process: subprocess.Popen[bytes], counter: _TurnCounter, deadline: float
) -> str | None:
    while process.poll() is None:
        if counter.turn_cap_reached.is_set():
            return LABEL_TURN_CAP
        if time.monotonic() >= deadline:
            return LABEL_TIMEOUT
        time.sleep(EXIT_POLL_SECONDS)
    return None


def _start(
    command: CappedCommand, stderr_file: IO[bytes], process_tree: ModuleType
) -> subprocess.Popen[bytes]:
    process = subprocess.Popen(
        list(command.all_words),
        cwd=command.working_directory,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=stderr_file,
        start_new_session=process_tree.should_start_new_session(),
    )
    if process.stdout is None:
        process.kill()
        raise OSError("the session started without a stdout pipe")
    return process


def _recorded_pid(pid_path: Path | None) -> int | None:
    if pid_path is None:
        return None
    try:
        return int(pid_path.read_bytes().decode(TEXT_ENCODING).strip())
    except (OSError, UnicodeDecodeError, ValueError):
        return None


def _stop_group_leader(command: CappedCommand, process_tree: ModuleType) -> None:
    leader_pid = _recorded_pid(command.group_leader_pid_path)
    if leader_pid is not None:
        process_tree.kill_process_tree_by_identifier(leader_pid)


def _join_readers(all_readers: list[threading.Thread], command: CappedCommand, process_tree: ModuleType) -> None:
    for each_reader in all_readers:
        each_reader.join(READER_GRACE_SECONDS)
        if each_reader.is_alive():
            _stop_group_leader(command, process_tree)
            each_reader.join(READER_GRACE_SECONDS)


def run_capped(command: CappedCommand) -> CappedRun:
    """Run one session and stop its whole process tree at the first cap it reaches.

    Args:
        command: The words, working directory, stdin bytes, capture paths, caps
            and the optional live file to count turns from.

    Returns:
        The exit code (None when a cap applies), the wall-clock seconds, the cap
        (``"timeout"``, ``"turn-cap"`` or None) and the distinct turns counted.

    Raises:
        OSError: The command could not start, or a capture file could not be opened.
    """
    process_tree = _process_tree_module()
    started = time.monotonic()
    counter = _TurnCounter(command)
    session_ended = threading.Event()
    with (
        command.stream_path.open("wb") as stream_file,
        command.stderr_path.open("wb") as stderr_file,
    ):
        process = _start(command, stderr_file, process_tree)
        is_counting_stdout = command.live_turn_path is None
        all_readers = [
            threading.Thread(
                target=_copy_stdout,
                args=(process.stdout, stream_file, counter, is_counting_stdout),
                daemon=True,
            )
        ]
        if command.live_turn_path is not None:
            all_readers.append(
                threading.Thread(
                    target=_tail_live_file,
                    args=(command.live_turn_path, counter, session_ended),
                    daemon=True,
                )
            )
        for each_reader in all_readers:
            each_reader.start()
        threading.Thread(
            target=_write_input, args=(process, command.input_bytes), daemon=True
        ).start()
        stop_cause = _watch(process, counter, started + command.timeout_seconds)
        if stop_cause is not None:
            process_tree.kill_process_tree_by_identifier(process.pid)
            _stop_group_leader(command, process_tree)
            with contextlib.suppress(OSError):
                process.kill()
        process.wait()
        wall_seconds = time.monotonic() - started
        session_ended.set()
        _join_readers(all_readers, command, process_tree)
    if stop_cause is None and counter.turn_cap_reached.is_set():
        stop_cause = LABEL_TURN_CAP
    exit_code = None if stop_cause is not None else process.returncode
    return CappedRun(exit_code, wall_seconds, stop_cause, len(counter.all_turn_keys))
