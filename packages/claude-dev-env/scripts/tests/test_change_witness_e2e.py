from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from pr_verification.config.witness_constants import (
    BROKEN_EXIT_CODE,
    ERROR_EXIT_CODE,
    QUESTION_EXIT_CODE,
    SAFE_EXIT_CODE,
    UTF8_ENCODING,
)

CLI_SCRIPT = Path(__file__).resolve().parents[1] / "change_witness.py"


def _git(repo_path: Path, *all_arguments: str) -> None:
    subprocess.run(
        ["git", *all_arguments],
        cwd=repo_path,
        capture_output=True,
        text=True,
        encoding=UTF8_ENCODING,
        check=True,
    )


def _create_repo(
    tmp_path: Path,
    name: str,
    base_code: str,
    head_code: str,
) -> Path:
    repo_path = tmp_path / name
    repo_path.mkdir()
    _git(repo_path, "init")
    _git(repo_path, "config", "user.email", "witness@example.com")
    _git(repo_path, "config", "user.name", "Witness E2E")
    (repo_path / "calc.py").write_text(base_code, encoding=UTF8_ENCODING)
    _git(repo_path, "add", ".")
    _git(repo_path, "commit", "-m", "base")
    _git(repo_path, "tag", "base_ref")
    (repo_path / "calc.py").write_text(head_code, encoding=UTF8_ENCODING)
    _git(repo_path, "add", ".")
    _git(repo_path, "commit", "-m", "head")
    return repo_path


def _run_cli(
    repo_path: Path, request_text: str, extra_args: tuple[str, ...] = ()
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(CLI_SCRIPT),
            "--repo",
            str(repo_path),
            "--base",
            "base_ref",
            "--head",
            "HEAD",
            "--request",
            request_text,
            *extra_args,
        ],
        capture_output=True,
        text=True,
        encoding=UTF8_ENCODING,
        check=False,
    )


def test_change_witness_cli_e2e_verdicts_and_json(tmp_path: Path) -> None:
    safe_repo = _create_repo(
        tmp_path,
        "safe_repo",
        "def clamp(limit: int) -> int:\n    return max(0, limit)\n",
        "def clamp(limit: int) -> int:\n    return limit if limit > 0 else 0\n",
    )
    safe_result = _run_cli(safe_repo, "Refactor clamp", ("--json",))
    assert safe_result.returncode == SAFE_EXIT_CODE
    payload = json.loads(safe_result.stdout)
    assert payload["verdict"]["kind"] == "safe"

    broken_repo = _create_repo(
        tmp_path,
        "broken_repo",
        "def clamp(limit: int) -> int:\n    return max(0, limit)\n",
        "def clamp(limit: int) -> int:\n    return limit if limit > 1 else 0\n",
    )
    broken_result = _run_cli(broken_repo, "Refactor clamp")
    assert broken_result.returncode == BROKEN_EXIT_CODE
    assert "failing_input: calc.py::clamp(1)" in broken_result.stdout

    question_repo = _create_repo(
        tmp_path,
        "question_repo",
        "def price(amount: int) -> int:\n    return amount - 1 if amount > 0 else 0\n",
        "def price(amount: int) -> int:\n    return amount - 2 if amount > 1 else 0\n",
    )
    question_result = _run_cli(question_repo, "Improve pricing")
    assert question_result.returncode == QUESTION_EXIT_CODE
    assert "question:" in question_result.stdout

    missing_result = subprocess.run(
        [
            sys.executable,
            str(CLI_SCRIPT),
            "--repo",
            str(safe_repo),
            "--base",
            "missing-ref",
            "--head",
            "HEAD",
        ],
        capture_output=True,
        text=True,
        encoding=UTF8_ENCODING,
        check=False,
    )
    assert missing_result.returncode == ERROR_EXIT_CODE
