"""End-to-end tests of the combined cleanup commands over a scratch repository."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

HOOK_FOLDER = Path(__file__).resolve().parent
COMBINED = "all-parts"
READER_TEXT = "def reader():\n    return 1\n"
CLEAN_WRITER_TEXT = "def writer():\n    return 2\n"


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    folder = tmp_path / "checkout"
    folder.mkdir()
    _git(folder, "init", "-q", "-b", "main")
    _git(folder, "config", "user.name", "t")
    _git(folder, "config", "user.email", "t@example.com")
    _git(folder, "remote", "add", "origin", "https://github.com/Team/app.git")
    _commit(folder, "base.py", "BASE = 1\n")
    _git(folder, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(folder, "switch", "-q", "-c", "reader")
    _commit(folder, "reader.py", READER_TEXT)
    _git(folder, "update-ref", "refs/remotes/origin/reader", "HEAD")
    _git(folder, "switch", "-q", "-c", "writer", "main")
    _commit(folder, "writer.py", CLEAN_WRITER_TEXT + "UNUSED = 1\n")
    _git(folder, "switch", "-q", "-c", COMBINED, "main")
    _git(folder, "merge", "-q", "--no-edit", "reader", "writer")
    return folder


def _git(folder: Path, *all_words: str) -> None:
    subprocess.run(["git", *all_words], cwd=folder, check=True, capture_output=True)


def _commit(folder: Path, file_name: str, text: str) -> None:
    (folder / file_name).write_text(text, encoding="utf-8", newline="\n")
    _git(folder, "add", ".")
    _git(folder, "commit", "-q", "-m", file_name)


def _run(folder: Path, script: str, *all_words: str) -> str:
    completed = subprocess.run(
        [sys.executable, str(HOOK_FOLDER / script), *all_words], cwd=folder, capture_output=True, text=True
    )
    assert completed.returncode == int(bool(completed.stderr)), completed.stderr
    return completed.stderr


def _record(folder: Path) -> str:
    return _run(folder, "stack_cleanup.py", "record", "--combined", COMBINED, "origin/reader", "writer")


def _check(folder: Path, branch: str, count: int) -> str:
    return _run(folder, "stack_cleanup.py", "check", "--count", str(count), branch)


def _write_cleanup_record(folder: Path) -> None:
    all_mode_words = ("--mode", "targeted-mode", "--lanes", "speed-focused")
    _run(folder, "cleanup_push_gate.py", "write-record", *all_mode_words, "--pass1-summary", "unused name")


def _clean_the_combined_branch(folder: Path) -> None:
    _commit(folder, "writer.py", CLEAN_WRITER_TEXT)
    _write_cleanup_record(folder)


def _clean_the_stack(folder: Path) -> None:
    _clean_the_combined_branch(folder)
    _git(folder, "switch", "-q", "writer")
    _git(folder, "cherry-pick", COMBINED)
    assert _record(folder) == ""


def test_each_branch_of_a_cleaned_stack_is_covered_and_none_before(checkout: Path) -> None:
    assert "No combined cleanup" in _check(checkout, "reader", 2)
    assert "No cleanup is recorded" in _record(checkout)
    _clean_the_stack(checkout)
    assert _check(checkout, "reader", 2) == ""
    assert _check(checkout, "writer", 2) == ""
    assert "cleanup of 3 or more" in _check(checkout, "writer", 3)


def test_a_fix_left_on_the_combined_branch_is_named(checkout: Path) -> None:
    _clean_the_combined_branch(checkout)
    assert "hold different code in writer.py" in _record(checkout)


def test_a_conflict_between_branches_is_named(checkout: Path) -> None:
    _clean_the_combined_branch(checkout)
    _git(checkout, "switch", "-q", "writer")
    _commit(checkout, "reader.py", "other = 1\n")
    assert "writer conflicts with the branches before it in reader.py" in _record(checkout)


def test_a_later_cleanup_record_and_a_review_fix_on_top_stay_covered(checkout: Path) -> None:
    _clean_the_stack(checkout)
    _git(checkout, "switch", "-q", "-C", "writer", COMBINED)
    _write_cleanup_record(checkout)
    assert _record(checkout) == ""
    _write_cleanup_record(checkout)
    _commit(checkout, "writer.py", CLEAN_WRITER_TEXT + "FIXED = 1\n")
    assert _check(checkout, "writer", 2) == ""


def test_a_push_from_before_the_combined_fix_is_not_covered(checkout: Path) -> None:
    _git(checkout, "update-ref", "refs/remotes/origin/writer", "writer")
    _clean_the_stack(checkout)
    assert _check(checkout, "writer", 2) == ""
    assert "No combined cleanup" in _check(checkout, "origin/writer", 2)


@pytest.mark.parametrize(("extra_text", "is_covered"), [("", True), ("UNUSED = 1\n", False)])
def test_a_branch_cut_again_after_a_lower_one_lands_is_covered_while_it_holds_the_fix(
    checkout: Path, extra_text: str, is_covered: bool
) -> None:
    _clean_the_stack(checkout)
    _git(checkout, "switch", "-q", "main")
    _commit(checkout, "reader.py", READER_TEXT)
    _git(checkout, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(checkout, "switch", "-q", "-C", "writer")
    _commit(checkout, "writer.py", CLEAN_WRITER_TEXT + extra_text)
    assert (_check(checkout, "writer", 2) == "") is is_covered


def test_a_record_of_another_repository_covers_nothing(checkout: Path) -> None:
    _clean_the_stack(checkout)
    _git(checkout, "remote", "set-url", "origin", "https://github.com/Team/other.git")
    assert "No combined cleanup" in _check(checkout, "writer", 2)
