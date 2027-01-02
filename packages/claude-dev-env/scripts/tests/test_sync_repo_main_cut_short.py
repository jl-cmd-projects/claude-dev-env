"""Specifications for Sync-RepoMain finishing a mirror move that was cut short."""

from __future__ import annotations

import os
import shlex
import shutil
import signal
import subprocess
import time
from pathlib import Path

import pytest

_SCRIPT_PATH = Path(__file__).resolve().parents[1] / "Sync-RepoMain.ps1"
_PWSH = shutil.which("pwsh") or "pwsh"
_GIT = shutil.which("git") or "git"
_SUCCESS_EXIT_CODE = 0
_FAILURE_EXIT_CODE = 1
_TWO_HOURS_IN_SECONDS = 7200

pytestmark = pytest.mark.skipif(
    os.name == "nt", reason="the cut needs a shell script named git on the PATH"
)


def _git(repository_path: Path, *arguments: str) -> str:
    completed = subprocess.run(
        [
            "git",
            "-C",
            str(repository_path),
            "-c",
            "user.name=tester",
            "-c",
            "user.email=tester@example.com",
            *arguments,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def _commit_tree(repository_path: Path, content_by_name: dict[str, str]) -> str:
    """Commit exactly the given files and return the new tip."""
    for each_path in repository_path.glob("*.txt"):
        each_path.unlink()
    for each_name, each_content in content_by_name.items():
        (repository_path / each_name).write_text(each_content, encoding="utf-8")
    _git(repository_path, "add", "-A")
    _git(repository_path, "commit", "-q", "-m", "tree")
    return _git(repository_path, "rev-parse", "HEAD")


def _mirror_and_author(root_path: Path) -> tuple[Path, Path]:
    remote_path = root_path / "remote.git"
    author_path = root_path / "author"
    mirror_path = root_path / "mirror"
    remote_path.mkdir()
    author_path.mkdir()
    _git(remote_path, "init", "-q", "--bare", "-b", "main")
    _git(author_path, "init", "-q", "-b", "main")
    _commit_tree(author_path, {"kept.txt": "shared\n", "shared.txt": "shared\n"})
    _git(author_path, "remote", "add", "origin", str(remote_path))
    _git(author_path, "push", "-q", "origin", "main")
    _git(root_path, "clone", "-q", str(remote_path), str(mirror_path))
    return mirror_path, author_path


def _diverged_mirror(root_path: Path) -> tuple[Path, str]:
    mirror_path, author_path = _mirror_and_author(root_path)
    _commit_tree(mirror_path, {"kept.txt": "local\n", "shared.txt": "shared\n"})
    remote_tip = _commit_tree(
        author_path,
        {"kept.txt": "remote\n", "shared.txt": "shared\n", "added.txt": "added\n"},
    )
    _git(author_path, "push", "-q", "origin", "main")
    return mirror_path, remote_tip


def _run_sync(
    mirror_path: Path, *switches: str, command_directory: Path | None = None
) -> int:
    environment = dict(os.environ)
    if command_directory is not None:
        environment["PATH"] = f"{command_directory}{os.pathsep}{environment['PATH']}"
    return subprocess.run(
        [
            _PWSH,
            "-NoProfile",
            "-File",
            str(_SCRIPT_PATH),
            "-RepoPath",
            str(mirror_path),
            "-Mirror",
            *switches,
            "-LogPath",
            str(mirror_path.with_name("sync.log")),
        ],
        capture_output=True,
        check=False,
        env=environment,
    ).returncode


def _cut_sync_at_its_stash(mirror_path: Path, *switches: str) -> None:
    """Run a sync that is killed when it starts to stash the old tree."""
    command_directory = mirror_path.with_name("commands")
    command_directory.mkdir()
    git_stand_in = command_directory / "git"
    git_stand_in.write_text(
        "#!/bin/sh\n"
        'case " $* " in *" stash push "*) kill -9 "$PPID"; exit 1;; esac\n'
        f'exec {shlex.quote(_GIT)} "$@"\n',
        encoding="utf-8",
    )
    git_stand_in.chmod(0o755)
    exit_code = _run_sync(mirror_path, *switches, command_directory=command_directory)
    assert exit_code == -signal.SIGKILL


@pytest.mark.parametrize(
    "lock_name",
    [
        "index.lock",
        "refs/heads/main.lock",
        "refs/remotes/origin/main.lock",
        "refs/stash.lock",
        "refs/mirror-move/unfinished.lock",
    ],
)
def test_should_sync_past_an_old_lock_and_respect_a_fresh_one(
    tmp_path: Path, lock_name: str
) -> None:
    mirror_path, author_path = _mirror_and_author(tmp_path)
    remote_tip = _commit_tree(author_path, {"kept.txt": "remote\n"})
    _git(author_path, "push", "-q", "origin", "main")
    _git(mirror_path, "switch", "-q", "--detach")
    (mirror_path / "kept.txt").write_text("edited here\n", encoding="utf-8")
    lock_path = mirror_path / ".git" / lock_name
    lock_path.parent.mkdir(exist_ok=True)
    lock_path.write_text("", encoding="utf-8")

    assert _run_sync(mirror_path, "-StashDirty") == _FAILURE_EXIT_CODE
    assert lock_path.exists()

    died_at = time.time() - _TWO_HOURS_IN_SECONDS
    os.utime(lock_path, (died_at, died_at))

    assert _run_sync(mirror_path, "-StashDirty") == _SUCCESS_EXIT_CODE
    assert _git(mirror_path, "rev-parse", "HEAD") == remote_tip
    assert not lock_path.exists()
    assert (mirror_path / ".git" / f"{lock_path.name}.stale").exists()


@pytest.mark.parametrize("switches", [("-StashDirty",), ()])
def test_should_restore_the_tree_after_a_realign_was_cut_short(
    tmp_path: Path, switches: tuple[str, ...]
) -> None:
    mirror_path, remote_tip = _diverged_mirror(tmp_path)
    _cut_sync_at_its_stash(mirror_path, *switches)
    assert _git(mirror_path, "rev-parse", "HEAD") == remote_tip
    assert _git(mirror_path, "ls-files", "--deleted") == "added.txt"

    assert _run_sync(mirror_path, *switches) == _SUCCESS_EXIT_CODE

    assert (mirror_path / "added.txt").read_text(encoding="utf-8") == "added\n"
    assert (mirror_path / "kept.txt").read_text(encoding="utf-8") == "remote\n"
    assert _git(mirror_path, "status", "--porcelain") == ""
    assert _git(mirror_path, "show", "stash@{0}:kept.txt") == "local"


def test_should_restore_the_tree_after_a_return_to_main_was_cut_short(
    tmp_path: Path,
) -> None:
    mirror_path, _ = _mirror_and_author(tmp_path)
    _git(mirror_path, "switch", "-q", "-c", "feature")
    _commit_tree(mirror_path, {"kept.txt": "feature\n"})
    _cut_sync_at_its_stash(mirror_path, "-StashDirty")
    assert _git(mirror_path, "branch", "--show-current") == "main"
    assert _git(mirror_path, "ls-files", "--deleted") == "shared.txt"

    assert _run_sync(mirror_path, "-StashDirty") == _SUCCESS_EXIT_CODE

    assert (mirror_path / "shared.txt").read_text(encoding="utf-8") == "shared\n"
    assert (mirror_path / "kept.txt").read_text(encoding="utf-8") == "shared\n"
    assert _git(mirror_path, "status", "--porcelain") == ""


def test_should_leave_later_edits_alone_once_a_cut_realign_is_finished(
    tmp_path: Path,
) -> None:
    mirror_path, _ = _diverged_mirror(tmp_path)
    _cut_sync_at_its_stash(mirror_path, "-StashDirty")
    assert _run_sync(mirror_path, "-StashDirty") == _SUCCESS_EXIT_CODE
    (mirror_path / "kept.txt").write_text("later edit\n", encoding="utf-8")

    assert _run_sync(mirror_path, "-StashDirty") == _SUCCESS_EXIT_CODE

    assert (mirror_path / "kept.txt").read_text(encoding="utf-8") == "later edit\n"
