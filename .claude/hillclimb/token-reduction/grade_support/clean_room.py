"""Build the clean room an edit task's check runs in, and list workspace changes outside production code.

::

    pristine fixture  ->  copied whole, caches left out
    workspace         ->  only the production_paths trees, regular files only
                          a production path reached through a symbolic link: nothing copied
                          a symbolic link inside the tree: skipped, never followed
                          __pycache__ and *.pyc: skipped
    clean room        =  pristine tests and root files + the session's production code
    lock_clean_room   ->  every file mode 0o444 and directory mode 0o555, symbolic links untouched
    discard           ->  modes restored to 0o644 and 0o755, then the tree removed

So a session that rewrites ``tests/``, adds a package at the workspace root,
or links files from outside the workspace cannot change what the check runs.
``bytecode_cache_reasons`` names each ``__pycache__`` directory and ``*.pyc``
file under the production paths; the grader runs it before and after the check.
``watched_fingerprints`` and ``changed_watch_reasons`` name every pristine
fixture or grader file the check added, removed or changed;
``site_fingerprints`` does the same for each top-level entry of the site
directories, where a planted ``.pth`` file would land.
"""

from __future__ import annotations

import filecmp
import fnmatch
import hashlib
import logging
import os
import shutil
import site
import stat
import sysconfig
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

from grade_support.config.constants import (
    ALL_BYTECODE_NAME_PATTERNS,
    ALL_CACHE_NAME_PATTERNS,
    ALL_REFUSED_PATH_SEGMENTS,
    ALL_SITE_PATH_KEYS,
    CLEAN_ROOM_PREFIX,
    LINK_KIND,
    OTHER_KIND,
    PRODUCTION_PATHS_KEY,
    READ_ONLY_DIRECTORY_MODE,
    READ_ONLY_FILE_MODE,
    REGULAR_FILE_KIND,
    SITE_ENTRY_MARK,
    WATCHED_LINK_MARK,
    WINDOWS_PATH_SEPARATOR,
    WRITABLE_DIRECTORY_MODE,
    WRITABLE_FILE_MODE,
)
from grade_support.input_errors import GradeInputRunFatal
from trial_support.platform_seam import remove_tree

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TreeEntry:
    kind: str
    entry_path: Path

def _require_relative_path(candidate: object) -> str:
    if not isinstance(candidate, str):
        raise GradeInputRunFatal(f"{PRODUCTION_PATHS_KEY} entry {candidate!r} is not a string")
    if WINDOWS_PATH_SEPARATOR in candidate:
        raise GradeInputRunFatal(f"{PRODUCTION_PATHS_KEY} entry {candidate!r} is not a forward-slash relative path")
    if PurePosixPath(candidate).is_absolute() or PureWindowsPath(candidate).is_absolute() or PureWindowsPath(candidate).drive:
        raise GradeInputRunFatal(f"{PRODUCTION_PATHS_KEY} entry {candidate!r} is absolute")
    if any(each_segment in ALL_REFUSED_PATH_SEGMENTS for each_segment in candidate.split("/")):
        raise GradeInputRunFatal(f"{PRODUCTION_PATHS_KEY} entry {candidate!r} has an empty, '.' or '..' segment")
    return candidate


def require_production_paths(candidate: object) -> tuple[str, ...]:
    """Return the production paths as a tuple, refusing anything that could leave the workspace.

    Args:
        candidate: The ``production_paths`` value from ``tasks.json``.

    Returns:
        The relative POSIX paths.

    Raises:
        GradeInputRunFatal: The value is not a nonempty list of relative paths
            without empty, ``.`` or ``..`` segments.
    """
    if not isinstance(candidate, (list, tuple)) or not candidate:
        raise GradeInputRunFatal(f"{PRODUCTION_PATHS_KEY} must be a nonempty list of relative paths")
    return tuple(_require_relative_path(each_path) for each_path in candidate)


