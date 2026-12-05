"""Run one edit task's check command in its own process group and stop what it leaves.

::

    platform  start option                 on timeout                       after a timely exit
    Linux     start_new_session=True       os.killpg(pid, SIGKILL)          os.killpg(pid, SIGKILL)
    Windows   new process group flag       taskkill /T /F /PID <pid>,       nothing
                                           else Popen.kill

``taskkill`` runs as an argv list with no shell. It cannot find the children
of a process that has exited, so no tree kill runs after a timely exit.
Tests replace ``is_windows`` to drive the Windows branch on Linux.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

from grade_support.config.constants import (
    ALL_TREE_KILL_WORDS,
    CHECK_PATH_FALLBACK,
    NO_BYTECODE_FLAG,
    TREE_KILL_TIMEOUT_SECONDS,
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


def run_check_command(all_arguments: list[str], workspace_path: Path, timeout_seconds: float) -> bool:
    """Run one check command and report whether it exited 0 in time.

    Args:
        all_arguments: The argv list, its program already resolved.
        workspace_path: The working directory.
        timeout_seconds: Seconds before the command and what it started are killed.

    Returns:
        Whether the command exited 0 before the timeout; a start failure counts as no.
    """
    check_environment = {
        "PATH": os.environ.get("PATH", CHECK_PATH_FALLBACK),
        "PYTHONDONTWRITEBYTECODE": NO_BYTECODE_FLAG,
    }
    try:
        check_process = subprocess.Popen(
            all_arguments,
            cwd=workspace_path,
            env=check_environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **_group_options(),
        )
    except OSError:
        return False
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
