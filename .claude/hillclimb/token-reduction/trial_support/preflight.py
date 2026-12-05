"""Check the manifest's framing and hold one advisory lock per arm before any session starts.

::

    trials.jsonl     UTF-8, LF only, every line ends with "\n", each row passes the table builder
    run lock         <system temp>/token-reduction-<harness>-<arm>.lock, taken without waiting

A second runner of the same arm on the same machine finds the lock held and
stops before its first launch.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from token_table_support.config.constants import (
    CARRIAGE_RETURN,
    LINE_TERMINATOR,
    MANIFEST_FILE_NAME,
    NEW_FILE_MODE_BEFORE_UMASK,
    TEXT_ENCODING,
)
from trial_support.config.constants import RUN_LOCK_TEMPLATE
from trial_support.definitions import Arm, TrialRunFatal
from trial_support.platform_seam import binary_open_flag, try_lock_exclusive, unlock


def require_manifest_framing(eval_root: Path) -> None:
    """Refuse a manifest that is not UTF-8, holds a carriage return, or lacks its final newline.

    Row schema is checked afterwards by ``manifest.manifest_keys``.

    Args:
        eval_root: The eval root holding ``trials.jsonl``.

    Raises:
        TrialRunFatal: The manifest is missing, unreadable or badly framed.
    """
    manifest_path = eval_root / MANIFEST_FILE_NAME
    try:
        manifest_text = manifest_path.read_bytes().decode(TEXT_ENCODING)
    except (OSError, UnicodeDecodeError) as error:
        raise TrialRunFatal(f"{MANIFEST_FILE_NAME}: cannot be read as UTF-8 ({error})") from error
    if CARRIAGE_RETURN in manifest_text:
        raise TrialRunFatal(f"{MANIFEST_FILE_NAME}: holds a carriage return; lines must end with LF only")
    if manifest_text and not manifest_text.endswith(LINE_TERMINATOR):
        raise TrialRunFatal(f"{MANIFEST_FILE_NAME}: does not end with a newline")


def run_lock_path(lock_directory: Path, arm: Arm) -> Path:
    """Return the advisory lock file of one arm.

    Args:
        lock_directory: The system temporary directory, or a test directory.
        arm: The arm being run.

    Returns:
        ``token-reduction-<harness>-<arm>.lock`` under ``lock_directory``.
    """
    return lock_directory / RUN_LOCK_TEMPLATE.format(harness=arm.harness, arm=arm.arm)


@contextmanager
def held_run_lock(lock_directory: Path, arm: Arm) -> Iterator[Path]:
    """Hold the arm's advisory lock for the duration of the block.

    Args:
        lock_directory: Directory of the lock file.
        arm: The arm being run.

    Yields:
        The lock file path.

    Raises:
        TrialRunFatal: The lock file cannot be opened, or another runner holds it.
    """
    lock_path = run_lock_path(lock_directory, arm)
    try:
        descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT | binary_open_flag(), NEW_FILE_MODE_BEFORE_UMASK)
    except OSError as error:
        raise TrialRunFatal(f"{lock_path}: cannot open the run lock ({error})") from error
    try:
        if not try_lock_exclusive(descriptor):
            raise TrialRunFatal(f"{lock_path}: another runner of arm {arm.arm!r} holds the run lock")
        try:
            yield lock_path
        finally:
            unlock(descriptor)
    finally:
        os.close(descriptor)
