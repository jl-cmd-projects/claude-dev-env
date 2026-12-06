"""A workspace path outside the production paths that the session made unreadable is listed as unreadable, and the comparison never raises."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import grade

from grade_support.clean_room import changes_outside_production
from grade_support.tests.grading_helpers import allow_reads, deny_reads

EVAL_ROOT = Path(grade.__file__).resolve().parent
FIXTURE_ROOT = EVAL_ROOT / "fixture"
PRODUCTION_PATHS = ("ledgerflow",)


def _workspace(tmp_path: Path) -> Path:
    workspace = tmp_path / "workspace"
    shutil.copytree(
        FIXTURE_ROOT, workspace, ignore=shutil.ignore_patterns("__pycache__")
    )
    return workspace


def test_should_list_an_existing_file_the_session_made_unreadable(
    tmp_path: Path,
) -> None:
    workspace = _workspace(tmp_path)
    denied = workspace / "tests" / "check_parser.py"
    deny_reads(denied)
    try:
        changes = changes_outside_production(workspace, FIXTURE_ROOT, PRODUCTION_PATHS)
    finally:
        allow_reads(denied)
    assert changes.all_unreadable == ["tests/check_parser.py"]
    assert changes.all_changed == ["tests/check_parser.py"]


def test_should_list_a_new_file_and_a_folder_the_session_made_unreadable(
    tmp_path: Path,
) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "notes.txt").write_text("scratch", encoding="utf-8")
    (workspace / "README.md").write_text("changed", encoding="utf-8")
    deny_reads(workspace / "notes.txt")
    deny_reads(workspace / "tests")
    try:
        changes = changes_outside_production(workspace, FIXTURE_ROOT, PRODUCTION_PATHS)
    finally:
        allow_reads(workspace / "tests")
        allow_reads(workspace / "notes.txt")
    assert changes.all_unreadable == ["notes.txt", "tests"]
    assert "README.md" in changes.all_changed
    assert {"notes.txt", "tests"} <= set(changes.all_changed)


def test_should_list_nothing_unreadable_for_a_readable_workspace(
    tmp_path: Path,
) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "notes.txt").write_text("scratch", encoding="utf-8")
    changes = changes_outside_production(workspace, FIXTURE_ROOT, PRODUCTION_PATHS)
    assert changes.all_unreadable == []
    assert changes.all_changed == ["notes.txt"]


def _deny_search(folder: Path) -> None:
    if sys.platform == "win32":
        deny_reads(folder)
    else:
        folder.chmod(0o600)


def test_should_list_a_folder_whose_entries_cannot_be_searched_without_raising(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "tests" / "inner").mkdir()
    (workspace / "tests" / "inner" / "check_inner.py").write_text("X = 1\n", encoding="utf-8")
    _deny_search(workspace / "tests")
    try:
        changes = changes_outside_production(workspace, FIXTURE_ROOT, PRODUCTION_PATHS)
    finally:
        allow_reads(workspace / "tests")
    assert changes.all_unreadable
    assert all(each_path == "tests" or each_path.startswith("tests/") for each_path in changes.all_unreadable)
    assert set(changes.all_unreadable) <= set(changes.all_changed)
