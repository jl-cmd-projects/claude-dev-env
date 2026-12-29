from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..config.witness_constants import (
    GIT_COMMAND_TIMEOUT_SECONDS,
    GIT_EXECUTABLE,
    GIT_STATUS_FIELD_COUNT,
    SPACE_SEPARATOR,
    UTF8_ENCODING,
    WITNESS_CONFIG_FILENAME,
)
from .models import ProbeDefinition


class GitWorktreeError(Exception):
    """Raised when git diff or temporary worktree setup fails."""


@dataclass(frozen=True)
class ChangedFile:
    """One file changed between base and head revisions."""

    relative_path: str
    status: str


@dataclass(frozen=True)
class WorktreePair:
    """Isolated base and head checkout roots for side-by-side execution."""

    base_path: Path
    head_path: Path


def _run_git(repository_path: Path, all_arguments: tuple[str, ...]) -> str:
    try:
        completed = subprocess.run(
            [GIT_EXECUTABLE, *all_arguments],
            cwd=repository_path,
            capture_output=True,
            text=True,
            encoding=UTF8_ENCODING,
            check=False,
            timeout=GIT_COMMAND_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError) as failure:
        raise GitWorktreeError(str(failure)) from failure
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        command_text = SPACE_SEPARATOR.join(all_arguments)
        raise GitWorktreeError(f"git {command_text} failed: {detail}")
    return completed.stdout


def resolve_revision(repository_path: Path, revision: str) -> str:
    """Resolve a branch, tag, or commit reference to a full commit SHA.

    Args:
        repository_path: Path to the git repository root.
        revision: Branch, tag, or commit ref to resolve.

    Returns:
        Full 40-character commit SHA string.
    """
    return _run_git(repository_path, ("rev-parse", "--verify", revision)).strip()


def list_changed_files(
    repository_path: Path,
    base_revision: str,
    head_revision: str,
) -> tuple[ChangedFile, ...]:
    """List files changed between base_revision and head_revision.

    Args:
        repository_path: Path to the git repository root.
        base_revision: Old commit SHA or git ref.
        head_revision: New commit SHA or git ref.

    Returns:
        Tuple of ChangedFile records from git diff --name-status.
    """
    diff_text = _run_git(
        repository_path,
        (
            "-c",
            "core.quotepath=false",
            "diff",
            "--name-status",
            "--no-renames",
            base_revision,
            head_revision,
        ),
    )
    all_changed: list[ChangedFile] = []
    for each_line in diff_text.splitlines():
        if not each_line.strip():
            continue
        all_parts = each_line.split("\t", maxsplit=1)
        if len(all_parts) != GIT_STATUS_FIELD_COUNT:
            continue
        all_changed.append(
            ChangedFile(
                relative_path=all_parts[1].strip(),
                status=all_parts[0].strip(),
            )
        )
    return tuple(all_changed)


@contextmanager
def open_worktree_pair(
    repository_path: Path,
    base_revision: str,
    head_revision: str,
) -> Iterator[WorktreePair]:
    """Create temporary detached worktrees for base and head and remove them on exit.

    Args:
        repository_path: Path to the git repository root.
        base_revision: Old commit SHA or git ref.
        head_revision: New commit SHA or git ref.

    Yields:
        WorktreePair pointing at isolated base and head directories.
    """
    scratch_root = Path(tempfile.mkdtemp(prefix="pr_witness_"))
    base_path = scratch_root / "base"
    head_path = scratch_root / "head"
    all_created_paths: list[Path] = []
    try:
        _run_git(
            repository_path,
            ("worktree", "add", "--detach", str(base_path), base_revision),
        )
        all_created_paths.append(base_path)
        _run_git(
            repository_path,
            ("worktree", "add", "--detach", str(head_path), head_revision),
        )
        all_created_paths.append(head_path)
        yield WorktreePair(base_path=base_path, head_path=head_path)
    finally:
        _cleanup_worktrees(repository_path, all_created_paths, scratch_root)


def _handle_readonly_remove(
    remove_callable: Callable[[str], object],
    target_path: str,
    _failure: BaseException,
) -> None:
    os.chmod(target_path, stat.S_IWRITE | stat.S_IREAD)
    remove_callable(target_path)


def _cleanup_worktrees(
    repository_path: Path,
    all_created_paths: list[Path],
    scratch_root: Path,
) -> None:
    for each_path in reversed(all_created_paths):
        subprocess.run(
            [GIT_EXECUTABLE, "worktree", "remove", "--force", str(each_path)],
            cwd=repository_path,
            capture_output=True,
            check=False,
            timeout=GIT_COMMAND_TIMEOUT_SECONDS,
        )
    if scratch_root.exists():
        shutil.rmtree(scratch_root, onexc=_handle_readonly_remove)


def load_probe_definitions(worktree_path: Path) -> tuple[ProbeDefinition, ...]:
    """Load optional differential probe commands from .pr-witness.json.

    Args:
        worktree_path: Root directory of the worktree to inspect.

    Returns:
        Tuple of parsed ProbeDefinition records.
    """
    config_path = worktree_path / WITNESS_CONFIG_FILENAME
    if not config_path.is_file():
        return ()
    try:
        payload = json.loads(config_path.read_text(encoding=UTF8_ENCODING))
    except (OSError, ValueError):
        return ()
    if not isinstance(payload, dict):
        return ()
    raw_probes = payload.get("probes")
    if not isinstance(raw_probes, list):
        return ()
    all_probes = [
        parsed
        for each_entry in raw_probes
        if (parsed := _parse_probe_entry(each_entry)) is not None
    ]
    return tuple(all_probes)


def _parse_probe_entry(raw_entry: object) -> ProbeDefinition | None:
    if not isinstance(raw_entry, dict):
        return None
    name = raw_entry.get("name")
    raw_command = raw_entry.get("command")
    if not isinstance(name, str) or not name.strip():
        return None
    if not isinstance(raw_command, list) or not raw_command:
        return None
    if not all(isinstance(each_token, str) for each_token in raw_command):
        return None
    return ProbeDefinition(
        name=name.strip(),
        all_command_tokens=tuple(raw_command),
        all_artifact_image_paths=_string_tuple(raw_entry.get("output_images")),
        all_path_prefixes=_string_tuple(raw_entry.get("path_prefixes")),
    )


def _string_tuple(raw_entries: object) -> tuple[str, ...]:
    if not isinstance(raw_entries, list):
        return ()
    return tuple(each_entry for each_entry in raw_entries if isinstance(each_entry, str))
