"""Hold a child and every process it starts, restricted, and end them all when the grader is done with the child.

Every child starts through ``grade_support/restricted_launcher.py``, run as
``python -I -S -B``, in a jail::

    platform  start option                after Popen, before the child reads stdin   stop
    Windows   new process group flag      assign to a kill-on-close Job object         TerminateJobObject, close
    Linux     start_new_session=True      nothing                                      os.killpg(pid, SIGKILL)

On Windows the launcher lowers its own token to Low
integrity. The child and everything it starts then cannot write a Medium
path: a clean room, the repository, the interpreter, the temporary folder
or the profile. Nor can it start a process outside the job through WMI or a
COM server. The launcher writes one ready byte, then waits for one go byte on
stdin. The grader writes the go byte only after the jail holds the launcher,
so the child starts inside the job::

    grader                              launcher (trusted)
    Popen(launcher, child argv)    ->   lower token to Low, write "+"
    jail(launcher)                      block on one stdin byte
    write "g" + request, close     ->   start the child on the same pipes, wait, exit with its code
    read "+", then the child's stdout

Each child's environment also gets ``TEMP`` and ``TMP`` naming a fresh
folder from ``grade_support.child_temp``, Low-labeled on Windows so the child
can write it; the grader removes it after the jail stops, before
``run_jailed`` returns, so no other child sees what one child wrote there.

A Windows grandchild stays in the job. Stopping the jail ends it and
closes every pipe handle it inherited. A pipe read then reaches its end, so
the grader never waits on a descendant. The child runs no production code
before it reads its stdin. A launcher that cannot be jailed or cannot lower
its token, or a pipe that does not start with the ready byte, raises
``GradeIntegrityRunStop``: no grade comes from an unrestricted child. A Linux
child keeps the grader's rights, and a Linux grandchild that calls ``setsid``
leaves the session.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import signal
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from typing import BinaryIO

from grade_support.child_temp import child_temporary_folder
from grade_support.config.constants import (
    ALL_CHILD_INTERPRETER_FLAGS,
    ALL_CHILD_TEMP_VARIABLES,
    KERNEL32_LIBRARY_NAME,
    LAUNCHER_GO_BYTE,
    LAUNCHER_READY_BYTE,
    LAUNCHER_STATUS_BYTE_COUNT,
    RESTRICTED_LAUNCHER_PATH,
    STDERR_CHUNK_BYTES,
    WINDOWS_JOB_EXTENDED_LIMIT_INFORMATION,
    WINDOWS_JOB_KILL_ON_CLOSE_FLAG,
    WINDOWS_JOB_TERMINATED_EXIT_CODE,
    WINDOWS_NEW_PROCESS_GROUP_FLAG,
    WINDOWS_NEW_PROCESS_GROUP_NAME,
    WINDOWS_PLATFORM,
)
from grade_support.input_errors import GradeIntegrityRunStop


class _ExtendedLimitInformation(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def is_windows() -> bool:
    """Report whether the interpreter runs on Windows.

    Returns:
        True when ``sys.platform`` is ``win32``.
    """
    return sys.platform == WINDOWS_PLATFORM


def jail_start_options() -> dict[str, object]:
    """Return the ``Popen`` keywords that put a child in its own group or session.

    Returns:
        ``creationflags`` with the new process group flag on Windows, else
        ``start_new_session=True``.
    """
    if is_windows():
        return {
            "creationflags": getattr(
                subprocess,
                WINDOWS_NEW_PROCESS_GROUP_NAME,
                WINDOWS_NEW_PROCESS_GROUP_FLAG,
            )
        }
    return {"start_new_session": True}


def _kernel32() -> ctypes.WinDLL:
    kernel32 = ctypes.WinDLL(KERNEL32_LIBRARY_NAME, use_last_error=True)
    kernel32.CreateJobObjectW.restype = ctypes.c_void_p
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    kernel32.SetInformationJobObject.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_uint32,
    ]
    kernel32.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    kernel32.TerminateJobObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    return kernel32


@dataclass
class ProcessJail:
    """The child a jail holds and, on Windows, the Job object holding it and its descendants."""

    child: subprocess.Popen[bytes]
    job_handle: int | None = None

    def stop(self) -> None:
        """End the child and every descendant still in the jail; safe to call more than once."""
        if self.job_handle is not None:
            _terminate_job(self.job_handle)
            self.job_handle = None
        elif not is_windows():
            _stop_session(self.child.pid)
        if self.child.poll() is None:
            self.child.kill()
            self.child.wait()


def _terminate_job(job_handle: int) -> None:
    kernel32 = _kernel32()
    kernel32.TerminateJobObject(job_handle, WINDOWS_JOB_TERMINATED_EXIT_CODE)
    kernel32.CloseHandle(job_handle)


def _stop_session(session_id: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(session_id, signal.SIGKILL)


def _windows_job(child: subprocess.Popen[bytes]) -> int:
    kernel32 = _kernel32()
    job_handle = kernel32.CreateJobObjectW(None, None)
    if not job_handle:
        raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")
    limit_information = _ExtendedLimitInformation()
    limit_information.LimitFlags = WINDOWS_JOB_KILL_ON_CLOSE_FLAG
    is_limited = kernel32.SetInformationJobObject(
        job_handle,
        WINDOWS_JOB_EXTENDED_LIMIT_INFORMATION,
        ctypes.byref(limit_information),
        ctypes.sizeof(limit_information),
    )
    is_assigned = is_limited and kernel32.AssignProcessToJobObject(
        job_handle, int(child._handle)
    )
    if not is_assigned:
        error_code = ctypes.get_last_error()
        kernel32.CloseHandle(job_handle)
        raise OSError(error_code, "the child could not be put in a kill-on-close job")
    return job_handle


def jail(child: subprocess.Popen[bytes]) -> ProcessJail:
    """Hold a child started with ``jail_start_options``, before it reads its stdin.

    Args:
        child: The child process, still blocked on its stdin.

    Returns:
        The jail; call ``stop`` once the child's answer is read or its time is up.

    Raises:
        OSError: Windows refused to create or assign the job; the child is
            killed and its pipes closed first.
    """
    if not is_windows():
        return ProcessJail(child=child)
    try:
        return ProcessJail(child=child, job_handle=_windows_job(child))
    except OSError:
        child.kill()
        child.wait()
        for each_stream in (child.stdin, child.stdout, child.stderr):
            if each_stream is not None:
                with contextlib.suppress(OSError):
                    each_stream.close()
        raise


def restricted_arguments(all_arguments: list[str]) -> list[str]:
    """Return the argv that starts a child through the restricted launcher.

    Args:
        all_arguments: The child's own argv.

    Returns:
        The grader's interpreter, ``-I -S -B`` and the bytecode prefix, the
        launcher script, then the child's argv unchanged.
    """
    return [sys.executable, *ALL_CHILD_INTERPRETER_FLAGS, str(RESTRICTED_LAUNCHER_PATH), *all_arguments]


@dataclass
class _PipeRead:
    status: bytes = b""
    retained: bytearray = field(default_factory=bytearray)


def _read_head(stream: BinaryIO, pipe_read: _PipeRead, byte_limit: int) -> None:
    pipe_read.status = stream.read(LAUNCHER_STATUS_BYTE_COUNT)
    while each_chunk := stream.read(STDERR_CHUNK_BYTES):
        if len(pipe_read.retained) <= byte_limit:
            pipe_read.retained.extend(each_chunk[: byte_limit + 1 - len(pipe_read.retained)])


def _read_tail(stream: BinaryIO, pipe_read: _PipeRead, byte_limit: int) -> None:
    while each_chunk := stream.read(STDERR_CHUNK_BYTES):
        pipe_read.retained.extend(each_chunk)
        del pipe_read.retained[:-byte_limit]


def _write_all(stream: BinaryIO, request_bytes: bytes) -> None:
    with contextlib.suppress(OSError, ValueError):
        stream.write(LAUNCHER_GO_BYTE + request_bytes)
    with contextlib.suppress(OSError, ValueError):
        stream.close()


@dataclass(frozen=True)
class JailedRun:
    """What one jailed child left: its exit code when it ended in time, the head of its stdout and the tail of its stderr."""

    exit_code: int | None
    stdout_head: bytes
    is_stdout_complete: bool
    stderr_tail: bytes = b""
    is_stderr_complete: bool = False


def _started_reader(stream: BinaryIO | None, target: object, pipe_read: _PipeRead, byte_limit: int) -> threading.Thread | None:
    if stream is None:
        return None
    reader = threading.Thread(target=target, args=(stream, pipe_read, byte_limit), daemon=True)
    reader.start()
    return reader


def _finished_reader(reader: threading.Thread | None, stream: BinaryIO | None, timeout_seconds: float) -> bool:
    if reader is None or stream is None:
        return False
    reader.join(timeout_seconds)
    if reader.is_alive():
        return False
    with contextlib.suppress(OSError):
        stream.close()
    return True


def _started_jail(all_arguments: list[str], working_directory: os.PathLike[str] | str, all_environment: dict[str, str], should_keep_stderr: bool) -> ProcessJail:
    try:
        child = subprocess.Popen(
            restricted_arguments(all_arguments),
            cwd=working_directory,
            env=all_environment,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE if should_keep_stderr else subprocess.DEVNULL,
            **jail_start_options(),
        )
        return jail(child)
    except OSError as error:
        raise GradeIntegrityRunStop([f"a grading child could not start in its jail: {error}"]) from error


def run_jailed(
    all_arguments: list[str],
    working_directory: os.PathLike[str] | str,
    all_environment: dict[str, str],
    request_bytes: bytes,
    timeout_seconds: float,
    stdout_byte_limit: int,
    stderr_byte_limit: int | None = None,
) -> JailedRun:
    """Run one child restricted in a jail: write its request, read its stdout head, then stop the jail.

    ::

        make the child's temporary folder -> start the launcher -> jail -> write the go byte
        and the request -> wait up to the timeout -> stop the jail (ends every descendant,
        closes every inherited pipe) -> join the readers -> the stdout pipe must start
        with the launcher's ready byte -> remove the temporary folder, also after a raise

    Args:
        all_arguments: The child's argv.
        working_directory: The child's working directory.
        all_environment: The child's environment; ``TEMP`` and ``TMP`` are set to its own temporary folder.
        request_bytes: Everything the child reads on stdin.
        timeout_seconds: Seconds before the child and its descendants are stopped.
        stdout_byte_limit: Bytes of stdout kept after the ready byte; one more is kept to show an overflow.
        stderr_byte_limit: Bytes of stderr kept from its end, or None to send stderr to the null device.

    Returns:
        The exit code (None after a timeout), the stdout head without the
        ready byte, the stderr tail, and whether each reader reached the end
        of its pipe.

    Raises:
        GradeIntegrityRunStop: The launcher could not start, could not be
            jailed, or its stdout did not start with the ready byte, so the
            child may not have run restricted; or its temporary folder could
            not be created, labeled Low or removed.
    """
    with child_temporary_folder() as temporary_folder:
        child_environment = {
            **all_environment,
            **dict.fromkeys(ALL_CHILD_TEMP_VARIABLES, str(temporary_folder)),
        }
        return _run_in_jail(
            all_arguments, working_directory, child_environment, request_bytes, timeout_seconds, stdout_byte_limit, stderr_byte_limit
        )


def _run_in_jail(
    all_arguments: list[str],
    working_directory: os.PathLike[str] | str,
    all_environment: dict[str, str],
    request_bytes: bytes,
    timeout_seconds: float,
    stdout_byte_limit: int,
    stderr_byte_limit: int | None,
) -> JailedRun:
    should_keep_stderr = stderr_byte_limit is not None
    process_jail = _started_jail(all_arguments, working_directory, all_environment, should_keep_stderr)
    child = process_jail.child
    stdout_read = _PipeRead()
    stderr_read = _PipeRead()
    stdout_reader = _started_reader(child.stdout, _read_head, stdout_read, stdout_byte_limit)
    stderr_reader = _started_reader(child.stderr, _read_tail, stderr_read, stderr_byte_limit or 0)
    writer = threading.Thread(target=_write_all, args=(child.stdin, request_bytes), daemon=True)
    writer.start()
    try:
        exit_code: int | None = child.wait(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        exit_code = None
    finally:
        process_jail.stop()
    is_stdout_complete = _finished_reader(stdout_reader, child.stdout, timeout_seconds)
    is_stderr_complete = _finished_reader(stderr_reader, child.stderr, timeout_seconds)
    writer.join(timeout_seconds)
    if stdout_read.status != LAUNCHER_READY_BYTE:
        raise GradeIntegrityRunStop(
            [f"a grading child's launcher wrote {stdout_read.status!r}, not its ready byte: it may not have run restricted"]
        )
    return JailedRun(
        exit_code=exit_code,
        stdout_head=bytes(stdout_read.retained),
        is_stdout_complete=is_stdout_complete,
        stderr_tail=bytes(stderr_read.retained),
        is_stderr_complete=is_stderr_complete,
    )
