"""Run one edit task's check command in its own process group and stop what it leaves.

::

    platform  start option                 on timeout                       after a timely exit
    Linux     start_new_session=True       os.killpg(pid, SIGKILL)          os.killpg(pid, SIGKILL)
    Windows   new process group flag       taskkill /T /F /PID <pid>,       nothing
                                           else Popen.kill

``taskkill`` runs as an argv list with no shell. It cannot find the children
of a process that has exited, so no tree kill runs after a timely exit.
Tests replace ``is_windows`` to drive the Windows branch on Linux.

A check whose argv holds ``-m unittest`` runs through
``grade_support/unittest_harness.py`` in place of ``-m unittest``, with the
same arguments and working directory, and with ``-I -S -B`` right after the
interpreter, so no site-packages ``.pth`` file, user site directory,
``PYTHON*`` variable or bytecode cache write reaches the check::

    python -m unittest -q tests.check_parser
    python -I -S -B <eval root>/grade_support/unittest_harness.py -q tests.check_parser

 The grader writes a fresh 64-hex-digit
nonce to the harness's stdin and reads the harness's result from its stdout
pipe. No result path exists in argv, the environment or a file. The check
passes only when all three hold::

    exit code 0
    stderr ends with the unittest success summary
        Ran 3 tests in 0.004s      a line matching ^Ran [1-9][0-9]* tests? in
        OK                         the last line with text
    stdout is exactly one line, at most 4096 bytes, ending with a newline, that
        decodes to {"nonce": <this run's nonce>, "tests_run": >= 1, "was_successful": true}
        with no other key

So production code that prints a fake summary and exits 0 fails: the
harness writes its result only after the test run returns. Production code
that writes to the pipe before or after the harness adds a second line, and
bytes already in a pipe cannot be taken back. One thread drains stderr to its
end and keeps only the last 1 MiB; another reads stdout up to 4097 bytes.
"""

from __future__ import annotations

import contextlib
import itertools
import json
import os
import secrets
import signal
import subprocess
import sys
import threading
from pathlib import Path
from typing import BinaryIO

from grade_support.config.constants import (
    ALL_CHECK_INTERPRETER_FLAGS,
    ALL_HARNESS_RESULT_KEYS,
    ALL_TREE_KILL_WORDS,
    CHECK_PATH_FALLBACK,
    HARNESS_NONCE_BYTE_COUNT,
    HARNESS_RESULT_BYTE_LIMIT,
    HARNESS_RESULT_ENCODING,
    LINE_FEED,
    MINIMUM_TESTS_RUN,
    MODULE_FLAG,
    NO_BYTECODE_FLAG,
    STDERR_CHUNK_BYTES,
    STDERR_DECODE_ERRORS,
    STDERR_DRAIN_TIMEOUT_SECONDS,
    STDERR_ENCODING,
    STDERR_RETAINED_BYTES,
    TREE_KILL_TIMEOUT_SECONDS,
    UNITTEST_HARNESS_PATH,
    UNITTEST_MODULE,
    UNITTEST_PAIR_LENGTH,
    UNITTEST_RAN_PATTERN,
    UNITTEST_SUCCESS_LINE,
    WINDOWS_NEW_PROCESS_GROUP_FLAG,
    WINDOWS_NEW_PROCESS_GROUP_NAME,
    WINDOWS_PLATFORM,
)


def is_windows() -> bool:
    """Report whether the interpreter runs on Windows.

    Returns:
        True when ``sys.platform`` is ``win32``.
    """
    return sys.platform == WINDOWS_PLATFORM


def _group_options() -> dict[str, object]:
    if is_windows():
        return {
            "creationflags": getattr(subprocess, WINDOWS_NEW_PROCESS_GROUP_NAME, WINDOWS_NEW_PROCESS_GROUP_FLAG),
        }
    return {"start_new_session": True}


def _stop_process_group(process_group_id: int) -> None:
    try:
        os.killpg(process_group_id, signal.SIGKILL)
    except ProcessLookupError:
        return


