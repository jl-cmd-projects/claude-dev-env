"""Behavioral tests for the public policy_lint entry used by outside callers."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

_SCRIPTS_DIRECTORY = Path(__file__).resolve().parents[1]
if str(_SCRIPTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIRECTORY))

from policy_lint import (
    ReportFormat,
    SelectionRunFatal,
    Severity,
    lint_changed_files,
    render_report,
)

_CDE_LINT_SCRIPT = _SCRIPTS_DIRECTORY / "cde_lint.py"


@pytest.fixture
def workspace_repo() -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="workspace_repo_") as directory_name:
        repository_root = Path(directory_name)
        _run_git(repository_root, "init", "--quiet", "-b", "main")
        _run_git(repository_root, "config", "user.name", "Caller Tests")
        _run_git(repository_root, "config", "user.email", "caller@example.invalid")
        _run_git(repository_root, "config", "commit.gpgsign", "false")
        _run_git(repository_root, "config", "core.autocrlf", "false")
        yield repository_root


def _clean_git_environment() -> dict[str, str]:
    return {
        each_key: each_value
        for each_key, each_value in os.environ.items()
        if not each_key.upper().startswith("GIT_")
    }


def _run_git(repository_root: Path, *all_arguments: str) -> None:
    completed = subprocess.run(
        ["git", *all_arguments],
        cwd=repository_root,
        capture_output=True,
        text=True,
        check=False,
        env=_clean_git_environment(),
    )
    assert completed.returncode == 0, completed.stderr


def _write_file(repository_root: Path, relative_path: str, content: str) -> Path:
    file_path = repository_root / relative_path
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(content, encoding="utf-8")
    return file_path


def _commit_all(repository_root: Path, message: str) -> None:
    _run_git(repository_root, "add", "-A")
    _run_git(repository_root, "commit", "--quiet", "-m", message)


def _run_cde_lint_cli(
    repository_root: Path, *all_arguments: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(_CDE_LINT_SCRIPT), *all_arguments],
        cwd=repository_root,
        capture_output=True,
        text=True,
        check=False,
        env=_clean_git_environment(),
    )


def test_public_entry_reports_all_finding_classes_on_base_changes(
    workspace_repo: Path,
) -> None:
    _write_file(
        workspace_repo,
        "pkg/sibling.py",
        '"""Sibling module."""\n\n\n'
        "def compute_total(all_values: list[int]) -> int:\n"
        '    """Sum values."""\n'
        "    total = 0\n"
        "    for each_value in all_values:\n"
        "        total += each_value\n"
        "    return total\n",
    )
    _write_file(
        workspace_repo,
        "pkg/test_sibling.py",
        '"""Sibling test."""\n\n'
        "from pkg.sibling import compute_total\n\n\n"
        "def test_compute_total() -> None:\n"
        "    assert compute_total([1, 2]) == 3\n",
    )
    _write_file(
        workspace_repo,
        "pkg/worker.py",
        '"""Worker module."""\n\n\n'
        "def run_worker(count: int) -> int:\n"
        '    """Return count."""\n'
        "    return count\n",
    )
    _write_file(
        workspace_repo,
        "pkg/test_worker.py",
        '"""Worker tests."""\n\n'
        "from pkg.worker import run_worker\n\n\n"
        "def test_run_worker() -> None:\n"
        "    assert run_worker(1) == 1\n",
    )
    _commit_all(workspace_repo, "initial commit")
    _run_git(workspace_repo, "checkout", "--quiet", "-b", "feature")

    _write_file(
        workspace_repo,
        "pkg/worker.py",
        '"""Worker module."""\n\n\n'
        "def run_worker(count: int) -> int:\n"
        '    """Return count."""\n'
        "    return count\n\n\n"
        "def copied_total(all_values: list[int]) -> int:\n"
        '    """Duplicate sibling helper."""\n'
        "    total = 0\n"
        "    for each_value in all_values:\n"
        "        total += each_value\n"
        "    return total\n\n\n"
        "def premium_request_quota(limit: int) -> int:\n"
        '    """Uncovered helper."""\n'
        "    return limit\n",
    )
    _write_file(
        workspace_repo,
        "docs/notes.md",
        "The premium-request-budget setting limits calls.\n",
    )
    _commit_all(workspace_repo, "feature changes")

    report = lint_changed_files(workspace_repo, base_revision="main")

    all_rule_ids = {each_diagnostic.rule_id for each_diagnostic in report.diagnostics}
    all_check_ids = {
        each_diagnostic.check_id for each_diagnostic in report.diagnostics
    }
    assert report.failed_rules == ()
    assert report.exit_code == 1
    assert "code-rules" in all_rule_ids
    assert "terminology-sweep" in all_rule_ids
    assert "code-rules/paired-test-missing-function" in all_check_ids
    assert any(
        "duplicates sibling.py::compute_total" in each_diagnostic.message
        for each_diagnostic in report.diagnostics
    )

    cli_result = _run_cde_lint_cli(
        workspace_repo, "--base", "main", "--format", "json"
    )
    assert cli_result.returncode == report.exit_code
    assert json.loads(cli_result.stdout) == json.loads(
        render_report(report, ReportFormat.JSON)
    )


def test_public_entry_scopes_base_and_staged_checks_to_requested_paths(
    workspace_repo: Path,
) -> None:
    _write_file(workspace_repo, "pkg/clean.py", '"""Clean."""\n\n\ndef keep() -> int:\n    return 1\n')
    _write_file(workspace_repo, "pkg/other.py", '"""Other."""\n\n\ndef other() -> int:\n    return 1\n')
    _commit_all(workspace_repo, "base")
    _run_git(workspace_repo, "checkout", "--quiet", "-b", "feature")

    _write_file(
        workspace_repo,
        "pkg/clean.py",
        '"""Clean."""\n\n\ndef keep() -> int:\n    return 2\n',
    )
    _write_file(
        workspace_repo,
        "pkg/other.py",
        '"""Other."""\n\n\ndef other() -> int:\n    try:\n        return 2\n    except:\n        return 0\n',
    )
    _write_file(
        workspace_repo,
        "docs/other.md",
        "The other-policy-budget value changed.\n",
    )

    scoped_base_report = lint_changed_files(
        workspace_repo,
        ["pkg/clean.py"],
        base_revision="main",
    )
    assert scoped_base_report.failed_rules == ()
    assert [each.as_posix() for each in scoped_base_report.checked_documents] == [
        "pkg/clean.py"
    ]
    assert all(
        each.severity is not Severity.ERROR for each in scoped_base_report.diagnostics
    )

    empty_scope_report = lint_changed_files(
        workspace_repo,
        [],
        base_revision="main",
    )
    assert empty_scope_report.checked_documents == ()
    assert empty_scope_report.diagnostics == ()
    assert empty_scope_report.exit_code == 0

    _run_git(workspace_repo, "add", "-A")
    staged_report = lint_changed_files(
        workspace_repo,
        ["pkg/other.py"],
        is_staged=True,
    )
    assert staged_report.exit_code == 1
    assert [each.as_posix() for each in staged_report.checked_documents] == [
        "pkg/other.py"
    ]
    assert any(
        each.rule_id == "code-rules" and "except" in each.message.lower()
        for each in staged_report.diagnostics
    )

    cli_result = _run_cde_lint_cli(
        workspace_repo, "--staged", "--paths", "pkg/other.py", "--format", "json"
    )
    assert cli_result.returncode == 1
    assert json.loads(cli_result.stdout) == json.loads(
        render_report(staged_report, ReportFormat.JSON)
    )


def test_public_entry_checks_explicit_worktree_files_and_validates_inputs(
    workspace_repo: Path,
) -> None:
    _write_file(
        workspace_repo,
        "pkg/bad.py",
        '"""Bad."""\n\n\ndef run() -> int:\n    try:\n        return 1\n    except:\n        return 0\n',
    )
    _commit_all(workspace_repo, "seed")

    report = lint_changed_files(workspace_repo, ["pkg/bad.py"])
    assert report.exit_code == 1
    assert any(each.rule_id == "code-rules" for each in report.diagnostics)

    with pytest.raises(ValueError, match="not both"):
        lint_changed_files(workspace_repo, base_revision="main", is_staged=True)
    with pytest.raises(ValueError, match="Provide"):
        lint_changed_files(workspace_repo)
    with pytest.raises(SelectionRunFatal, match="outside"):
        lint_changed_files(
            workspace_repo,
            [workspace_repo.parent / "outside.py"],
            base_revision="main",
        )

    bad_cli = _run_cde_lint_cli(
        workspace_repo, "--files", "pkg/bad.py", "--paths", "pkg/bad.py"
    )
    assert bad_cli.returncode == 2
    assert "--paths requires --base or --staged" in bad_cli.stderr
