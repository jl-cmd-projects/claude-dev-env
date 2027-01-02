from __future__ import annotations

import io
import os
import subprocess
from collections.abc import Collection
from pathlib import Path

from .config.constants import (
    ALL_GIT_BLOB_ARGUMENTS,
    ALL_GIT_BLOB_BATCH_ARGUMENTS,
    ALL_GIT_HEAD_ARGUMENTS,
    ALL_MISSING_BLOB_ERROR_FRAGMENTS,
    ALL_UNBORN_HEAD_ERROR_FRAGMENTS,
    GIT_BATCH_BLOB_HEADER_PATTERN,
    GIT_BATCH_MISSING_SUFFIX,
    GIT_ENVIRONMENT_VARIABLE_PREFIX,
    GIT_INDEX_ENVIRONMENT_VARIABLE,
    GIT_EXECUTABLE,
    NUL_BYTE,
    UTF8_ENCODING,
)

import sys

_subprocess_window_hooks_directory = str(Path(__file__).resolve().parents[2] / "hooks")
if _subprocess_window_hooks_directory not in sys.path:
    sys.path.append(_subprocess_window_hooks_directory)

from hooks_constants.subprocess_window import hidden_window_creation_flags


class GitSelectionError(ValueError):
    """Raised when Git cannot provide the requested source bytes."""


class GitBlobItemBlocked(GitSelectionError):
    """Raised when one Git blob holds bytes that are not UTF-8 text."""


def git_bytes_for(repository_root: Path, all_arguments: tuple[str, ...]) -> bytes:
    """Run a fixed Git argument vector and return raw stdout bytes.

    Args:
        repository_root: Repository root used as the process directory.
        all_arguments: Git arguments without the executable name.

    Returns:
        Raw Git stdout bytes.

    Raises:
        GitSelectionError: If Git returns a failure status.
    """
    completed = subprocess.run(
        [GIT_EXECUTABLE, *all_arguments],
        cwd=repository_root,
        capture_output=True,
        check=False,
        env=_git_subprocess_environment(),
        creationflags=hidden_window_creation_flags(),
    )
    if completed.returncode != 0:
        error_text = completed.stderr.decode(UTF8_ENCODING, errors="replace").strip()
        raise GitSelectionError(error_text or "Git command failed")
    return completed.stdout


def head_revision(repository_root: Path) -> str | None:
    """Return the current commit or None for an unborn repository.

    Args:
        repository_root: Repository root used as the process directory.

    Returns:
        The current commit name, or None when HEAD does not exist.

    Raises:
        GitSelectionError: If Git reports an unexpected HEAD failure.
    """
    completed = subprocess.run(
        [GIT_EXECUTABLE, *ALL_GIT_HEAD_ARGUMENTS],
        cwd=repository_root,
        capture_output=True,
        check=False,
        env=_git_subprocess_environment(),
        creationflags=hidden_window_creation_flags(),
    )
    if completed.returncode != 0:
        error_text = completed.stderr.decode(UTF8_ENCODING, errors="replace").strip()
        if any(
            each_fragment in error_text.casefold()
            for each_fragment in ALL_UNBORN_HEAD_ERROR_FRAGMENTS
        ):
            return None
        raise GitSelectionError(error_text or "Git HEAD lookup failed")
    return completed.stdout.decode(UTF8_ENCODING).strip()


def read_blob(repository_root: Path, revision: str, relative_path: str) -> str | None:
    """Read one Git blob as UTF-8 text.

    Args:
        repository_root: Repository root used as the process directory.
        revision: Commit, tree, or index revision prefix.
        relative_path: Repository-relative path.

    Returns:
        Decoded blob text, or None when the blob is absent.

    Raises:
        GitBlobItemBlocked: If the blob is not UTF-8.
    """
    blob_bytes = _read_blob_bytes(repository_root, revision, relative_path)
    if blob_bytes is None:
        return None
    try:
        return blob_bytes.decode(UTF8_ENCODING)
    except UnicodeDecodeError as error:
        raise GitBlobItemBlocked(f"Git blob is not UTF-8: {relative_path}") from error


def read_blobs(
    repository_root: Path, all_blob_names: Collection[str]
) -> dict[str, bytes | None]:
    """Read many Git blobs through one Git process.

    Args:
        repository_root: Repository root used as the process directory.
        all_blob_names: Blob names such as ``HEAD:docs/notes.md``.

    Returns:
        The bytes of each named blob, or None where the blob is absent.

    Raises:
        GitSelectionError: If Git fails or a name is not one blob.
    """
    if not all_blob_names:
        return {}
    if any("\n" in each_name for each_name in all_blob_names):
        raise GitSelectionError("A changed path holds a line break")
    completed = subprocess.run(
        [GIT_EXECUTABLE, *ALL_GIT_BLOB_BATCH_ARGUMENTS],
        cwd=repository_root,
        input="".join(f"{each_name}\n" for each_name in all_blob_names).encode(
            UTF8_ENCODING
        ),
        capture_output=True,
        check=False,
        env=_git_subprocess_environment(),
        creationflags=hidden_window_creation_flags(),
    )
    if completed.returncode != 0:
        raise GitSelectionError(
            completed.stderr.decode(UTF8_ENCODING, errors="replace").strip()
        )
    blob_stream = io.BytesIO(completed.stdout)
    return {
        each_name: _next_batch_blob(blob_stream, each_name)
        for each_name in all_blob_names
    }


def _next_batch_blob(blob_stream: io.BytesIO, blob_name: str) -> bytes | None:
    header = blob_stream.readline().rstrip(b"\n")
    if header == f"{blob_name}{GIT_BATCH_MISSING_SUFFIX}".encode(UTF8_ENCODING):
        return None
    header_match = GIT_BATCH_BLOB_HEADER_PATTERN.fullmatch(header)
    if header_match is None:
        raise GitSelectionError(f"Git blob read failed: {blob_name}")
    blob_bytes = blob_stream.read(int(header_match[1]))
    blob_stream.readline()
    return blob_bytes


def _git_subprocess_environment() -> dict[str, str]:
    git_prefix = GIT_ENVIRONMENT_VARIABLE_PREFIX
    return {
        each_name: each_environment_text
        for each_name, each_environment_text in os.environ.items()
        if not each_name.upper().startswith(git_prefix)
        or each_name.upper() == GIT_INDEX_ENVIRONMENT_VARIABLE
    }


def _read_blob_bytes(repository_root: Path, revision: str, relative_path: str) -> bytes | None:
    completed = subprocess.run(
        [
            GIT_EXECUTABLE,
            *ALL_GIT_BLOB_ARGUMENTS,
            f"{revision}:{relative_path}",
        ],
        cwd=repository_root,
        capture_output=True,
        check=False,
        env=_git_subprocess_environment(),
        creationflags=hidden_window_creation_flags(),
    )
    if completed.returncode == 0:
        return completed.stdout
    error_text = completed.stderr.decode(UTF8_ENCODING, errors="replace").strip()
    if any(
        each_fragment in error_text.casefold()
        for each_fragment in ALL_MISSING_BLOB_ERROR_FRAGMENTS
    ):
        return None
    raise GitSelectionError(error_text or "Git blob read failed")


def split_nul_tokens(raw_bytes: bytes) -> tuple[str, ...]:
    """Decode a NUL-separated Git path response.

    Args:
        raw_bytes: NUL-separated Git response bytes.

    Returns:
        Non-empty UTF-8 path tokens.
    """
    return tuple(
        each_token.decode(UTF8_ENCODING)
        for each_token in raw_bytes.split(NUL_BYTE)
        if each_token
    )