def _stop_windows_tree(check_process: subprocess.Popen[bytes]) -> None:
    try:
        completed = subprocess.run(
            [*ALL_TREE_KILL_WORDS, str(check_process.pid)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=TREE_KILL_TIMEOUT_SECONDS,
            check=False,
        )
        is_stopped = completed.returncode == 0
    except (OSError, subprocess.SubprocessError):
        is_stopped = False
    if not is_stopped:
        check_process.kill()


def is_unittest_command(all_arguments: list[str]) -> bool:
    """Report whether an argv list runs the ``unittest`` module.

    Args:
        all_arguments: The check command argv.

    Returns:
        True when ``-m`` is directly followed by ``unittest``.
    """
    return any(
        each_flag == MODULE_FLAG and each_module == UNITTEST_MODULE
        for each_flag, each_module in zip(all_arguments, all_arguments[1:])
    )


def has_unittest_success_summary(stderr_text: str) -> bool:
    """Report whether stderr ends with the unittest success summary.

    Args:
        stderr_text: The retained tail of the check's stderr.

    Returns:
        True when a line matches ``^Ran [1-9][0-9]* tests? in `` and the last
        line with text is ``OK``.
    """
    all_lines = stderr_text.splitlines()
    all_text_lines = [each_line.strip() for each_line in all_lines if each_line.strip()]
    has_ran_line = any(UNITTEST_RAN_PATTERN.match(each_line) for each_line in all_lines)
    return has_ran_line and bool(all_text_lines) and all_text_lines[-1] == UNITTEST_SUCCESS_LINE


def harness_arguments(all_arguments: list[str]) -> list[str]:
    """Replace the first ``-m unittest`` pair with the harness script and isolate the interpreter.

    Args:
        all_arguments: The check command argv, holding ``-m unittest``.

    Returns:
        The interpreter, then ``-I -S -B``, then the other interpreter options
        before the pair, the harness script, and the unittest arguments after it.
    """
    pair_index = next(
        each_index
        for each_index, (each_flag, each_module) in enumerate(itertools.pairwise(all_arguments))
        if each_flag == MODULE_FLAG and each_module == UNITTEST_MODULE
    )
    return [
        all_arguments[0],
        *ALL_CHECK_INTERPRETER_FLAGS,
        *all_arguments[1:pair_index],
        str(UNITTEST_HARNESS_PATH),
        *all_arguments[pair_index + UNITTEST_PAIR_LENGTH :],
    ]


def has_harness_success(harness_stdout: bytes, nonce: str) -> bool:
    """Report whether the harness's stdout is its one successful result line under this run's nonce.

    Args:
        harness_stdout: Everything the check wrote to its stdout pipe, up to one byte past the limit.
        nonce: The nonce written to the harness's stdin.

    Returns:
        True when the bytes are one newline-terminated line of at most 4096
        bytes decoding to exactly the keys nonce, tests_run and was_successful,
        with this nonce, at least one test run, and success.
    """
    line_end = LINE_FEED.encode(HARNESS_RESULT_ENCODING)
    if len(harness_stdout) > HARNESS_RESULT_BYTE_LIMIT or not harness_stdout.endswith(line_end):
        return False
    if line_end in harness_stdout[: -len(line_end)]:
        return False
    try:
        report = json.loads(harness_stdout.decode(HARNESS_RESULT_ENCODING))
    except ValueError:
        return False
    if not isinstance(report, dict) or set(report) != ALL_HARNESS_RESULT_KEYS:
        return False
    tests_run = report.get("tests_run")
    return (
        isinstance(report.get("nonce"), str)
        and secrets.compare_digest(
            report["nonce"].encode(HARNESS_RESULT_ENCODING), nonce.encode(HARNESS_RESULT_ENCODING)
        )
        and isinstance(tests_run, int)
        and not isinstance(tests_run, bool)
        and tests_run >= MINIMUM_TESTS_RUN
        and report.get("was_successful") is True
    )


def _drain_tail(stream: BinaryIO, retained: bytearray) -> None:
    while each_chunk := stream.read(STDERR_CHUNK_BYTES):
        retained.extend(each_chunk)
        del retained[:-STDERR_RETAINED_BYTES]


def _drain_head(stream: BinaryIO, retained: bytearray) -> None:
    while each_chunk := stream.read(STDERR_CHUNK_BYTES):
        if len(retained) <= HARNESS_RESULT_BYTE_LIMIT:
            retained.extend(each_chunk[: HARNESS_RESULT_BYTE_LIMIT + 1 - len(retained)])


def _wait_then_stop(check_process: subprocess.Popen[bytes], timeout_seconds: float) -> bool:
    try:
        exit_code = check_process.wait(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        if is_windows():
            _stop_windows_tree(check_process)
        else:
            _stop_process_group(check_process.pid)
        check_process.wait()
        return False
    if not is_windows():
        _stop_process_group(check_process.pid)
    return exit_code == 0


def _start_check(all_arguments: list[str], workspace_path: Path, should_require_summary: bool) -> subprocess.Popen[bytes]:
    check_environment = {
        "PATH": os.environ.get("PATH", CHECK_PATH_FALLBACK),
        "PYTHONDONTWRITEBYTECODE": NO_BYTECODE_FLAG,
    }
    return subprocess.Popen(
        all_arguments,
        cwd=workspace_path,
        env=check_environment,
        stdin=subprocess.PIPE if should_require_summary else subprocess.DEVNULL,
        stdout=subprocess.PIPE if should_require_summary else subprocess.DEVNULL,
        stderr=subprocess.PIPE if should_require_summary else subprocess.DEVNULL,
        **_group_options(),
    )


def _send_nonce(check_process: subprocess.Popen[bytes], nonce: str) -> None:
    if check_process.stdin is None:
        return
    with contextlib.suppress(OSError):
        check_process.stdin.write(nonce.encode(HARNESS_RESULT_ENCODING) + b"\n")
    with contextlib.suppress(OSError):
        check_process.stdin.close()


def run_check_command(all_arguments: list[str], workspace_path: Path, timeout_seconds: float) -> bool:
    """Run one check command and report whether it exited 0 in time.

    Args:
        all_arguments: The argv list, its program already resolved.
        workspace_path: The working directory.
        timeout_seconds: Seconds before the command and what it started are killed.

    Returns:
        Whether the command exited 0 before the timeout; a ``-m unittest``
        command also needs the success summary on stderr and the harness's
        one successful result line under this run's nonce on stdout. A start
        failure counts as no.
    """
    if not is_unittest_command(all_arguments):
        return _run_and_judge(all_arguments, workspace_path, timeout_seconds, None)
    nonce = secrets.token_hex(HARNESS_NONCE_BYTE_COUNT)
    return _run_and_judge(harness_arguments(all_arguments), workspace_path, timeout_seconds, nonce)


def _started_drain(stream: BinaryIO | None, drain_target: object, retained: bytearray) -> threading.Thread | None:
    if stream is None:
        return None
    drain_thread = threading.Thread(target=drain_target, args=(stream, retained), daemon=True)
    drain_thread.start()
    return drain_thread


def _finished_drain(drain_thread: threading.Thread | None, stream: BinaryIO | None) -> bool:
    if drain_thread is None or stream is None:
        return False
    drain_thread.join(STDERR_DRAIN_TIMEOUT_SECONDS)
    if drain_thread.is_alive():
        return False
    stream.close()
    return True


def _run_and_judge(all_arguments: list[str], workspace_path: Path, timeout_seconds: float, nonce: str | None) -> bool:
    should_require_summary = nonce is not None
    try:
        check_process = _start_check(all_arguments, workspace_path, should_require_summary)
    except OSError:
        return False
    if nonce is None:
        return _wait_then_stop(check_process, timeout_seconds)
    _send_nonce(check_process, nonce)
    retained_stderr = bytearray()
    retained_stdout = bytearray()
    stderr_thread = _started_drain(check_process.stderr, _drain_tail, retained_stderr)
    stdout_thread = _started_drain(check_process.stdout, _drain_head, retained_stdout)
    is_exit_zero = _wait_then_stop(check_process, timeout_seconds)
    is_stderr_read = _finished_drain(stderr_thread, check_process.stderr)
    is_stdout_read = _finished_drain(stdout_thread, check_process.stdout)
    if not (is_stderr_read and is_stdout_read):
        return False
    stderr_text = bytes(retained_stderr).decode(STDERR_ENCODING, STDERR_DECODE_ERRORS)
    return (
        is_exit_zero
        and has_unittest_success_summary(stderr_text)
        and has_harness_success(bytes(retained_stdout), nonce)
    )
