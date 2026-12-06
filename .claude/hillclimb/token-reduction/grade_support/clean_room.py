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
``site_fingerprints`` does the same by content for each top-level entry of
the site directories, where a planted ``.pth`` file would land;
``library_fingerprints`` covers the files of the standard library and site
modules the grader loaded and the directories that hold them;
``interpreter_fingerprints`` covers by content every file a child can load
from the interpreter: the standard library and extension directories and the
interpreter's own files; ``room_fingerprints`` covers every entry of every
clean room, mode and links included. ``discard_clean_room`` gives the owner
full access to every entry of a room when Windows refuses a plain removal.
"""

from __future__ import annotations

import ctypes
import fnmatch
import hashlib
import logging
import os
import shutil
import site
import stat
import sys
import sysconfig
import tempfile
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

from trial_support.platform_seam import is_windows, remove_tree

from grade_support.config.constants import (
    ABSENT_ENTRY_MARK,
    ADVAPI32_LIBRARY_NAME,
    ALL_BYTECODE_NAME_PATTERNS,
    ALL_CACHE_NAME_PATTERNS,
    ALL_IMPORTABLE_SUFFIXES,
    ALL_INTERPRETER_LIBRARY_DIRECTORY_NAMES,
    ALL_INTERPRETER_SKIPPED_NAMES,
    ALL_REFUSED_PATH_SEGMENTS,
    ALL_SITE_PATH_KEYS,
    ALL_STANDARD_LIBRARY_PATH_KEYS,
    CLEAN_ROOM_PREFIX,
    DACL_SECURITY_INFORMATION,
    DIRECTORY_KIND,
    INTERPRETER_ENTRY_MARK,
    INTERPRETER_HASH_WORKER_COUNT,
    LINK_KIND,
    LISTING_MARK,
    LISTING_SEPARATOR,
    OTHER_KIND,
    OWNER_FULL_ACCESS_SDDL,
    PRODUCTION_PATHS_KEY,
    READ_ONLY_DIRECTORY_MODE,
    READ_ONLY_FILE_MODE,
    REGULAR_FILE_KIND,
    ROOM_ENTRY_MARK,
    SDDL_REVISION,
    SITE_ENTRY_MARK,
    VIRTUAL_ENVIRONMENT_FILE_NAME,
    WATCHED_LINK_MARK,
    WINDOWS_PATH_SEPARATOR,
    WRITABLE_DIRECTORY_MODE,
    WRITABLE_FILE_MODE,
)
from grade_support.input_errors import GradeInputRunFatal

logger = logging.getLogger(__name__)


class WorkspaceUnreadable(OSError):
    """A workspace production tree the grader could not read: the session's own content, so the grade fails."""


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


def _workspace_files(workspace_path: Path, production_path: str) -> list[tuple[str, bytes]]:
    source_root = workspace_path / production_path
    try:
        if not _reached_without_links(workspace_path, production_path):
            return []
        if _entry_kind(source_root) == REGULAR_FILE_KIND:
            return [("", source_root.read_bytes())]
        return [
            (each_relative, each_entry.entry_path.read_bytes())
            for each_relative, each_entry in _tree_entries(source_root).items()
            if each_entry.kind == REGULAR_FILE_KIND
        ]
    except OSError as error:
        raise WorkspaceUnreadable(f"{source_root}: {error}") from error


def _overlay(clean_room: Path, workspace_path: Path, production_path: str) -> None:
    all_files = _workspace_files(workspace_path, production_path)
    _remove_entry(clean_room / production_path)
    for each_relative, each_bytes in all_files:
        destination_path = clean_room / production_path / each_relative
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        destination_path.write_bytes(each_bytes)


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


