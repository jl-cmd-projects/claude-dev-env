from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from subprocess_window_access import hidden_window_creation_flags

from ..config.witness_constants import (
    ALL_PYTHON_312_VERSION_PARTS,
    GIT_COMMAND_TIMEOUT_SECONDS,
    GIT_EXECUTABLE,
    GIT_STATUS_FIELD_COUNT,
    GIT_TERMINAL_PROMPT_ENV_KEY,
    PAIR_EXECUTOR_WORKERS,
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


def safe_join_in_root(resolved_root: Path, relative_path: str) -> Path | None:
    """Resolve relative_path inside resolved_root, rejecting escapes and drive paths.

    Args:
        resolved_root: Already-resolved root directory to confine paths within.
        relative_path: Candidate relative path string.

    Returns:
        Resolved Path inside resolved_root, or None when the candidate escapes or is absolute.
    """
    candidate = Path(relative_path)
    if candidate.is_absolute() or candidate.drive or candidate.root:
        return None
    resolved_target = (resolved_root / candidate).resolve()
    if not resolved_target.is_relative_to(resolved_root):
        return None
    return resolved_target


def _git_environment() -> dict[str, str]:
    environment = {
        each_key: each_setting
        for each_key, each_setting in os.environ.items()
        if not each_key.upper().startswith("GIT_")
    }
    environment[GIT_TERMINAL_PROMPT_ENV_KEY] = "0"
    return environment


def _run_git(repository_path: Path, all_arguments: tuple[str, ...]) -> str:
    try:
        completed = subprocess.run(
            [GIT_EXECUTABLE, *all_arguments],
            cwd=repository_path,
            capture_output=True,
            text=True,
            encoding=UTF8_ENCODING,
            errors="replace",
            check=False,
            timeout=GIT_COMMAND_TIMEOUT_SECONDS,
            env=_git_environment(),
            creationflags=hidden_window_creation_flags(),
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
    return _run_git(
        repository_path,
        ("rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}"),
    ).strip()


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
        Tuple of ChangedFile records from git diff --name-status -z.
    """
    diff_text = _run_git(
        repository_path,
        (
            "diff",
            "--name-status",
            "-z",
            "--no-renames",
            base_revision,
            head_revision,
        ),
    )
    all_tokens = [each_token for each_token in diff_text.split("\0") if each_token]
    all_changed: list[ChangedFile] = []
    index = 0
    while index + 1 < len(all_tokens):
        status = all_tokens[index]
        relative_path = all_tokens[index + 1]
        all_changed.append(ChangedFile(relative_path=relative_path, status=status))
        index += GIT_STATUS_FIELD_COUNT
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
        with ThreadPoolExecutor(max_workers=PAIR_EXECUTOR_WORKERS) as executor:
            base_future = executor.submit(
                _run_git,
                repository_path,
                ("worktree", "add", "--detach", str(base_path), base_revision),
            )
            head_future = executor.submit(
                _run_git,
                repository_path,
                ("worktree", "add", "--detach", str(head_path), head_revision),
            )
            for each_future, each_path in (
                (base_future, base_path),
                (head_future, head_path),
            ):
                each_future.result()
                all_created_paths.append(each_path)
        yield WorktreePair(base_path=base_path, head_path=head_path)
    finally:
        for each_candidate in (base_path, head_path):
            if each_candidate.exists() and each_candidate not in all_created_paths:
                all_created_paths.append(each_candidate)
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
    git_env = _git_environment()
    creation_flags = hidden_window_creation_flags()
    for each_path in reversed(all_created_paths):
        try:
            subprocess.run(
                [GIT_EXECUTABLE, "worktree", "remove", "--force", str(each_path)],
                cwd=repository_path,
                capture_output=True,
                check=False,
                timeout=GIT_COMMAND_TIMEOUT_SECONDS,
                env=git_env,
                creationflags=creation_flags,
            )
        except (OSError, subprocess.SubprocessError):
            pass
    if scratch_root.exists():
        if sys.version_info >= ALL_PYTHON_312_VERSION_PARTS:
            shutil.rmtree(scratch_root, onexc=_handle_readonly_remove)
        else:
            shutil.rmtree(scratch_root, onerror=_handle_readonly_remove)


def load_probe_definitions_checked(
    worktree_path: Path,
) -> tuple[tuple[ProbeDefinition, ...], str | None]:
    """Load optional differential probe commands from .pr-witness.json with error reporting.

    Args:
        worktree_path: Root directory of the worktree to inspect.

    Returns:
        Pair of parsed ProbeDefinition records and an optional error string.
    """
    config_path = safe_join_in_root(worktree_path.resolve(), WITNESS_CONFIG_FILENAME)
    if config_path is None:
        return (), f"{WITNESS_CONFIG_FILENAME} escapes worktree root"
    if not config_path.is_file():
        return (), None
    try:
        payload = json.loads(config_path.read_text(encoding=UTF8_ENCODING))
    except (OSError, ValueError) as failure:
        return (), f"{WITNESS_CONFIG_FILENAME}: {failure}"
    if not isinstance(payload, dict):
        return (), f"{WITNESS_CONFIG_FILENAME}: top-level JSON must be an object"
    raw_probes = payload.get("probes")
    if not isinstance(raw_probes, list):
        return (), f"{WITNESS_CONFIG_FILENAME}: probes must be a list"
    all_probes = [
        parsed
        for each_entry in raw_probes
        if (parsed := _parse_probe_entry(each_entry)) is not None
    ]
    return tuple(all_probes), None


def load_probe_definitions(worktree_path: Path) -> tuple[ProbeDefinition, ...]:
    """Load optional differential probe commands from .pr-witness.json.

    Args:
        worktree_path: Root directory of the worktree to inspect.

    Returns:
        Tuple of parsed ProbeDefinition records.
    """
    all_probes, _error = load_probe_definitions_checked(worktree_path)
    return all_probes


def _parse_probe_entry(raw_entry: object) -> ProbeDefinition | None:
    if not isinstance(raw_entry, dict):
        return None
    name = raw_entry.get("name")
    raw_command = raw_entry.get("command")
    if not isinstance(name, str) or not name.strip():
        return None
    if not isinstance(raw_command, list) or not raw_command:
        return None
    if not all(
        isinstance(each_token, str) and bool(each_token.strip())
        for each_token in raw_command
    ):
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