def is_cache_path(relative_path: PurePosixPath) -> bool:
    """Report whether a relative path lies in an interpreter cache the clean room leaves out.

    Args:
        relative_path: A path relative to a tree root.

    Returns:
        True when a part matches ``__pycache__``, ``*.pyc`` or ``.pytest_cache``.
    """
    return any(
        fnmatch.fnmatch(each_part, each_pattern)
        for each_part in relative_path.parts
        for each_pattern in ALL_CACHE_NAME_PATTERNS
    )


def _entry_kind(entry_path: Path) -> str:
    mode = entry_path.lstat().st_mode
    if stat.S_ISLNK(mode):
        return LINK_KIND
    return REGULAR_FILE_KIND if stat.S_ISREG(mode) else OTHER_KIND


def _walked_entries(tree_root: Path, directory_path: Path, all_names: list[str]) -> dict[str, TreeEntry]:
    all_entries: dict[str, TreeEntry] = {}
    for each_name in all_names:
        entry_path = directory_path / each_name
        relative_path = PurePosixPath(entry_path.relative_to(tree_root).as_posix())
        if not is_cache_path(relative_path):
            all_entries[relative_path.as_posix()] = TreeEntry(_entry_kind(entry_path), entry_path)
    return all_entries


def _tree_entries(tree_root: Path) -> dict[str, TreeEntry]:
    all_entries: dict[str, TreeEntry] = {}
    for each_directory, each_directory_names, each_file_names in os.walk(tree_root, followlinks=False):
        directory_path = Path(each_directory)
        each_directory_names[:] = [
            each_name for each_name in each_directory_names if not is_cache_path(PurePosixPath(each_name))
        ]
        all_linked_directories = [
            each_name for each_name in each_directory_names if (directory_path / each_name).is_symlink()
        ]
        all_entries.update(_walked_entries(tree_root, directory_path, [*all_linked_directories, *each_file_names]))
    return all_entries


def _reached_without_links(workspace_path: Path, production_path: str) -> bool:
    current_path = workspace_path
    for each_part in PurePosixPath(production_path).parts:
        current_path = current_path / each_part
        if current_path.is_symlink():
            return False
    return current_path.exists()


def _remove_entry(entry_path: Path) -> None:
    if entry_path.is_symlink() or entry_path.is_file():
        entry_path.unlink()
    elif entry_path.is_dir():
        remove_tree(entry_path)


def _overlay(clean_room: Path, workspace_path: Path, production_path: str) -> None:
    _remove_entry(clean_room / production_path)
    if not _reached_without_links(workspace_path, production_path):
        return
    source_root = workspace_path / production_path
    if _entry_kind(source_root) == REGULAR_FILE_KIND:
        (clean_room / production_path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_root, clean_room / production_path)
        return
    for each_relative, each_entry in _tree_entries(source_root).items():
        if each_entry.kind != REGULAR_FILE_KIND:
            continue
        destination_path = clean_room / production_path / each_relative
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(each_entry.entry_path, destination_path)


def _tree_paths(tree_root: Path) -> tuple[list[Path], list[Path]]:
    all_directories: list[Path] = []
    all_files: list[Path] = []
    for each_directory, _, each_file_names in os.walk(tree_root, followlinks=False):
        all_directories.append(Path(each_directory))
        all_files.extend(Path(each_directory) / each_name for each_name in each_file_names)
    return all_directories, all_files


def _set_tree_modes(tree_root: Path, file_mode: int, directory_mode: int) -> None:
    all_directories, all_files = _tree_paths(tree_root)
    for each_file_path in all_files:
        if not each_file_path.is_symlink():
            os.chmod(each_file_path, file_mode)
    for each_directory_path in reversed(all_directories):
        if not each_directory_path.is_symlink():
            os.chmod(each_directory_path, directory_mode)


def lock_clean_room(clean_room: Path) -> None:
    """Make every file and directory of a clean room read-only before the check runs.

    Symbolic links are left alone, so no mode change reaches a path outside
    the clean room. On Windows a directory's read-only bit does not stop file
    creation, so ``bytecode_cache_reasons`` also runs after the check.

    Args:
        clean_room: A directory from ``build_clean_room``.

    Raises:
        OSError: A mode could not be changed.
    """
    _set_tree_modes(clean_room, READ_ONLY_FILE_MODE, READ_ONLY_DIRECTORY_MODE)