def _content_fingerprint(entry_path: Path) -> str:
    entry_mode = entry_path.lstat().st_mode
    if stat.S_ISLNK(entry_mode):
        return f"{LINK_KIND}:{_entry_fingerprint(entry_path)}"
    if stat.S_ISDIR(entry_mode):
        return DIRECTORY_KIND
    if not stat.S_ISREG(entry_mode):
        return OTHER_KIND
    return f"{REGULAR_FILE_KIND}:{_entry_fingerprint(entry_path)}"


def _site_entry_fingerprint(site_entry: os.DirEntry[str]) -> str:
    if site_entry.is_dir(follow_symlinks=False):
        return DIRECTORY_KIND
    if site_entry.is_symlink() or site_entry.name.endswith(ALL_IMPORTABLE_SUFFIXES):
        return _content_fingerprint(Path(site_entry.path))
    entry_stat = site_entry.stat(follow_symlinks=False)
    return f"{REGULAR_FILE_KIND}:{entry_stat.st_size}:{entry_stat.st_mtime_ns}"


def site_fingerprints(all_site_directories: Sequence[Path]) -> dict[str, str]:
    """Return a fingerprint of every top-level entry of each site directory.

    A ``.pth`` or ``*customize.py`` file runs at every interpreter start, a
    top-level module runs on import, and a size and a modification time can
    be put back after an edit, so a top-level ``.pth`` file or importable
    file (``.py``, ``.pyc``, an extension module) is named by the SHA-256 of
    its bytes::

        site:C:/Python313/Lib/site-packages/planted.pth -> "file:9f0c…"
        site:C:/Python313/Lib/site-packages/pkg -> "directory"
        site:C:/Python313/Lib/site-packages/big.dll -> "file:20826112:1733400000000000000"

    Any other top-level file is named by its size and modification time.
    A module below the top level runs only when imported, so
    ``library_fingerprints`` covers the ones the grader loaded. Hashing
    every file below the site directories took 16 s per pass on a
    35,715-file user site.

    Args:
        all_site_directories: From ``site_directories``.

    Returns:
        Each path, marked ``site:``, mapped to its fingerprint; a missing directory adds nothing.
    """
    all_fingerprints: dict[str, str] = {}
    for each_directory in all_site_directories:
        try:
            all_entries = list(os.scandir(each_directory))
        except OSError:
            continue
        for each_entry in all_entries:
            all_fingerprints[SITE_ENTRY_MARK + each_entry.path] = _site_entry_fingerprint(each_entry)
    return all_fingerprints


@dataclass(frozen=True)
class LoadedLibrary:
    """The files of the standard library and site modules a grader process loaded, and the directories that hold them."""

    all_files: tuple[Path, ...]
    all_directories: tuple[Path, ...]


def _library_roots(all_site_directories: Sequence[Path]) -> set[str]:
    all_paths = sysconfig.get_paths()
    return {
        *(os.path.normcase(all_paths[each_key]) for each_key in ALL_STANDARD_LIBRARY_PATH_KEYS if each_key in all_paths),
        *(os.path.normcase(str(each_directory)) for each_directory in all_site_directories),
    }


def _is_under(file_text: str, all_library_roots: set[str]) -> bool:
    normalized_file = os.path.normcase(file_text)
    return any(normalized_file.startswith(each_root + os.sep) for each_root in all_library_roots)


def _module_files(loaded_module: object) -> list[str]:
    all_files = [getattr(loaded_module, "__file__", None), getattr(loaded_module, "__cached__", None)]
    return [each_file for each_file in all_files if isinstance(each_file, str)]


def loaded_library(all_site_directories: Sequence[Path]) -> LoadedLibrary:
    """Return the files and directories of every standard library or site module this process has loaded.

    These are the files a later grader run executes again: each module's
    source or extension file and its cached ``.pyc``. The grader takes the
    list once per grade and fingerprints it before the children and after,
    so a lazy import between the two cannot add a key.

    Args:
        all_site_directories: From ``site_directories``.

    Returns:
        The files under the ``stdlib`` and ``platstdlib`` directories or a site
        directory, and each directory holding a module file, sorted, without repeats.
    """
    all_library_roots = _library_roots(all_site_directories)
    all_files = {
        Path(each_file)
        for each_module in list(sys.modules.values())
        for each_file in _module_files(each_module)
        if _is_under(each_file, all_library_roots)
    }
    all_directories = {
        each_file.parent for each_file in all_files if not is_cache_path(PurePosixPath(each_file.parent.name))
    }
    return LoadedLibrary(all_files=tuple(sorted(all_files)), all_directories=tuple(sorted(all_directories)))


