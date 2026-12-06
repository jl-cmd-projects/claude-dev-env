"""Hold a child and every process it starts, and end them all when the grader is done with the child.

::

    platform  start option                after Popen, before the child reads stdin   stop
    Windows   new process group flag      assign to a kill-on-close Job object         TerminateJobObject, close
    Linux     start_new_session=True      nothing                                      os.killpg(pid, SIGKILL)

A Windows grandchild stays in the job. Stopping the jail ends it and
closes every pipe handle it inherited. A pipe read then reaches its end, so
the grader never waits on a descendant. The child runs no production code
before it reads its stdin. The parent writes stdin only after the jail holds
the child. A Linux grandchild that calls ``setsid`` leaves the session.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import signal
import subprocess
import sys
import threading
from dataclasses import dataclass
from typing import BinaryIO

from grade_support.config.constants import (
    KERNEL32_LIBRARY_NAME,
    STDERR_CHUNK_BYTES,
    WINDOWS_JOB_EXTENDED_LIMIT_INFORMATION,
    WINDOWS_JOB_KILL_ON_CLOSE_FLAG,
    WINDOWS_JOB_TERMINATED_EXIT_CODE,
    WINDOWS_NEW_PROCESS_GROUP_FLAG,
    WINDOWS_NEW_PROCESS_GROUP_NAME,
    WINDOWS_PLATFORM,
)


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


def _read_head(stream: BinaryIO, retained: bytearray, byte_limit: int) -> None:
    while each_chunk := stream.read(STDERR_CHUNK_BYTES):
        if len(retained) <= byte_limit:
            retained.extend(each_chunk[: byte_limit + 1 - len(retained)])


def _write_all(stream: BinaryIO, request_bytes: bytes) -> None:
    with contextlib.suppress(OSError, ValueError):
        stream.write(request_bytes)
    with contextlib.suppress(OSError, ValueError):
        stream.close()


@dataclass(frozen=True)
class JailedRun:
    """What one jailed child left: its exit code when it ended in time, and the head of its stdout."""

    exit_code: int | None
    stdout_head: bytes
    is_stdout_complete: bool


def run_jailed(
    all_arguments: list[str],
    working_directory: os.PathLike[str] | str,
    all_environment: dict[str, str],
    request_bytes: bytes,
    timeout_seconds: float,
    stdout_byte_limit: int,
) -> JailedRun:
    """Run one child in a jail: write its request, read its stdout head, then stop the jail.

    ::

        start (stderr to the null device) -> jail -> write request -> wait up to the timeout
        -> stop the jail (ends every descendant, closes every inherited pipe) -> join the reader

    Args:
        all_arguments: The child's argv.
        working_directory: The child's working directory.
        all_environment: The child's whole environment.
        request_bytes: Everything the child reads on stdin.
        timeout_seconds: Seconds before the child and its descendants are stopped.
        stdout_byte_limit: Bytes of stdout kept; one more is kept to show an overflow.

    Returns:
        The exit code (None after a timeout), the stdout head, and whether
        the reader reached the end of the pipe.

    Raises:
        OSError: The child could not start or could not be jailed.
    """
    child = subprocess.Popen(
        all_arguments,
        cwd=working_directory,
        env=all_environment,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        **jail_start_options(),
    )
    process_jail = jail(child)
    retained = bytearray()
    reader = threading.Thread(
        target=_read_head, args=(child.stdout, retained, stdout_byte_limit), daemon=True
    )
    writer = threading.Thread(
        target=_write_all, args=(child.stdin, request_bytes), daemon=True
    )
    reader.start()
    writer.start()
    try:
        exit_code: int | None = child.wait(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        exit_code = None
    finally:
        process_jail.stop()
    reader.join(timeout_seconds)
    writer.join(timeout_seconds)
    is_complete = not reader.is_alive()
    with contextlib.suppress(OSError):
        child.stdout.close()
    return JailedRun(
        exit_code=exit_code, stdout_head=bytes(retained), is_stdout_complete=is_complete
    )