def _is_bytecode_name(entry_name: str) -> bool:
    return any(fnmatch.fnmatch(entry_name, each_pattern) for each_pattern in ALL_BYTECODE_NAME_PATTERNS)


def _bytecode_paths(production_root: Path) -> list[Path]:
    if _is_bytecode_name(production_root.name):
        return [production_root] if production_root.exists() else []
    all_found: list[Path] = []
    for each_directory, each_directory_names, each_file_names in os.walk(production_root, followlinks=False):
        directory_path = Path(each_directory)
        all_found.extend(directory_path / each_name for each_name in [*each_directory_names, *each_file_names] if _is_bytecode_name(each_name))
        each_directory_names[:] = [each_name for each_name in each_directory_names if not _is_bytecode_name(each_name)]
    return all_found


def bytecode_cache_reasons(clean_room: Path, all_production_paths: Sequence[str]) -> list[str]:
    """List every ``__pycache__`` directory and ``*.pyc`` file under the production paths.

    Args:
        clean_room: A directory from ``build_clean_room``.
        all_production_paths: Relative paths the session may change.

    Returns:
        Sorted reasons ``<relative path>: bytecode cache under a production
        path``; empty when the production trees hold no bytecode.
    """
    all_reasons = [
        f"{each_path.relative_to(clean_room).as_posix()}: bytecode cache under a production path"
        for each_production_path in all_production_paths
        for each_path in _bytecode_paths(clean_room / each_production_path)
    ]
    return sorted(all_reasons)


def _entry_fingerprint(entry_path: Path) -> str:
    if entry_path.is_symlink():
        return hashlib.sha256(WATCHED_LINK_MARK + os.fsencode(os.readlink(entry_path))).hexdigest()
    return hashlib.sha256(entry_path.read_bytes()).hexdigest()


def watched_fingerprints(all_watched_paths: Sequence[Path]) -> dict[str, str]:
    """Return a SHA-256 for every file and link under the watched paths, caches included.

    The grader takes one before the check and one after. Any difference
    means the check wrote to the pristine fixture or to grader code, which
    the read-only clean room does not cover::

        before {"…/fixture/tests/check_pkg.py": "ab12…"}
        after  {"…/fixture/tests/check_pkg.py": "9f0c…"}   changed: the grade fails

    Args:
        all_watched_paths: Files and directories to fingerprint; a missing one is skipped.

    Returns:
        Each file or link path, as text, mapped to its digest.
    """
    all_fingerprints: dict[str, str] = {}
    for each_watched in all_watched_paths:
        if each_watched.is_file() or each_watched.is_symlink():
            all_fingerprints[str(each_watched)] = _entry_fingerprint(each_watched)
            continue
        for each_directory, each_directory_names, each_file_names in os.walk(each_watched, followlinks=False):
            for each_name in [*each_file_names, *each_directory_names]:
                each_path = Path(each_directory) / each_name
                if each_path.is_symlink() or each_path.is_file():
                    all_fingerprints[str(each_path)] = _entry_fingerprint(each_path)
    return all_fingerprints


def site_directories() -> tuple[Path, ...]:
    """Return the grader interpreter's site directories that exist.

    Returns:
        ``purelib``, ``platlib`` and the user site directory, without repeats.
    """
    all_paths = sysconfig.get_paths()
    all_candidates = [all_paths[each_key] for each_key in ALL_SITE_PATH_KEYS if each_key in all_paths]
    all_candidates.append(site.getusersitepackages())
    all_existing: list[Path] = []
    for each_candidate in all_candidates:
        each_path = Path(each_candidate)
        if each_path.is_dir() and each_path not in all_existing:
            all_existing.append(each_path)
    return tuple(all_existing)