def library_fingerprints(library: LoadedLibrary) -> dict[str, str]:
    """Return the bytes of every loaded module file and the entry names of every directory holding one.

    A ``.pyc`` or extension module planted beside a loaded module changes the
    directory listing. A ``.pyc`` rewritten in place changes its bytes. A file
    missing before and present after adds a key::

        C:/Python313/Lib/__pycache__/json.cpython-313.pyc -> "ab12…"
        listing:C:/Python313/Lib/json -> "9f0c…"

    Args:
        library: From ``loaded_library``.

    Returns:
        Each existing file's path mapped to its SHA-256, and each directory,
        marked ``listing:``, mapped to the SHA-256 of its sorted entry names.
    """
    all_fingerprints = watched_fingerprints([each_file for each_file in library.all_files if each_file.exists()])
    for each_directory in library.all_directories:
        try:
            all_names = sorted(os.listdir(each_directory))
        except OSError:
            continue
        listing_bytes = LISTING_SEPARATOR.join(os.fsencode(each_name) for each_name in all_names)
        all_fingerprints[LISTING_MARK + str(each_directory)] = hashlib.sha256(listing_bytes).hexdigest()
    return all_fingerprints


@dataclass(frozen=True)
class InterpreterTree:
    """The interpreter files a grading child can load: whole trees, one directory's own files, single files, and directories left out."""

    all_tree_roots: tuple[Path, ...]
    all_file_directories: tuple[Path, ...]
    all_single_files: tuple[Path, ...]
    all_skipped_directories: tuple[Path, ...]


def _unique_existing(all_candidates: Sequence[Path]) -> tuple[Path, ...]:
    all_kept: list[Path] = []
    for each_candidate in all_candidates:
        if each_candidate.is_dir() and each_candidate not in all_kept:
            all_kept.append(each_candidate)
    return tuple(all_kept)


def interpreter_tree() -> InterpreterTree:
    """Return the interpreter files a ``-I -S -B`` child of this interpreter can load.

    The children's import finder never admits a site directory, and the
    ``pycache_prefix`` keeps every ``.pyc`` file out. A venv's ``pyvenv.cfg``
    is read even under ``-I``. The executable's own folder is not walked:
    under a Linux distribution interpreter it is ``/usr/bin``::

        C:/Python313/Lib              whole tree, __pycache__ and site-packages left out
        C:/Python313/DLLs             whole tree
        C:/Python313                  its own files: python.exe, python313.dll, a ._pth file
        <executable>                  the file and the file it links to
        <venv>/pyvenv.cfg             beside the executable, one folder up, and in the prefix

    Returns:
        The trees to walk, the base prefix whose own files count, the single
        files, and the directories left out.
    """
    all_paths = sysconfig.get_paths()
    base_prefix = Path(sys.base_prefix)
    all_tree_candidates = [
        *(Path(all_paths[each_key]) for each_key in ALL_STANDARD_LIBRARY_PATH_KEYS if each_key in all_paths),
        *(base_prefix / each_name for each_name in ALL_INTERPRETER_LIBRARY_DIRECTORY_NAMES),
    ]
    executable_path = Path(sys.executable)
    all_configuration_folders = [executable_path.parent, executable_path.parent.parent, Path(sys.prefix)]
    all_single_candidates = [
        executable_path,
        executable_path.resolve(),
        *(each_folder / VIRTUAL_ENVIRONMENT_FILE_NAME for each_folder in all_configuration_folders),
    ]
    return InterpreterTree(
        all_tree_roots=_unique_existing(all_tree_candidates),
        all_file_directories=_unique_existing([base_prefix]),
        all_single_files=tuple(dict.fromkeys(all_single_candidates)),
        all_skipped_directories=site_directories(),
    )


