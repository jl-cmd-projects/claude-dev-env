"""Behavior tests for committed CLAUDE.md references."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_TESTS_DIRECTORY = Path(__file__).resolve().parent
if str(_TESTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIRECTORY))

from repository_checks.config.constants import (
    CHECK_ID_CLAUDE_MD_ORPHANS,
    FAILED_CHECK_EXIT_CODE,
    FINDINGS_EXIT_CODE,
)
from repository_policy_test_support import (
    commit_tracked_files,
    initialize_repository,
    patch_unreadable_named_file,
    run_policy,
    write_text,
)


def test_should_flag_a_broken_claude_md_file_reference(tmp_path: Path) -> None:
    repository_root = tmp_path / "repo"
    initialize_repository(repository_root)
    write_text(
        repository_root / "notes" / "CLAUDE.md",
        "# notes\n\n"
        "| File | Role |\n"
        "|---|---|\n"
        "| `absent_helper.py` | Missing helper |\n",
    )
    commit_tracked_files(repository_root)
    exit_code, stdout_text, _stderr_text = run_policy(repository_root)
    assert exit_code == FINDINGS_EXIT_CODE
    assert CHECK_ID_CLAUDE_MD_ORPHANS in stdout_text
    assert "notes/CLAUDE.md" in stdout_text
    assert "absent_helper.py" in stdout_text


def test_should_flag_a_reference_whose_file_exists_only_outside_the_repository(
    tmp_path: Path,
) -> None:
    repository_root = tmp_path / "repo"
    initialize_repository(repository_root)
    write_text(
        repository_root / "CLAUDE.md",
        "# root\n\n"
        "| File | Role |\n"
        "|---|---|\n"
        "| `outside_helper.py` | Lives in a sibling checkout |\n",
    )
    commit_tracked_files(repository_root)
    write_text(tmp_path / "sibling_checkout" / "outside_helper.py", "")
    exit_code, stdout_text, _stderr_text = run_policy(repository_root)
    assert exit_code == FINDINGS_EXIT_CODE
    assert CHECK_ID_CLAUDE_MD_ORPHANS in stdout_text
    assert "outside_helper.py" in stdout_text


def test_should_accept_a_reference_to_a_tracked_sibling_file(tmp_path: Path) -> None:
    repository_root = tmp_path / "repo"
    initialize_repository(repository_root)
    write_text(
        repository_root / "notes" / "CLAUDE.md",
        "# notes\n\n"
        "| File | Role |\n"
        "|---|---|\n"
        "| `present_helper.py` | Sibling helper |\n",
    )
    write_text(repository_root / "tools" / "present_helper.py", "")
    commit_tracked_files(repository_root)
    _exit_code, stdout_text, _stderr_text = run_policy(repository_root)
    assert CHECK_ID_CLAUDE_MD_ORPHANS not in stdout_text


def test_should_fail_closed_when_a_claude_md_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repository_root = tmp_path / "repo"
    initialize_repository(repository_root)
    write_text(
        repository_root / "notes" / "CLAUDE.md",
        "# notes\n\n"
        "| File | Role |\n"
        "|---|---|\n"
        "| `absent_helper.py` | Missing helper |\n",
    )
    commit_tracked_files(repository_root)
    patch_unreadable_named_file(monkeypatch, "CLAUDE.md", "unreadable")
    exit_code, stdout_text, _stderr_text = run_policy(repository_root)
    assert exit_code == FAILED_CHECK_EXIT_CODE
    assert CHECK_ID_CLAUDE_MD_ORPHANS in stdout_text
    assert "error: rule failed:" in stdout_text