def site_fingerprints(all_site_directories: Sequence[Path]) -> dict[str, str]:
    """Return the size, modification time and kind of every top-level entry of each site directory.

    ::

        site:C:/Python313/Lib/site-packages/planted.pth -> "18:1733400000000000000:file"

    Args:
        all_site_directories: From ``site_directories``.

    Returns:
        Each entry path, marked ``site:``, mapped to its stat text; a missing directory adds nothing.
    """
    all_fingerprints: dict[str, str] = {}
    for each_directory in all_site_directories:
        try:
            all_entries = list(os.scandir(each_directory))
        except OSError:
            continue
        for each_entry in all_entries:
            entry_stat = each_entry.stat(follow_symlinks=False)
            entry_kind = "directory" if each_entry.is_dir(follow_symlinks=False) else "file"
            all_fingerprints[SITE_ENTRY_MARK + each_entry.path] = f"{entry_stat.st_size}:{entry_stat.st_mtime_ns}:{entry_kind}"
    return all_fingerprints


def changed_watch_reasons(all_before: dict[str, str], all_after: dict[str, str]) -> list[str]:
    """Name every watched path the check added, removed or changed.

    Args:
        all_before: Fingerprints from before the check.
        all_after: Fingerprints from after the check.

    Returns:
        Sorted reasons ``<path>: changed during the check``; empty when nothing changed.
    """
    return sorted(
        f"{each_path}: changed during the check"
        for each_path in set(all_before) | set(all_after)
        if all_before.get(each_path) != all_after.get(each_path)
    )


def discard_clean_room(clean_room: Path) -> None:
    """Make a clean room writable again and delete it, logging a warning when it cannot be removed.

    Args:
        clean_room: A directory from ``build_clean_room``.
    """
    try:
        _set_tree_modes(clean_room, WRITABLE_FILE_MODE, WRITABLE_DIRECTORY_MODE)
        remove_tree(clean_room)
    except OSError as error:
        logger.warning("clean room %s could not be removed: %s", clean_room, error)


def build_clean_room(pristine_fixture_path: Path, workspace_path: Path, all_production_paths: Sequence[str]) -> Path:
    """Copy the pristine fixture to a new directory and lay the workspace's production trees over it.

    Args:
        pristine_fixture_path: The committed fixture tree.
        workspace_path: The trial workspace.
        all_production_paths: Relative paths whose workspace copies replace the fixture's.

    Returns:
        The clean room directory; the caller removes it.

    Raises:
        OSError: A copy failed; the partial clean room is removed first.
    """
    clean_room = Path(tempfile.mkdtemp(prefix=CLEAN_ROOM_PREFIX))
    try:
        shutil.copytree(
            pristine_fixture_path,
            clean_room,
            symlinks=True,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns(*ALL_CACHE_NAME_PATTERNS),
        )
        for each_production_path in all_production_paths:
            _overlay(clean_room, workspace_path, each_production_path)
    except OSError:
        discard_clean_room(clean_room)
        raise
    return clean_room


def _is_production(relative_path: str, all_production_paths: Sequence[str]) -> bool:
    return any(
        relative_path == each_path or relative_path.startswith(each_path + "/") for each_path in all_production_paths
    )


def _differs(workspace_entry: TreeEntry | None, fixture_entry: TreeEntry | None) -> bool:
    if workspace_entry is None or fixture_entry is None:
        return True
    if workspace_entry.kind != REGULAR_FILE_KIND or fixture_entry.kind != REGULAR_FILE_KIND:
        return True
    return not filecmp.cmp(workspace_entry.entry_path, fixture_entry.entry_path, shallow=False)


def paths_changed_outside(workspace_path: Path, pristine_fixture_path: Path, all_production_paths: Sequence[str]) -> list[str]:
    """List workspace paths outside the production paths that differ from the fixture.

    Args:
        workspace_path: The trial workspace.
        pristine_fixture_path: The committed fixture tree.
        all_production_paths: Relative paths the session is expected to change.

    Returns:
        Sorted relative POSIX paths of files added, removed or changed, and of
        any symbolic link or special file, interpreter caches left out.
    """
    all_workspace_entries = _tree_entries(workspace_path)
    all_fixture_entries = _tree_entries(pristine_fixture_path)
    return sorted(
        each_path
        for each_path in set(all_workspace_entries) | set(all_fixture_entries)
        if not _is_production(each_path, all_production_paths)
        and _differs(all_workspace_entries.get(each_path), all_fixture_entries.get(each_path))
    )