def _interpreter_tree_files(tree_root: Path, all_skipped: set[str]) -> list[Path]:
    all_files: list[Path] = []
    for each_directory, each_directory_names, each_file_names in os.walk(tree_root, followlinks=False):
        each_directory_names[:] = sorted(
            each_name
            for each_name in each_directory_names
            if each_name not in ALL_INTERPRETER_SKIPPED_NAMES
            and os.path.normcase(os.path.join(each_directory, each_name)) not in all_skipped
        )
        all_files.extend(Path(each_directory) / each_name for each_name in each_file_names)
    return all_files


def _direct_files(directory_path: Path) -> list[Path]:
    return [each_path for each_path in directory_path.iterdir() if each_path.is_file() or each_path.is_symlink()]


def interpreter_fingerprints(tree: InterpreterTree) -> dict[str, str]:
    """Return the SHA-256 of every file a grading child can load from the interpreter, and each one's absence.

    A file edited with its size and modification time put back still
    changes its digest, and a file planted anywhere in a tree adds a key::

        interpreter:C:/Python313/Lib/unittest/__init__.py -> "ab12…"
        interpreter:C:/pyvenv.cfg -> "absent"

    Hashing the whole tree of a 2,356-file standard library took 0.20 s per
    pass on one thread and 0.09 s on four, on Windows with a warm cache, so
    four threads hash it.

    Args:
        tree: From ``interpreter_tree``.

    Returns:
        Each file, marked ``interpreter:``, mapped to its digest; a single
        file that does not exist mapped to ``absent``.

    Raises:
        OSError: A file could not be read.
    """
    all_skipped = {os.path.normcase(str(each_path)) for each_path in tree.all_skipped_directories}
    all_files = [
        *(each_file for each_root in tree.all_tree_roots for each_file in _interpreter_tree_files(each_root, all_skipped)),
        *(each_file for each_directory in tree.all_file_directories for each_file in _direct_files(each_directory)),
        *(each_file for each_file in tree.all_single_files if each_file.is_file() or each_file.is_symlink()),
    ]
    with ThreadPoolExecutor(INTERPRETER_HASH_WORKER_COUNT) as hash_pool:
        all_digests = list(hash_pool.map(_entry_fingerprint, all_files))
    all_fingerprints = {
        INTERPRETER_ENTRY_MARK + str(each_file): each_digest for each_file, each_digest in zip(all_files, all_digests, strict=True)
    }
    for each_file in tree.all_single_files:
        all_fingerprints.setdefault(INTERPRETER_ENTRY_MARK + str(each_file), ABSENT_ENTRY_MARK)
    return all_fingerprints


def _room_entry_fingerprint(entry_path: Path) -> str:
    return f"{oct(entry_path.lstat().st_mode)}:{_content_fingerprint(entry_path)}"


