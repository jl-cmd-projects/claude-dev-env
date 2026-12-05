"""Hash the fixture tree, guard a harness's trials against fixture changes, and copy it per trial.

The hash is SHA-256 over the fixture's files in sorted relative-path order.
Each POSIX relative path and each file's bytes enter with an 8-byte length
first. Interpreter caches are left out of both the hash and the copy.

Newline rule, so a Windows checkout with ``core.autocrlf=true`` hashes alike::

    b"A = 1\r\n"  decodes as UTF-8  ->  hashed as b"A = 1\n"
    b"\xff\r\n"   not UTF-8         ->  hashed byte for byte

The copy keeps each file's bytes as they are on disk.
"""

from __future__ import annotations

import fnmatch
import hashlib
import logging
import shutil
import tempfile
from pathlib import Path

from token_table_support.config.constants import LINE_TERMINATOR, TEXT_ENCODING
from trial_support.config.constants import (
    ALL_FIXTURE_IGNORED_NAMES,
    FIXTURE_HASH_DIRECTORY_NAME,
    FIXTURE_HASH_SUFFIX,
    LENGTH_PREFIX_SIZE,
    TEXT_NEWLINE,
    WORKSPACE_PREFIX,
)
from trial_support.definitions import TrialRunFatal
from trial_support.platform_seam import remove_tree

logger = logging.getLogger(__name__)


def _is_ignored(relative_path: Path) -> bool:
    return any(
        fnmatch.fnmatch(each_part, each_pattern)
        for each_part in relative_path.parts
        for each_pattern in ALL_FIXTURE_IGNORED_NAMES
    )


def _fixture_files(fixture_directory: Path) -> list[tuple[str, Path]]:
    all_relative_files: list[tuple[str, Path]] = []
    for each_path in fixture_directory.rglob("*"):
        relative_path = each_path.relative_to(fixture_directory)
        if _is_ignored(relative_path):
            continue
        if each_path.is_symlink():
            raise TrialRunFatal(f"fixture/{relative_path.as_posix()}: is a symbolic link")
        if each_path.is_file():
            all_relative_files.append((relative_path.as_posix(), each_path))
    return sorted(all_relative_files)


def _newline_stable_bytes(file_path: Path) -> bytes:
    file_bytes = file_path.read_bytes()
    try:
        file_bytes.decode(TEXT_ENCODING)
    except UnicodeDecodeError:
        return file_bytes
    return file_bytes.replace(b"\r\n", b"\n")


def fixture_tree_hash(fixture_directory: Path) -> str:
    """Return the hex SHA-256 of the fixture's relative paths and file bytes.

    A file that decodes as UTF-8 enters with each CRLF read as LF. Any
    other file enters byte for byte.

    Args:
        fixture_directory: The fixture tree to hash.

    Returns:
        64 lowercase hex digits.

    Raises:
        TrialRunFatal: The fixture is missing, holds a symbolic link, or a file
            cannot be read.
    """
    if not fixture_directory.is_dir():
        raise TrialRunFatal(f"{fixture_directory.name}: fixture directory is missing")
    try:
        all_fields = [
            each_field
            for each_name, each_path in _fixture_files(fixture_directory)
            for each_field in (each_name.encode(TEXT_ENCODING), _newline_stable_bytes(each_path))
        ]
    except OSError as error:
        raise TrialRunFatal(f"fixture: cannot be read ({error})") from error
    digest = hashlib.sha256()
    for each_field in all_fields:
        digest.update(len(each_field).to_bytes(LENGTH_PREFIX_SIZE, "big"))
        digest.update(each_field)
    return digest.hexdigest()


def fixture_hash_path(eval_root: Path, harness: str) -> Path:
    """Return the file that stores the fixture hash every trial of a harness ran on.

    Args:
        eval_root: The eval root.
        harness: The harness name.

    Returns:
        ``fixture_hashes/<harness>.sha256`` under the eval root.
    """
    return eval_root / FIXTURE_HASH_DIRECTORY_NAME / (harness + FIXTURE_HASH_SUFFIX)


def guard_fixture_hash(eval_root: Path, harness: str, current_hash: str, has_earlier_trials: bool) -> None:
    """Refuse a run whose fixture differs from the one a harness's earlier trials used.

    Args:
        eval_root: The eval root.
        harness: The harness whose trials the run appends.
        current_hash: The fixture hash of this run.
        has_earlier_trials: Whether the manifest already holds rows of the harness.

    Raises:
        TrialRunFatal: The stored hash differs, is unreadable, or is absent
            although earlier trials exist.
    """
    hash_path = fixture_hash_path(eval_root, harness)
    if not hash_path.exists():
        if has_earlier_trials:
            raise TrialRunFatal(f"{hash_path.name}: earlier {harness} trials exist but no fixture hash is stored")
        return
    try:
        stored_hash = hash_path.read_text(encoding=TEXT_ENCODING).strip()
    except (OSError, UnicodeDecodeError) as error:
        raise TrialRunFatal(f"{hash_path.name}: cannot be read ({error})") from error
    if stored_hash != current_hash:
        raise TrialRunFatal(
            f"{hash_path.name}: fixture hash {current_hash} differs from {stored_hash} stored beside"
            f" earlier {harness} trials; refusing to append trials"
        )


def store_fixture_hash(eval_root: Path, harness: str, current_hash: str) -> None:
    """Store the fixture hash before a harness's first trial is committed.

    Creates the file exclusively, so a concurrent runner cannot replace it;
    when the file already exists, checks the stored hash instead.

    Args:
        eval_root: The eval root.
        harness: The harness whose trial is about to be committed.
        current_hash: The fixture hash of this run.

    Raises:
        TrialRunFatal: The file cannot be written, or a stored hash differs.
    """
    hash_path = fixture_hash_path(eval_root, harness)
    try:
        hash_path.parent.mkdir(parents=True, exist_ok=True)
        with hash_path.open("x", encoding=TEXT_ENCODING, newline=TEXT_NEWLINE) as hash_file:
            hash_file.write(current_hash + LINE_TERMINATOR)
        return
    except FileExistsError:
        guard_fixture_hash(eval_root, harness, current_hash, has_earlier_trials=True)
    except OSError as error:
        raise TrialRunFatal(f"{hash_path.name}: cannot be written ({error})") from error


def copy_fixture(fixture_directory: Path) -> Path:
    """Copy the fixture into a new private temporary workspace.

    Args:
        fixture_directory: The fixture tree to copy.

    Returns:
        The workspace directory, which only this trial uses.

    Raises:
        OSError: The copy failed; the partial workspace is removed first.
    """
    workspace = Path(tempfile.mkdtemp(prefix=WORKSPACE_PREFIX))
    try:
        shutil.copytree(
            fixture_directory,
            workspace,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns(*ALL_FIXTURE_IGNORED_NAMES),
        )
    except OSError:
        remove_workspace(workspace)
        raise
    return workspace


def remove_workspace(workspace: Path) -> None:
    """Delete a trial workspace, logging a warning when it cannot be removed.

    Read-only files, such as Git pack files a session created, are made
    writable and removed.

    Args:
        workspace: A directory from ``copy_fixture``.
    """
    try:
        remove_tree(workspace)
    except OSError as error:
        logger.warning("workspace %s could not be removed: %s", workspace, error)
