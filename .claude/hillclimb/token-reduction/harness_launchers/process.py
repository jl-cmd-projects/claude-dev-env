"""Run one headless harness session under a wall-clock cap and a turn cap, with its stdout captured to a file.

::

    session prints its JSONL stream and exits      ->  CappedRun(exit_code=0, stop_cause=None)
    session passes max_turns distinct turn keys    ->  tree ended; CappedRun(None, stop_cause="turn-cap")
    session runs past timeout_seconds              ->  tree ended; CappedRun(None, stop_cause="timeout")

Neither Codex CLI nor Antigravity CLI offers a turn-cap flag, so the cap is
enforced here. Each stdout line goes to the stream file byte for byte, then
the harness's turn-key function reads it. A line whose key is new counts as a
turn. Stderr goes to its own file, so the stream holds only the harness's
JSONL. The prompt bytes go to stdin from a separate thread, and stdin closes
after them.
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


class _StreamCopier:
    def __init__(
        self, source: IO[bytes], stream_file: IO[bytes], command: CappedCommand
    ) -> None:
        self.source = source
        self.stream_file = stream_file
        self.command = command
        self.all_turn_keys: set[str] = set()
        self.turn_cap_reached = threading.Event()

    def copy_lines(self) -> None:
        """Copy every stdout line to the stream file and count the distinct turn keys.

        Sets ``turn_cap_reached`` once the count passes ``max_turns``.
        """
        for each_line in self.source:
            self.stream_file.write(each_line)
            self.stream_file.flush()
            all_line_fields = _decoded_line(each_line)
            turn_key = (
                None
                if all_line_fields is None
                else self.command.turn_key(all_line_fields)
            )
            if turn_key is None:
                continue
            self.all_turn_keys.add(turn_key)
            if len(self.all_turn_keys) > self.command.max_turns:
                self.turn_cap_reached.set()


def _write_input(process: subprocess.Popen[bytes], input_bytes: bytes) -> None:
    if process.stdin is None:
        return
    with contextlib.suppress(OSError):
        process.stdin.write(input_bytes)
    with contextlib.suppress(OSError):
        process.stdin.close()


def _stop_cause(
    process: subprocess.Popen[bytes], copier: _StreamCopier, deadline: float
) -> str | None:
    while process.poll() is None:
        if copier.turn_cap_reached.is_set():
            return LABEL_TURN_CAP
        if time.monotonic() >= deadline:
            return LABEL_TIMEOUT
        time.sleep(EXIT_POLL_SECONDS)
    return LABEL_TURN_CAP if copier.turn_cap_reached.is_set() else None


def run_capped(command: CappedCommand) -> CappedRun:
    """Run one session and stop its whole process tree at the first cap it reaches.

    Args:
        command: The words, working directory, stdin bytes, capture paths and caps.

    Returns:
        The exit code (None when a cap stopped the session), the wall-clock
        seconds, the cap that stopped it (``"timeout"``, ``"turn-cap"`` or
        None) and the distinct turns counted.

    Raises:
        OSError: The command could not start, or a capture file could not be opened.
    """
    process_tree = _process_tree_module()
    started = time.monotonic()
    with (
        command.stream_path.open("wb") as stream_file,
        command.stderr_path.open("wb") as stderr_file,
    ):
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
        copier = _StreamCopier(process.stdout, stream_file, command)
        reader = threading.Thread(target=copier.copy_lines, daemon=True)
        reader.start()
        threading.Thread(
            target=_write_input, args=(process, command.input_bytes), daemon=True
        ).start()
        stop_cause = _stop_cause(process, copier, started + command.timeout_seconds)
        if stop_cause is not None:
            process_tree.kill_process_tree_by_identifier(process.pid)
            with contextlib.suppress(OSError):
                process.kill()
        process.wait()
        reader.join(READER_GRACE_SECONDS)
        if reader.is_alive():
            process_tree.kill_process_tree_by_identifier(process.pid)
            reader.join(READER_GRACE_SECONDS)
    exit_code = None if stop_cause is not None else process.returncode
    return CappedRun(
        exit_code, time.monotonic() - started, stop_cause, len(copier.all_turn_keys)
    )