def room_fingerprints(all_clean_rooms: Sequence[Path]) -> dict[str, str]:
    """Return the mode and content of every entry of each clean room, links included, and each directory's listing.

    The check runs submitted code with the grader's user rights, so a
    read-only mode bit does not stop it from writing to a sibling room. A
    walk that does not follow links lists a directory link without entering
    it, so each name a directory holds is fingerprinted by ``lstat``, a link
    by its target, and each directory also by its sorted entry names. The
    grader compares these before the children, after the check and after the
    oracle::

        room:/tmp/token-reduction-grade-x/ledgerflow/ingest/parser.py -> "0o100444:file:ab12…"
        room:/tmp/token-reduction-grade-x/ledgerflow/linked -> "0o120777:link:9f0c…"

    Args:
        all_clean_rooms: Clean rooms from ``build_clean_room``.

    Returns:
        Each path, marked ``room:``, mapped to its mode, its kind and its digest;
        each directory, marked ``listing:``, mapped to the digest of its names.
    """
    all_fingerprints: dict[str, str] = {}
    for each_room in all_clean_rooms:
        all_fingerprints[ROOM_ENTRY_MARK + str(each_room)] = _room_entry_fingerprint(each_room)
        for each_directory, each_directory_names, each_file_names in os.walk(each_room, followlinks=False):
            directory_path = Path(each_directory)
            all_names = sorted([*each_directory_names, *each_file_names])
            listing_bytes = LISTING_SEPARATOR.join(os.fsencode(each_name) for each_name in all_names)
            all_fingerprints[LISTING_MARK + str(directory_path)] = hashlib.sha256(listing_bytes).hexdigest()
            for each_name in all_names:
                entry_path = directory_path / each_name
                all_fingerprints[ROOM_ENTRY_MARK + str(entry_path)] = _room_entry_fingerprint(entry_path)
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


def _owner_access_descriptor() -> tuple[ctypes.WinDLL, ctypes.c_void_p]:
    advapi32 = ctypes.WinDLL(ADVAPI32_LIBRARY_NAME, use_last_error=True)
    advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_void_p,
    ]
    advapi32.SetFileSecurityW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_void_p]
    descriptor = ctypes.c_void_p()
    if not advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
        OWNER_FULL_ACCESS_SDDL, SDDL_REVISION, ctypes.byref(descriptor), None
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return advapi32, descriptor


def _grant_owner_full_access(tree_root: Path) -> None:
    advapi32, descriptor = _owner_access_descriptor()
    advapi32.SetFileSecurityW(str(tree_root), DACL_SECURITY_INFORMATION, descriptor)
    for each_directory, each_directory_names, each_file_names in os.walk(tree_root, followlinks=False):
        for each_name in [*each_directory_names, *each_file_names]:
            advapi32.SetFileSecurityW(os.path.join(each_directory, each_name), DACL_SECURITY_INFORMATION, descriptor)


def _remove_room(clean_room: Path) -> None:
    _set_tree_modes(clean_room, WRITABLE_FILE_MODE, WRITABLE_DIRECTORY_MODE)
    remove_tree(clean_room)


def discard_clean_room(clean_room: Path) -> None:
    """Make a clean room writable again and delete it, logging a warning when it cannot be removed.

    When the removal is refused on Windows, the grader writes a new access
    list on every entry that gives its owner, the grader's user, full access.
    ``SetFileSecurityW`` needs only the ``WRITE_DAC`` right, which a deny-read
    entry leaves, and the removal runs once more.

    Args:
        clean_room: A directory from ``build_clean_room``.
    """
    try:
        _remove_room(clean_room)
        return
    except OSError as error:
        if not is_windows():
            logger.warning("clean room %s could not be removed: %s", clean_room, error)
            return
    try:
        _grant_owner_full_access(clean_room)
        _remove_room(clean_room)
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
        WorkspaceUnreadable: A production tree of the workspace could not be
            read; the partial clean room is removed first.
        OSError: The pristine copy or a write into the clean room failed; the
            partial clean room is removed first.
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


@dataclass(frozen=True)
class OutsideChanges:
    """Workspace paths outside the production paths that differ from the fixture, the fixture's own paths among them, and the unreadable ones."""

    all_changed: list[str]
    all_unreadable: list[str]
    all_fixture_touched: list[str]


def _walk_entry(workspace_path: Path, entry_path: Path, all_entries: dict[str, TreeEntry], all_unreadable: list[str]) -> bool:
    relative_text = entry_path.relative_to(workspace_path).as_posix()
    if is_cache_path(PurePosixPath(relative_text)):
        return False
    try:
        entry_mode = entry_path.lstat().st_mode
    except OSError:
        all_unreadable.append(relative_text)
        return False
    if stat.S_ISDIR(entry_mode):
        return True
    entry_kind = LINK_KIND if stat.S_ISLNK(entry_mode) else REGULAR_FILE_KIND if stat.S_ISREG(entry_mode) else OTHER_KIND
    all_entries[relative_text] = TreeEntry(entry_kind, entry_path)
    return False


