"""Build the zip of the ledgerflow fixture that each Claude web trial uploads, byte for byte the same on every machine.

::

    fixture/ledgerflow/cli.py, fixture/logs/dispatch.log, ...   (every file fixture_tree_hash reads)
        ->  one zip of stored entries named fixture/<path>, in the order of their
            letter-case-folded paths, each dated 2026-01-01 00:00:00, each
            marked as made on system 0 with no file attributes
        ->  sha256 09a15e02e818... (claude_web.json fixture_archive_sha256_prefix)

The entry order, names, dates, creating system and attributes are fixed, so
the archive and its digest depend on the fixture bytes alone. ``zipfile``
would mark an entry as made on system 0 on Windows and 3 elsewhere, so the
system is set on every entry. The entries are stored, not deflated, because
deflated bytes differ between zlib builds, such as zlib and zlib-ng. The
archive skips what ``trial_support.fixture_tree.fixture_tree_hash`` skips
(``__pycache__``, ``*.pyc``, ``.pytest_cache``) and refuses a symbolic link as
it does, so the upload holds the files the grader's fixture hash covers.
"""

from __future__ import annotations

import fnmatch
import hashlib
import io
import zipfile
from pathlib import Path

from harness_suites.config.constants import (
    ALL_FIXTURE_ARCHIVE_DATE_TIME_PARTS,
    FIXTURE_ARCHIVE_CREATE_SYSTEM,
    FIXTURE_ARCHIVE_EXTERNAL_ATTRIBUTES,
    FIXTURE_ARCHIVE_ROOT_NAME,
)
from harness_suites.fields import SuiteRunFatal
from trial_support.config.constants import ALL_FIXTURE_IGNORED_NAMES


def _is_skipped(relative_path: Path) -> bool:
    return any(
        fnmatch.fnmatch(each_part, each_pattern)
        for each_part in relative_path.parts
        for each_pattern in ALL_FIXTURE_IGNORED_NAMES
    )


def _archived_files(fixture_directory: Path) -> list[Path]:
    all_files: list[Path] = []
    for each_path in fixture_directory.rglob("*"):
        relative_path = each_path.relative_to(fixture_directory)
        if _is_skipped(relative_path):
            continue
        if each_path.is_symlink():
            raise SuiteRunFatal(f"fixture/{relative_path.as_posix()}: is a symbolic link")
        if each_path.is_file():
            all_files.append(each_path)
    return sorted(all_files, key=lambda each_path: each_path.relative_to(fixture_directory).as_posix().casefold())


def build_fixture_archive(fixture_directory: Path) -> bytes:
    """Return the zip of every fixture file.

    Args:
        fixture_directory: The ``fixture`` folder.

    Returns:
        The archive bytes.

    Raises:
        SuiteRunFatal: The fixture holds a symbolic link.
    """
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, "w", compression=zipfile.ZIP_STORED) as archive:
        for each_path in _archived_files(fixture_directory):
            entry_name = FIXTURE_ARCHIVE_ROOT_NAME + each_path.relative_to(fixture_directory).as_posix()
            entry = zipfile.ZipInfo(entry_name, ALL_FIXTURE_ARCHIVE_DATE_TIME_PARTS)
            entry.compress_type = zipfile.ZIP_STORED
            entry.create_system = FIXTURE_ARCHIVE_CREATE_SYSTEM
            entry.external_attr = FIXTURE_ARCHIVE_EXTERNAL_ATTRIBUTES
            archive.writestr(entry, each_path.read_bytes())
    return archive_buffer.getvalue()


def fixture_archive_sha256(fixture_directory: Path) -> str:
    """Return the sha256 hex digest of the fixture archive.

    Args:
        fixture_directory: The ``fixture`` folder.

    Returns:
        The 64 hex digits.

    Raises:
        SuiteRunFatal: The fixture holds a symbolic link.
    """
    return hashlib.sha256(build_fixture_archive(fixture_directory)).hexdigest()
