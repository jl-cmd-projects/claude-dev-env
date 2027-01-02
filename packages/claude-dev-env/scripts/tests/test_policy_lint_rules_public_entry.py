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
_CLEAN_ENV = {each_key: each_setting for each_key, each_setting in os.environ.items() if not each_key.upper().startswith("GIT_")}


def _run_git(repo: Path, *all_arguments: str) -> None:
    completed = subprocess.run(["git", *all_arguments], cwd=repo, capture_output=True, text=True, check=False, env=_CLEAN_ENV)
    assert completed.returncode == 0, completed.stderr


def _write_files(repo: Path, all_files: dict[str, str], commit_message: str | None = None) -> None:
    for each_rel, each_text in all_files.items():
        path = repo / each_rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(each_text, encoding="utf-8")
    if commit_message is not None:
        _run_git(repo, "add", "-A")
        _run_git(repo, "commit", "--quiet", "-m", commit_message)


def _run_cli(repo: Path, *all_arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(_CDE_LINT_SCRIPT), *all_arguments],
        cwd=repo, capture_output=True, text=True, check=False, env=_CLEAN_ENV,
    )


@pytest.fixture
def workspace_repo() -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="workspace_repo_") as directory_name:
        repo = Path(directory_name)
        _run_git(repo, "init", "--quiet", "-b", "main")
        for setting_key, setting_text in (("user.name", "Caller Tests"), ("user.email", "caller@example.invalid"), ("commit.gpgsign", "false"), ("core.autocrlf", "false")):
            _run_git(repo, "config", setting_key, setting_text)
        yield repo


def test_public_entry_reports_all_finding_classes_on_base_changes(workspace_repo: Path) -> None:
    sum_body = "    total = 0\n    for each_value in all_values:\n        total += each_value\n    return total\n"
    _write_files(
        workspace_repo,
        {
            "pkg/sibling.py": f'"""Sibling."""\n\n\ndef compute_total(all_values: list[int]) -> int:\n    """Sum."""\n{sum_body}',
            "pkg/test_sibling.py": '"""Test."""\n\nfrom pkg.sibling import compute_total\n\n\ndef test_compute_total() -> None:\n    assert compute_total([1, 2]) == 3\n',
            "pkg/worker.py": '"""Worker."""\n\n\ndef run_worker(count: int) -> int:\n    """Return count."""\n    return count\n',
            "pkg/test_worker.py": '"""Test."""\n\nfrom pkg.worker import run_worker\n\n\ndef test_run_worker() -> None:\n    assert run_worker(1) == 1\n',
        },
        "initial commit",
    )
    _run_git(workspace_repo, "checkout", "--quiet", "-b", "feature")
    _write_files(
        workspace_repo,
        {
            "pkg/worker.py": (
                '"""Worker."""\n\n\ndef run_worker(count: int) -> int:\n    """Return count."""\n    return count\n\n\n'
                f'def copied_total(all_values: list[int]) -> int:\n    """Copy."""\n{sum_body}\n\n'
                'def premium_request_quota(limit: int) -> int:\n    """Uncovered."""\n    return limit\n'
            ),
            "docs/notes.md": "The premium-request-budget setting limits calls.\n",
        },
        "feature changes",
    )

    report = lint_changed_files(workspace_repo, base_revision="main")
    all_rule_ids = {each.rule_id for each in report.diagnostics}
    all_check_ids = {each.check_id for each in report.diagnostics}
    assert report.failed_rules == () and report.exit_code == 1
    assert {"code-rules", "terminology-sweep"} <= all_rule_ids
    assert "code-rules/paired-test-missing-function" in all_check_ids
    assert any("duplicates sibling.py::compute_total" in each.message for each in report.diagnostics)

    cli_result = _run_cli(workspace_repo, "--base", "main", "--format", "json")
    assert cli_result.returncode == report.exit_code
    assert json.loads(cli_result.stdout) == json.loads(render_report(report, ReportFormat.JSON))


def test_public_entry_scopes_base_and_staged_checks_to_requested_paths(workspace_repo: Path) -> None:
    _write_files(
        workspace_repo,
        {
            "pkg/clean.py": '"""Clean."""\n\n\ndef keep() -> int:\n    return 1\n',
            "pkg/other.py": '"""Other."""\n\n\ndef other() -> int:\n    return 1\n',
        },
        "base",
    )
    _run_git(workspace_repo, "checkout", "--quiet", "-b", "feature")
    _write_files(
        workspace_repo,
        {
            "pkg/clean.py": '"""Clean."""\n\n\ndef keep() -> int:\n    return 2\n',
            "pkg/other.py": '"""Other."""\n\n\ndef other() -> int:\n    try:\n        return 2\n    except:\n        return 0\n',
            "docs/other.md": "The other-policy-budget value changed.\n",
        },
    )

    scoped_base = lint_changed_files(workspace_repo, ["pkg/clean.py"], base_revision="main")
    assert scoped_base.failed_rules == ()
    assert [each.as_posix() for each in scoped_base.checked_documents] == ["pkg/clean.py"]
    assert all(each.severity is not Severity.ERROR for each in scoped_base.diagnostics)

    empty_scope = lint_changed_files(workspace_repo, [], base_revision="main")
    assert empty_scope.checked_documents == () and empty_scope.diagnostics == () and empty_scope.exit_code == 0

    _run_git(workspace_repo, "add", "-A")
    staged = lint_changed_files(workspace_repo, ["pkg/other.py"], is_staged=True)
    assert staged.exit_code == 1
    assert [each.as_posix() for each in staged.checked_documents] == ["pkg/other.py"]
    assert any(each.rule_id == "code-rules" and "except" in each.message.lower() for each in staged.diagnostics)

    cli_result = _run_cli(workspace_repo, "--staged", "--paths", "pkg/other.py", "--format", "json")
    assert cli_result.returncode == 1
    assert json.loads(cli_result.stdout) == json.loads(render_report(staged, ReportFormat.JSON))


def test_public_entry_checks_explicit_worktree_files_and_validates_inputs(workspace_repo: Path) -> None:
    _write_files(
        workspace_repo,
        {"pkg/bad.py": '"""Bad."""\n\n\ndef run() -> int:\n    try:\n        return 1\n    except:\n        return 0\n'},
        "seed",
    )
    report = lint_changed_files(workspace_repo, ["pkg/bad.py"])
    assert report.exit_code == 1
    assert any(each.rule_id == "code-rules" for each in report.diagnostics)

    with pytest.raises(ValueError, match="not both"):
        lint_changed_files(workspace_repo, base_revision="main", is_staged=True)
    with pytest.raises(ValueError, match="Provide"):
        lint_changed_files(workspace_repo)
    with pytest.raises(SelectionRunFatal, match="outside"):
        lint_changed_files(workspace_repo, [workspace_repo.parent / "outside.py"], base_revision="main")

    bad_cli = _run_cli(workspace_repo, "--files", "pkg/bad.py", "--paths", "pkg/bad.py")
    assert bad_cli.returncode == 2
    assert "--paths requires --base or --staged" in bad_cli.stderr
