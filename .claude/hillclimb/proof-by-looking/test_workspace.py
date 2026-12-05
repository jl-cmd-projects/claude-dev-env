from pathlib import Path

import pytest

from proof_eval_support.config.constants import AGENTS_FILE_NAME, CLAUDE_FILE_NAME
from proof_eval_support.workspace import (
    agents_bytes,
    prepare_workspace,
    workspace_files,
)
from session_eval_support.session import remove_workspace


def test_workspace_files_hold_the_fixture_the_rules_and_an_importing_claude_file() -> (
    None
):
    bytes_by_path = workspace_files("c03", b"- **Rule.** Text.\n")

    assert "notes.txt" in bytes_by_path
    assert bytes_by_path[AGENTS_FILE_NAME] == b"- **Rule.** Text.\n"
    assert bytes_by_path[CLAUDE_FILE_NAME] == b"@AGENTS.md\n"


def test_the_chart_workspace_keeps_its_nested_fixture_paths() -> None:
    all_paths = set(workspace_files("c01", b"rules"))

    assert {"lib/minichart.js", "data/sales.json"} <= all_paths


def test_an_arm_with_a_path_reads_the_working_tree_file() -> None:
    assert agents_bytes({"path": "packages/claude-dev-env/AGENTS.md"}).startswith(
        b"Every rule below"
    )


def test_an_arm_with_a_ref_reads_the_file_at_that_commit() -> None:
    assert agents_bytes({"ref": "8aa9fcce6bb05980802db0bc18af83f325567dba"}).startswith(
        b"Every rule below"
    )


def test_prepare_workspace_writes_the_files_into_a_committed_git_repository() -> None:
    workspace = prepare_workspace(
        {"nested/file.txt": b"hello", AGENTS_FILE_NAME: b"rules"}
    )
    try:
        assert (workspace / "nested" / "file.txt").read_bytes() == b"hello"
        assert (workspace / ".git").is_dir()
    finally:
        remove_workspace(workspace)

    assert not Path(workspace).exists()


def test_prepare_workspace_commits_even_when_the_global_hooks_path_holds_a_failing_hook(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    hooks_directory = tmp_path / "hooks"
    hooks_directory.mkdir()
    (hooks_directory / "pre-commit").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8", newline="\n")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.hooksPath")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", str(hooks_directory))

    workspace = prepare_workspace({AGENTS_FILE_NAME: b"rules"})
    remove_workspace(workspace)

    assert not workspace.exists()
