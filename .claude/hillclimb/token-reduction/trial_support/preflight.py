"""Check the manifest's framing and hold one advisory lock per arm before any session starts.

::

    trials.jsonl     UTF-8, LF only, every line ends with "\n", each row passes the table builder
    run lock         <system temp>/token-reduction-<harness>-<arm>.lock, taken without waiting
    orphan records   a file under usage_records/<harness>/<arm>/ that no manifest row names
                     is removed under the lock, so a killed commit cannot block the table builder

A second runner of the same arm on the same machine finds the lock held and
stops before its first launch.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

from token_table_support.config.constants import (
    CARRIAGE_RETURN,
    LINE_TERMINATOR,
    MANIFEST_FILE_NAME,
    NEW_FILE_MODE_BEFORE_UMASK,
    RECORDS_DIRECTORY_NAME,
    TEXT_ENCODING,
)
from trial_support.config.constants import RUN_LOCK_TEMPLATE
from trial_support.definitions import Arm, TrialRunFatal
from trial_support.manifest import TrialKey, records_relative_path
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


def remove_orphan_records(eval_root: Path, arm: Arm, all_keys: set[TrialKey]) -> list[str]:
    """Remove every file under the arm's records folder that no manifest row names.

    Call it only while holding the arm's run lock. Symbolic links stay for the
    table builder to refuse.

    Args:
        eval_root: The eval root.
        arm: The arm being run.
        all_keys: Keys from ``manifest.manifest_keys``.

    Returns:
        The removed paths relative to the eval root, sorted.

    Raises:
        TrialRunFatal: An orphan file cannot be removed.
    """
    arm_directory = eval_root / RECORDS_DIRECTORY_NAME / arm.harness / arm.arm
    if arm_directory.is_symlink() or not arm_directory.is_dir():
        return []
    all_referenced = {
        records_relative_path(arm, each_task_id, each_trial_id)
        for each_harness, each_arm_name, each_task_id, each_trial_id in all_keys
        if (each_harness, each_arm_name) == (arm.harness, arm.arm)
    }
    all_removed: list[str] = []
    for each_path in sorted(arm_directory.rglob("*")):
        relative_name = each_path.relative_to(eval_root).as_posix()
        if each_path.is_symlink() or not each_path.is_file() or relative_name in all_referenced:
            continue
        try:
            each_path.unlink()
        except OSError as error:
            raise TrialRunFatal(f"{relative_name}: cannot remove orphan records file ({error})") from error
        all_removed.append(relative_name)
    return all_removed


@contextmanager
def held_run_locks(lock_directory: Path, all_arms: list[Arm]) -> Iterator[list[Path]]:
    """Hold every named arm's advisory lock for the duration of the block, taken in the order given.

    Args:
        lock_directory: Directory of the lock files.
        all_arms: The arms being run.

    Yields:
        The lock file paths.

    Raises:
        TrialRunFatal: A lock file cannot be opened, or another runner holds one; locks already taken are released.
    """
    with ExitStack() as all_held_locks:
        yield [all_held_locks.enter_context(held_run_lock(lock_directory, each_arm)) for each_arm in all_arms]
