"""Keep every operating-system difference of the trial runner behind one seam.

::

    need             POSIX                  Windows
    manifest lock    fcntl.flock            msvcrt.locking, 1 byte at WINDOWS_LOCK_OFFSET, retried;
                                            the descriptor seeks there and back on each call
    arm run lock     flock, no waiting      msvcrt.locking, one attempt
    binary write     no flag                os.O_BINARY, so os.write keeps LF line ends
    launcher         which("claude")        which("claude"), then claude.cmd, claude.exe
    tree removal     clear read-only bit and retry a refused removal

Windows byte-range locks are mandatory. A lock at offset 0 would stop this
process from reading the manifest through a second handle while it holds
the lock. The locked byte therefore sits past any manifest length.
Tests replace ``is_windows`` to drive the Windows branches on Linux.
"""

from __future__ import annotations

import importlib
import inspect
import os
import shutil
import stat
import sys
import time
from collections.abc import Callable
from pathlib import Path

from trial_support.config.constants import (
    ALL_LOCK_BUSY_ERRNOS,
    ALL_WINDOWS_CLAUDE_NAMES,
    BINARY_OPEN_FLAG_NAME,
    CLAUDE_EXECUTABLE,
    LOCK_RETRY_SECONDS,
    ONEXC_PARAMETER_NAME,
    WINDOWS_LOCK_BYTE_COUNT,
    WINDOWS_LOCK_MODE_NAME,
    WINDOWS_LOCK_OFFSET,
    WINDOWS_PLATFORM,
    WINDOWS_UNLOCK_MODE_NAME,
)


def is_windows() -> bool:
    """Report whether the interpreter runs on Windows.

    Returns:
        True when ``sys.platform`` is ``win32``.
    """
    return sys.platform == WINDOWS_PLATFORM


def _windows_locking(descriptor: int, mode_name: str) -> None:
    locking_module = importlib.import_module("msvcrt")
    prior_position = os.lseek(descriptor, 0, os.SEEK_CUR)
    os.lseek(descriptor, WINDOWS_LOCK_OFFSET, os.SEEK_SET)
    try:
        locking_module.locking(descriptor, getattr(locking_module, mode_name), WINDOWS_LOCK_BYTE_COUNT)
    finally:
        os.lseek(descriptor, prior_position, os.SEEK_SET)


def _took_windows_lock(descriptor: int) -> bool:
    try:
        _windows_locking(descriptor, WINDOWS_LOCK_MODE_NAME)
    except OSError as error:
        if error.errno not in ALL_LOCK_BUSY_ERRNOS:
            raise
        return False
    return True


def lock_exclusive(descriptor: int) -> None:
    """Block until this process holds the exclusive manifest lock.

    Args:
        descriptor: An open descriptor of ``trials.jsonl``.

    Raises:
        OSError: The lock call failed for a reason other than another holder.
    """
    if not is_windows():
        posix_locking = importlib.import_module("fcntl")
        posix_locking.flock(descriptor, posix_locking.LOCK_EX)
        return
    while not _took_windows_lock(descriptor):
        time.sleep(LOCK_RETRY_SECONDS)


def try_lock_exclusive(descriptor: int) -> bool:
    """Take the exclusive lock when it is free, without waiting.

    Args:
        descriptor: An open descriptor of the lock file.

    Returns:
        True when this descriptor now holds the lock, False when another holds it.

    Raises:
        OSError: The lock call failed for a reason other than another holder.
    """
    if is_windows():
        return _took_windows_lock(descriptor)
    posix_locking = importlib.import_module("fcntl")
    try:
        posix_locking.flock(descriptor, posix_locking.LOCK_EX | posix_locking.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def unlock(descriptor: int) -> None:
    """Release the lock ``lock_exclusive`` took.

    Args:
        descriptor: The descriptor the lock was taken on.
    """
    if not is_windows():
        posix_locking = importlib.import_module("fcntl")
        posix_locking.flock(descriptor, posix_locking.LOCK_UN)
        return
    _windows_locking(descriptor, WINDOWS_UNLOCK_MODE_NAME)


def binary_open_flag() -> int:
    """Return ``os.O_BINARY`` where the platform defines it, else 0.

    Returns:
        The flag to add to every ``os.open`` of a file written with ``os.write``.
    """
    return getattr(os, BINARY_OPEN_FLAG_NAME, 0)


def resolve_claude() -> str | None:
    """Return the path of the ``claude`` launcher on ``PATH``.

    Returns:
        The resolved path, or None when no launcher is found.
    """
    all_names = (CLAUDE_EXECUTABLE, *ALL_WINDOWS_CLAUDE_NAMES) if is_windows() else (CLAUDE_EXECUTABLE,)
    for each_name in all_names:
        resolved_path = shutil.which(each_name)
        if resolved_path is not None:
            return resolved_path
    return None


def _clear_read_only_and_retry(removal_function: Callable[..., object], target_path: str, error_info: object) -> None:
    refused_error = error_info if isinstance(error_info, BaseException) else error_info[1]
    if removal_function not in (os.unlink, os.remove, os.rmdir):
        raise refused_error
    os.chmod(target_path, stat.S_IREAD | stat.S_IWRITE)
    removal_function(target_path)


def remove_tree(tree_path: Path) -> None:
    """Delete a directory tree, clearing the read-only bit on refused entries.

    Python 3.12 renamed the ``rmtree`` error callback to ``onexc``. Python 3.11
    has only ``onerror``, so the keyword follows what ``rmtree`` accepts.

    Args:
        tree_path: The tree to delete.

    Raises:
        OSError: An entry still cannot be removed, or the tree is missing.
    """
    if ONEXC_PARAMETER_NAME in inspect.signature(shutil.rmtree).parameters:
        shutil.rmtree(tree_path, onexc=_clear_read_only_and_retry)
    else:
        shutil.rmtree(tree_path, onerror=_clear_read_only_and_retry)
