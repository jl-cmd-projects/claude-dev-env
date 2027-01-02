"""Specifications for Sync-RepoMain returning a mirror left on another branch."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

_SCRIPT_PATH = Path(__file__).resolve().parents[1] / "Sync-RepoMain.ps1"
_PWSH = shutil.which("pwsh") or "pwsh"
_SKIPPED_EXIT_CODE = 3
_SUCCESS_EXIT_CODE = 0
_FAILURE_EXIT_CODE = 1
_DIVERGED_EXIT_CODE = 4
_KEPT_STASHES_EXIT_CODE = 5
_MAX_KEPT_SYNC_STASHES = 5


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
            "-c",
            "core.autocrlf=false",
            *arguments,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def _mirror_on_feature_branch_behind_remote(
    root_path: Path, should_advance_remote: bool = True
) -> tuple[Path, str, str]:
    remote_path = root_path / "remote.git"
    author_path = root_path / "author"
    mirror_path = root_path / "mirror"
    remote_path.mkdir()
    author_path.mkdir()
    _git(remote_path, "init", "-q", "--bare", "-b", "main")
    _git(author_path, "init", "-q", "-b", "main")
    (author_path / "tracked.txt").write_text("old\n", encoding="utf-8")
    _git(author_path, "add", "-A")
    _git(author_path, "commit", "-q", "-m", "first")
    _git(author_path, "remote", "add", "origin", str(remote_path))
    _git(author_path, "push", "-q", "origin", "main")
    subprocess.run(
        [
            "git",
            "-c",
            "core.autocrlf=false",
            "clone",
            "-q",
            str(remote_path),
            str(mirror_path),
        ],
        check=True,
    )
    _git(mirror_path, "config", "core.autocrlf", "false")
    _git(mirror_path, "switch", "-q", "-c", "feature")
    (mirror_path / "tracked.txt").write_text("feature\n", encoding="utf-8")
    _git(mirror_path, "commit", "-q", "-am", "feature edit")
    feature_tip = _git(mirror_path, "rev-parse", "HEAD")
    if should_advance_remote:
        (author_path / "tracked.txt").write_text("new\n", encoding="utf-8")
        _git(author_path, "commit", "-q", "-am", "second")
        _git(author_path, "push", "-q", "origin", "main")
    remote_tip = _git(author_path, "rev-parse", "HEAD")
    return mirror_path, feature_tip, remote_tip


def _mirror_diverged_from_remote(root_path: Path) -> tuple[Path, str, str]:
    mirror_path, _, _ = _mirror_on_feature_branch_behind_remote(
        root_path, should_advance_remote=False
    )
    _git(mirror_path, "switch", "-q", "main")
    (mirror_path / "tracked.txt").write_text("local\n", encoding="utf-8")
    _git(mirror_path, "commit", "-q", "-am", "local only edit")
    local_tip = _git(mirror_path, "rev-parse", "HEAD")
    author_path = root_path / "author"
    (author_path / "tracked.txt").write_text("new\n", encoding="utf-8")
    _git(author_path, "commit", "-q", "-am", "second")
    _git(author_path, "push", "-q", "origin", "main")
    return mirror_path, local_tip, _git(author_path, "rev-parse", "HEAD")


def _run_sync(mirror_path: Path, log_path: Path, *switches: str) -> int:
    completed = subprocess.run(
        [
            _PWSH,
            "-NoProfile",
            "-File",
            str(_SCRIPT_PATH),
            "-RepoPath",
            str(mirror_path),
            *switches,
            "-LogPath",
            str(log_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return completed.returncode


def test_should_skip_a_feature_branch_checkout_without_mirror(tmp_path: Path) -> None:
    mirror_path, feature_tip, _ = _mirror_on_feature_branch_behind_remote(tmp_path)
    log_path = tmp_path / "sync.log"

    assert _run_sync(mirror_path, log_path, "-StashDirty") == _SKIPPED_EXIT_CODE
    assert _git(mirror_path, "branch", "--show-current") == "feature"
    assert _git(mirror_path, "rev-parse", "HEAD") == feature_tip


def test_should_return_a_feature_branch_checkout_to_main_with_mirror(
    tmp_path: Path,
) -> None:
    mirror_path, feature_tip, remote_tip = _mirror_on_feature_branch_behind_remote(
        tmp_path
    )
    log_path = tmp_path / "sync.log"

    assert (
        _run_sync(mirror_path, log_path, "-StashDirty", "-Mirror")
        == _SUCCESS_EXIT_CODE
    )
    assert _git(mirror_path, "branch", "--show-current") == "main"
    assert _git(mirror_path, "rev-parse", "HEAD") == remote_tip
    assert (mirror_path / "tracked.txt").read_text(encoding="utf-8") == "new\n"
    assert _git(mirror_path, "status", "--porcelain") == ""
    assert _git(mirror_path, "rev-parse", "feature") == feature_tip
    assert f"left branch 'feature' at {feature_tip}" in log_path.read_text(
        encoding="utf-8"
    )


def test_should_restore_main_files_when_main_is_already_current(
    tmp_path: Path,
) -> None:
    mirror_path, feature_tip, remote_tip = _mirror_on_feature_branch_behind_remote(
        tmp_path, should_advance_remote=False
    )
    log_path = tmp_path / "sync.log"

    assert (
        _run_sync(mirror_path, log_path, "-StashDirty", "-Mirror")
        == _SUCCESS_EXIT_CODE
    )
    assert _git(mirror_path, "rev-parse", "HEAD") == remote_tip
    assert (mirror_path / "tracked.txt").read_text(encoding="utf-8") == "old\n"
    assert _git(mirror_path, "status", "--porcelain") == ""
    assert f"tree of branch 'feature' at {feature_tip}" in _git(
        mirror_path, "stash", "list"
    )


def test_should_return_to_main_without_stash_dirty(tmp_path: Path) -> None:
    mirror_path, _, remote_tip = _mirror_on_feature_branch_behind_remote(tmp_path)
    log_path = tmp_path / "sync.log"

    assert _run_sync(mirror_path, log_path, "-Mirror") == _SUCCESS_EXIT_CODE
    assert _git(mirror_path, "rev-parse", "HEAD") == remote_tip
    assert _git(mirror_path, "status", "--porcelain") == ""


def test_should_name_a_detached_head_it_leaves(tmp_path: Path) -> None:
    mirror_path, feature_tip, remote_tip = _mirror_on_feature_branch_behind_remote(
        tmp_path
    )
    _git(mirror_path, "switch", "-q", "--detach", feature_tip)
    log_path = tmp_path / "sync.log"

    assert _run_sync(mirror_path, log_path, "-Mirror") == _SUCCESS_EXIT_CODE
    assert _git(mirror_path, "rev-parse", "HEAD") == remote_tip
    assert f"left detached HEAD at {feature_tip}" in log_path.read_text(
        encoding="utf-8"
    )


def test_should_stash_a_file_only_the_left_checkout_tracks(tmp_path: Path) -> None:
    mirror_path, _, remote_tip = _mirror_on_feature_branch_behind_remote(tmp_path)
    (mirror_path / "feature-only.txt").write_text("feature only\n", encoding="utf-8")
    _git(mirror_path, "add", "feature-only.txt")
    _git(mirror_path, "commit", "-q", "-m", "feature-only file")
    (mirror_path / "local-note.txt").write_text("untracked note\n", encoding="utf-8")
    log_path = tmp_path / "sync.log"

    assert _run_sync(mirror_path, log_path, "-Mirror") == _SUCCESS_EXIT_CODE
    assert _git(mirror_path, "rev-parse", "HEAD") == remote_tip
    assert not (mirror_path / "feature-only.txt").exists()
    assert (mirror_path / "local-note.txt").exists()
    assert _git(mirror_path, "status", "--porcelain") == "?? local-note.txt"


def test_should_stash_a_left_file_that_main_ignores(tmp_path: Path) -> None:
    mirror_path, _, _ = _mirror_on_feature_branch_behind_remote(tmp_path)
    (mirror_path / "build.out").write_text("feature build\n", encoding="utf-8")
    _git(mirror_path, "add", "build.out")
    _git(mirror_path, "commit", "-q", "-m", "feature build output")
    (mirror_path / ".git" / "info" / "exclude").write_text(
        "build.out\n", encoding="utf-8"
    )
    log_path = tmp_path / "sync.log"

    assert _run_sync(mirror_path, log_path, "-Mirror") == _SUCCESS_EXIT_CODE
    assert not (mirror_path / "build.out").exists()
    assert "tree of branch 'feature'" in _git(mirror_path, "stash", "list")


def test_should_put_head_back_when_the_return_cannot_reset(tmp_path: Path) -> None:
    mirror_path, feature_tip, _ = _mirror_on_feature_branch_behind_remote(tmp_path)
    lock_path = mirror_path / ".git" / "index.lock"
    lock_path.write_text("", encoding="utf-8")
    log_path = tmp_path / "sync.log"

    assert _run_sync(mirror_path, log_path, "-Mirror") == _FAILURE_EXIT_CODE
    assert _git(mirror_path, "branch", "--show-current") == "feature"
    assert _git(mirror_path, "rev-parse", "HEAD") == feature_tip
    assert "HEAD and index are back on branch 'feature'" in log_path.read_text(
        encoding="utf-8"
    )
    lock_path.unlink()
    assert _git(mirror_path, "status", "--porcelain") == ""


def test_should_skip_a_checkout_with_staged_changes(tmp_path: Path) -> None:
    mirror_path, feature_tip, _ = _mirror_on_feature_branch_behind_remote(tmp_path)
    (mirror_path / "tracked.txt").write_text("staged\n", encoding="utf-8")
    _git(mirror_path, "add", "tracked.txt")
    log_path = tmp_path / "sync.log"

    assert _run_sync(mirror_path, log_path, "-Mirror") == _SKIPPED_EXIT_CODE
    assert _git(mirror_path, "branch", "--show-current") == "feature"
    assert _git(mirror_path, "rev-parse", "HEAD") == feature_tip
    assert _git(mirror_path, "diff", "--cached", "--name-only") == "tracked.txt"


def test_should_exit_diverged_without_mirror(tmp_path: Path) -> None:
    mirror_path, local_tip, _ = _mirror_diverged_from_remote(tmp_path)
    log_path = tmp_path / "sync.log"

    assert _run_sync(mirror_path, log_path, "-StashDirty") == _DIVERGED_EXIT_CODE
    assert _git(mirror_path, "rev-parse", "HEAD") == local_tip
    assert _git(mirror_path, "for-each-ref", "refs/mirror-backup") == ""


def test_should_realign_a_diverged_mirror_onto_the_remote(tmp_path: Path) -> None:
    mirror_path, local_tip, remote_tip = _mirror_diverged_from_remote(tmp_path)
    log_path = tmp_path / "sync.log"

    assert (
        _run_sync(mirror_path, log_path, "-StashDirty", "-Mirror")
        == _SUCCESS_EXIT_CODE
    )
    assert _git(mirror_path, "rev-parse", "HEAD") == remote_tip
    assert (mirror_path / "tracked.txt").read_text(encoding="utf-8") == "new\n"
    assert _git(mirror_path, "status", "--porcelain") == ""
    assert (
        _git(mirror_path, "for-each-ref", "refs/mirror-backup", "--format=%(objectname)")
        == local_tip
    )
    assert f"tree before moving {local_tip}" in _git(mirror_path, "stash", "list")
    assert "realigning the mirror" in log_path.read_text(encoding="utf-8")


def test_should_skip_a_diverged_mirror_with_tracked_changes_without_stash_dirty(
    tmp_path: Path,
) -> None:
    mirror_path, local_tip, _ = _mirror_diverged_from_remote(tmp_path)
    (mirror_path / "tracked.txt").write_text("staged\n", encoding="utf-8")
    _git(mirror_path, "add", "tracked.txt")
    log_path = tmp_path / "sync.log"

    assert _run_sync(mirror_path, log_path, "-Mirror") == _SKIPPED_EXIT_CODE
    assert _git(mirror_path, "rev-parse", "HEAD") == local_tip
    assert _git(mirror_path, "for-each-ref", "refs/mirror-backup") == ""
    assert "tracked changes present; refusing sync" in log_path.read_text(
        encoding="utf-8"
    )


def test_should_adopt_copied_files_without_a_stash_while_auto_merge_is_locked(
    tmp_path: Path,
) -> None:
    mirror_path, _, _ = _mirror_on_feature_branch_behind_remote(
        tmp_path, should_advance_remote=False
    )
    _git(mirror_path, "switch", "-q", "main")
    author_path = tmp_path / "author"
    (author_path / "tracked.txt").write_text("new\n", encoding="utf-8")
    (author_path / "added.txt").write_text("added\n", encoding="utf-8")
    _git(author_path, "add", "-A")
    _git(author_path, "commit", "-q", "-m", "second")
    _git(author_path, "push", "-q", "origin", "main")
    remote_tip = _git(author_path, "rev-parse", "HEAD")
    (mirror_path / "tracked.txt").write_text("new\n", encoding="utf-8")
    (mirror_path / "added.txt").write_text("added\n", encoding="utf-8")
    (mirror_path / ".git" / "AUTO_MERGE.lock").write_text("", encoding="utf-8")
    log_path = tmp_path / "sync.log"

    assert (
        _run_sync(mirror_path, log_path, "-StashDirty", "-Mirror")
        == _SUCCESS_EXIT_CODE
    )
    assert _git(mirror_path, "rev-parse", "HEAD") == remote_tip
    assert (mirror_path / "tracked.txt").read_text(encoding="utf-8") == "new\n"
    assert _git(mirror_path, "stash", "list") == ""


def test_should_follow_the_copied_commit_while_the_remote_is_further_ahead(
    tmp_path: Path,
) -> None:
    mirror_path, _, _ = _mirror_on_feature_branch_behind_remote(
        tmp_path, should_advance_remote=False
    )
    author_path = tmp_path / "author"
    _git(mirror_path, "switch", "-q", "main")
    (author_path / "tracked.txt").write_text("copied\n", encoding="utf-8")
    (author_path / "added — é.txt").write_text("added\n", encoding="utf-8")
    _git(author_path, "add", "-A")
    _git(author_path, "commit", "-q", "-m", "copied")
    copied_tip = _git(author_path, "rev-parse", "HEAD")
    (author_path / "later.txt").write_text("later\n", encoding="utf-8")
    _git(author_path, "add", "-A")
    _git(author_path, "commit", "-q", "-m", "not copied yet")
    _git(author_path, "push", "-q", "origin", "main")
    (mirror_path / "tracked.txt").write_text("copied\n", encoding="utf-8")
    (mirror_path / "added — é.txt").write_text("added\n", encoding="utf-8")
    copied_at = (mirror_path / "tracked.txt").stat().st_mtime_ns
    log_path = tmp_path / "sync.log"

    assert (
        _run_sync(mirror_path, log_path, "-StashDirty", "-Mirror")
        == _SUCCESS_EXIT_CODE
    )
    assert _git(mirror_path, "rev-parse", "HEAD") == copied_tip
    assert _git(mirror_path, "status", "--porcelain") == ""
    assert (mirror_path / "tracked.txt").stat().st_mtime_ns == copied_at
    assert "[STASH]" not in log_path.read_text(encoding="utf-8")


def test_should_fast_forward_a_clean_tree_whose_tip_is_a_second_parent(
    tmp_path: Path,
) -> None:
    mirror_path, _, _ = _mirror_on_feature_branch_behind_remote(
        tmp_path, should_advance_remote=False
    )
    author_path = tmp_path / "author"
    _git(author_path, "switch", "-q", "-c", "side")
    (author_path / "side.txt").write_text("side\n", encoding="utf-8")
    _git(author_path, "add", "-A")
    _git(author_path, "commit", "-q", "-m", "side")
    _git(author_path, "switch", "-q", "main")
    (author_path / "tracked.txt").write_text("new\n", encoding="utf-8")
    _git(author_path, "commit", "-q", "-am", "second")
    _git(author_path, "push", "-q", "origin", "main")
    _git(mirror_path, "switch", "-q", "main")
    _git(mirror_path, "pull", "-q", "--ff-only", "origin", "main")
    _git(author_path, "switch", "-q", "side")
    _git(author_path, "merge", "-q", "--no-edit", "main")
    _git(author_path, "push", "-q", "origin", "side:main")
    (mirror_path / "notes.txt").write_text("untracked\n", encoding="utf-8")

    assert (
        _run_sync(mirror_path, tmp_path / "sync.log", "-StashDirty", "-Mirror")
        == _SUCCESS_EXIT_CODE
    )
    assert _git(mirror_path, "rev-parse", "HEAD") == _git(
        author_path, "rev-parse", "HEAD"
    )
    assert _git(mirror_path, "status", "--porcelain") == "?? notes.txt"


def test_should_adopt_past_a_line_ending_warning_and_a_locked_branch(
    tmp_path: Path,
) -> None:
    mirror_path, _, _ = _mirror_on_feature_branch_behind_remote(
        tmp_path, should_advance_remote=False
    )
    author_path = tmp_path / "author"
    _git(mirror_path, "switch", "-q", "main")
    (author_path / ".gitattributes").write_text(
        "* text=auto eol=lf\n", encoding="utf-8"
    )
    (author_path / "z.txt").write_text("z\n", encoding="utf-8")
    _git(author_path, "add", "-A")
    _git(author_path, "commit", "-q", "-m", "attributes")
    _git(author_path, "push", "-q", "origin", "main")
    _git(mirror_path, "pull", "-q", "--ff-only", "origin", "main")
    (author_path / "tracked.txt").write_text("copied\n", encoding="utf-8")
    _git(author_path, "commit", "-q", "-am", "copied")
    copied_tip = _git(author_path, "rev-parse", "HEAD")
    (author_path / "later.txt").write_text("later\n", encoding="utf-8")
    _git(author_path, "add", "-A")
    _git(author_path, "commit", "-q", "-m", "not copied yet")
    _git(author_path, "push", "-q", "origin", "main")
    (mirror_path / "tracked.txt").write_text("copied\n", encoding="utf-8")
    (mirror_path / "z.txt").write_bytes(b"edited here\r\n")
    branch_lock = mirror_path / ".git" / "refs" / "heads" / "main.lock"
    branch_lock.write_text("", encoding="utf-8")
    log_path = tmp_path / "sync.log"

    assert (
        _run_sync(mirror_path, log_path, "-StashDirty", "-Mirror")
        == _FAILURE_EXIT_CODE
    )
    branch_lock.unlink()
    assert (
        _run_sync(mirror_path, log_path, "-StashDirty", "-Mirror")
        == _SUCCESS_EXIT_CODE
    )
    assert _git(mirror_path, "rev-parse", "HEAD") == copied_tip
    assert (mirror_path / "z.txt").read_bytes() == b"edited here\r\n"
    assert _git(mirror_path, "stash", "list") == ""


def test_should_adopt_an_old_tip_that_a_merge_moved_off_the_first_parent_line(
    tmp_path: Path,
) -> None:
    mirror_path, _, _ = _mirror_on_feature_branch_behind_remote(
        tmp_path, should_advance_remote=False
    )
    author_path = tmp_path / "author"
    _git(mirror_path, "switch", "-q", "main")
    _git(author_path, "switch", "-q", "-c", "side")
    (author_path / "side.txt").write_text("side\n", encoding="utf-8")
    _git(author_path, "add", "-A")
    _git(author_path, "commit", "-q", "-m", "side")
    _git(author_path, "switch", "-q", "main")
    (author_path / "tracked.txt").write_text("copied\n", encoding="utf-8")
    _git(author_path, "commit", "-q", "-am", "copied")
    copied_tip = _git(author_path, "rev-parse", "HEAD")
    (author_path / "tracked.txt").write_text("newest\n", encoding="utf-8")
    _git(author_path, "commit", "-q", "-am", "newest")
    _git(author_path, "switch", "-q", "side")
    _git(author_path, "merge", "-q", "--no-edit", "main")
    _git(author_path, "push", "-q", "origin", "side:main")
    (mirror_path / "tracked.txt").write_text("copied\n", encoding="utf-8")

    assert (
        _run_sync(mirror_path, tmp_path / "sync.log", "-StashDirty", "-Mirror")
        == _SUCCESS_EXIT_CODE
    )
    assert _git(mirror_path, "rev-parse", "HEAD") == copied_tip
    assert _git(mirror_path, "stash", "list") == ""


def _mirror_behind_remote_with_a_copied_file_and_a_deleted_file_left(
    root_path: Path,
) -> tuple[Path, str]:
    mirror_path, _, _ = _mirror_on_feature_branch_behind_remote(
        root_path, should_advance_remote=False
    )
    author_path = root_path / "author"
    (author_path / "removed.txt").write_text("removed\n", encoding="utf-8")
    _git(author_path, "add", "-A")
    _git(author_path, "commit", "-q", "-m", "add removed")
    _git(author_path, "push", "-q", "origin", "main")
    _git(mirror_path, "switch", "-q", "main")
    _git(mirror_path, "pull", "-q", "--ff-only", "origin", "main")
    (author_path / "tracked.txt").write_text("new\n", encoding="utf-8")
    _git(author_path, "rm", "-q", "removed.txt")
    _git(author_path, "commit", "-q", "-am", "change and delete")
    _git(author_path, "push", "-q", "origin", "main")
    (mirror_path / "tracked.txt").write_text("new\n", encoding="utf-8")
    return mirror_path, _git(author_path, "rev-parse", "HEAD")


def _push_sync_stash(mirror_path: Path, content: str) -> str:
    (mirror_path / "tracked.txt").write_text(content, encoding="utf-8")
    _git(
        mirror_path,
        "stash",
        "push",
        "-q",
        "-m",
        "pre-sync stash 2026-12-01: uncommitted other-stream edits before ff to origin/main",
    )
    return _git(mirror_path, "rev-parse", "refs/stash")


def test_should_drop_its_stash_once_every_stashed_file_matches_the_new_head(
    tmp_path: Path,
) -> None:
    mirror_path, remote_tip = (
        _mirror_behind_remote_with_a_copied_file_and_a_deleted_file_left(tmp_path)
    )
    _push_sync_stash(mirror_path, "new\n")
    log_path = tmp_path / "sync.log"

    assert (
        _run_sync(mirror_path, log_path, "-StashDirty", "-Mirror")
        == _SUCCESS_EXIT_CODE
    )
    assert _git(mirror_path, "rev-parse", "HEAD") == remote_tip
    assert "dropped spent pre-sync stash entry" in log_path.read_text(encoding="utf-8")
    assert _git(mirror_path, "stash", "list") == ""


def test_should_keep_a_sync_stash_that_still_differs_from_head(tmp_path: Path) -> None:
    mirror_path, _, remote_tip = _mirror_on_feature_branch_behind_remote(tmp_path)
    _git(mirror_path, "switch", "-q", "main")
    differing_stash = _push_sync_stash(mirror_path, "local edit\n")
    spent_stash = _push_sync_stash(mirror_path, "new\n")
    log_path = tmp_path / "sync.log"

    assert (
        _run_sync(mirror_path, log_path, "-StashDirty", "-Mirror")
        == _SUCCESS_EXIT_CODE
    )
    assert _git(mirror_path, "rev-parse", "HEAD") == remote_tip
    assert _git(mirror_path, "stash", "list", "--format=%H") == differing_stash
    assert spent_stash in log_path.read_text(encoding="utf-8")


def test_should_exit_non_zero_when_kept_sync_stashes_pile_up(tmp_path: Path) -> None:
    mirror_path, _, _ = _mirror_on_feature_branch_behind_remote(
        tmp_path, should_advance_remote=False
    )
    _git(mirror_path, "switch", "-q", "main")
    all_kept_stashes = [
        _push_sync_stash(mirror_path, f"local edit {each_index}\n")
        for each_index in range(_MAX_KEPT_SYNC_STASHES + 1)
    ]
    log_path = tmp_path / "sync.log"

    assert (
        _run_sync(mirror_path, log_path, "-StashDirty", "-Mirror")
        == _KEPT_STASHES_EXIT_CODE
    )
    assert len(_git(mirror_path, "stash", "list").splitlines()) == len(
        all_kept_stashes
    )
    assert "pre-sync stash entries still differ from HEAD" in log_path.read_text(
        encoding="utf-8"
    )
