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

from policy_lint import ReportFormat, SelectionRunFatal, Severity, lint_changed_files, render_report

_CLEAN_ENV = {each_key: each_val for each_key, each_val in os.environ.items() if not each_key.upper().startswith("GIT_")}


def _run_git(repo: Path, *args: str) -> None:
    completed = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False, env=_CLEAN_ENV)
    assert completed.returncode == 0, completed.stderr


def _write_files(repo: Path, all_files: dict[str, str], commit_message: str | None = None) -> None:
    for each_rel, each_text in all_files.items():
        path = repo / each_rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(each_text, encoding="utf-8")
    if commit_message is not None:
        _run_git(repo, "add", "-A")
        _run_git(repo, "commit", "--quiet", "-m", commit_message)


def _run_cli(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(_SCRIPTS_DIRECTORY / "cde_lint.py"), *args], cwd=repo, capture_output=True, text=True, check=False, env=_CLEAN_ENV)


@pytest.fixture
def workspace_repo() -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="workspace_repo_") as directory_name:
        repo = Path(directory_name)
        _run_git(repo, "init", "--quiet", "-b", "main")
        for key, setting in (("user.name", "Caller Tests"), ("user.email", "caller@example.invalid"), ("commit.gpgsign", "false"), ("core.autocrlf", "false")):
            _run_git(repo, "config", key, setting)
        yield repo


def test_public_entry_reports_all_finding_classes_scopes_and_validates(workspace_repo: Path) -> None:
    sum_body = "    total = 0\n    for each_value in all_values:\n        total += each_value\n    return total\n"
    _write_files(workspace_repo, {
        "pkg/sibling.py": f'"""Sibling."""\n\n\ndef compute_total(all_values: list[int]) -> int:\n{sum_body}',
        "pkg/test_sibling.py": 'from pkg.sibling import compute_total\n\n\ndef test_compute_total() -> None:\n    assert compute_total([1, 2]) == 3\n',
        "pkg/worker.py": '"""Worker."""\n\n\ndef run_worker(count: int) -> int:\n    return count\n',
        "pkg/test_worker.py": 'from pkg.worker import run_worker\n\n\ndef test_run_worker() -> None:\n    assert run_worker(1) == 1\n',
        "pkg/clean.py": '"""Clean."""\n\n\ndef keep() -> int:\n    return 1\n',
    }, "initial commit")
    _run_git(workspace_repo, "checkout", "--quiet", "-b", "feature")
    _write_files(workspace_repo, {
        "pkg/clean.py": '"""Clean."""\n\n\ndef keep() -> int:\n    return 2\n',
        "pkg/worker.py": f'"""Worker."""\n\n\ndef run_worker(count: int) -> int:\n    return count\n\n\ndef copied_total(all_values: list[int]) -> int:\n{sum_body}\n\ndef premium_request_quota(limit: int) -> int:\n    return limit\n',
        "docs/notes.md": "The premium-request-budget setting limits calls.\n",
    }, "feature changes")

    report = lint_changed_files(workspace_repo, base_revision="main")
    assert report.failed_rules == () and report.exit_code == 1
    assert {"code-rules", "terminology-sweep"} <= {each.rule_id for each in report.diagnostics}
    assert "code-rules/paired-test-missing-function" in {each.check_id for each in report.diagnostics}
    assert any("duplicates sibling.py::compute_total" in each.message for each in report.diagnostics)
    cli_base = _run_cli(workspace_repo, "--base", "main", "--format", "json")
    assert cli_base.returncode == report.exit_code and json.loads(cli_base.stdout) == json.loads(render_report(report, ReportFormat.JSON))

    scoped = lint_changed_files(workspace_repo, ["pkg/clean.py"], base_revision="main")
    assert scoped.failed_rules == () and [each_path.as_posix() for each_path in scoped.checked_documents] == ["pkg/clean.py"] and all(each.severity is not Severity.ERROR for each in scoped.diagnostics)
    empty = lint_changed_files(workspace_repo, [], base_revision="main")
    assert empty.checked_documents == () and empty.diagnostics == () and empty.exit_code == 0

    _write_files(workspace_repo, {"pkg/other.py": '"""Other."""\n\n\ndef other() -> int:\n    try:\n        return 2\n    except:\n        return 0\n'})
    _run_git(workspace_repo, "add", "pkg/other.py")
    staged = lint_changed_files(workspace_repo, ["pkg/other.py"], is_staged=True)
    assert staged.exit_code == 1 and [each_path.as_posix() for each_path in staged.checked_documents] == ["pkg/other.py"] and any(each.rule_id == "code-rules" and "except" in each.message.lower() for each in staged.diagnostics)
    cli_staged = _run_cli(workspace_repo, "--staged", "--paths", "pkg/other.py", "--format", "json")
    assert cli_staged.returncode == 1 and json.loads(cli_staged.stdout) == json.loads(render_report(staged, ReportFormat.JSON))
    assert lint_changed_files(workspace_repo, ["pkg/other.py"]).exit_code == 1

    with pytest.raises(ValueError, match="not both"):
        lint_changed_files(workspace_repo, base_revision="main", is_staged=True)
    with pytest.raises(ValueError, match="Provide"):
        lint_changed_files(workspace_repo)
    with pytest.raises(SelectionRunFatal, match="outside"):
        lint_changed_files(workspace_repo, [workspace_repo.parent / "outside.py"], base_revision="main")
    bad_cli = _run_cli(workspace_repo, "--files", "pkg/other.py", "--paths", "pkg/other.py")
    assert bad_cli.returncode == 2 and "--paths requires --base or --staged" in bad_cli.stderr