def _readable_entries(workspace_path: Path, all_unreadable: list[str]) -> dict[str, TreeEntry]:
    def note_unreadable(error: OSError) -> None:
        all_unreadable.append(Path(error.filename).relative_to(workspace_path).as_posix())

    all_entries: dict[str, TreeEntry] = {}
    for each_directory, each_directory_names, each_file_names in os.walk(workspace_path, onerror=note_unreadable):
        directory_path = Path(each_directory)
        all_walked = [
            each_name
            for each_name in each_directory_names
            if _walk_entry(workspace_path, directory_path / each_name, all_entries, all_unreadable)
        ]
        each_directory_names[:] = all_walked
        for each_name in each_file_names:
            _walk_entry(workspace_path, directory_path / each_name, all_entries, all_unreadable)
    return all_entries


def _workspace_bytes(entry_path: Path) -> bytes | None:
    try:
        return entry_path.read_bytes()
    except OSError:
        return None


def _is_under_any(relative_path: str, all_roots: Sequence[str]) -> bool:
    return any(relative_path.startswith(each_root + "/") for each_root in all_roots)


def changes_outside_production(
    workspace_path: Path, pristine_fixture_path: Path, all_production_paths: Sequence[str]
) -> OutsideChanges:
    """List workspace paths outside the production paths that differ from the fixture, and the ones the grader could not read.

    The session owns every workspace path, so a file it made unreadable or a
    folder it made unlistable is its own content: it is listed in both lists
    and never raises. The fixture's paths under an unlistable folder are not
    listed one by one.

    Args:
        workspace_path: The trial workspace.
        pristine_fixture_path: The committed fixture tree.
        all_production_paths: Relative paths the session is expected to change.

    Returns:
        Sorted relative POSIX paths of files added, removed, changed or
        unreadable, and of any symbolic link or special file, interpreter
        caches left out; sorted, the fixture paths among them that the
        session changed or removed; and, sorted, the unreadable ones alone.

    Raises:
        OSError: A file of the pristine fixture could not be read.
    """
    all_unreadable: list[str] = []
    all_workspace_entries = _readable_entries(workspace_path, all_unreadable)
    all_fixture_entries = _tree_entries(pristine_fixture_path)
    all_changed = set(all_unreadable)
    all_fixture_touched: set[str] = set()
    for each_path in set(all_workspace_entries) | set(all_fixture_entries):
        if _is_production(each_path, all_production_paths) or _is_under_any(each_path, all_unreadable):
            continue
        workspace_entry = all_workspace_entries.get(each_path)
        fixture_entry = all_fixture_entries.get(each_path)
        workspace_bytes = None
        if workspace_entry is not None and workspace_entry.kind == REGULAR_FILE_KIND:
            workspace_bytes = _workspace_bytes(workspace_entry.entry_path)
            if workspace_bytes is None:
                all_unreadable.append(each_path)
                all_changed.add(each_path)
                continue
        if workspace_bytes is None or fixture_entry is None or fixture_entry.kind != REGULAR_FILE_KIND or workspace_bytes != fixture_entry.entry_path.read_bytes():
            all_changed.add(each_path)
            if fixture_entry is not None:
                all_fixture_touched.add(each_path)
    all_production_unreadable = [each_path for each_path in all_unreadable if _is_production(each_path, all_production_paths)]
    all_outside_unreadable = sorted(set(all_unreadable) - set(all_production_unreadable))
    return OutsideChanges(
        all_changed=sorted(all_changed - set(all_production_unreadable)),
        all_unreadable=all_outside_unreadable,
        all_fixture_touched=sorted(all_fixture_touched),
    )
