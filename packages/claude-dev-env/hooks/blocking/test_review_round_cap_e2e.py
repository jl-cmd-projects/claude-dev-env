"""End-to-end run of the review round cap: the recorder and the gate as the processes a session starts."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
RECORDER = PACKAGE_ROOT / "scripts" / "merge_review_receipt.py"
GATE = PACKAGE_ROOT / "hooks" / "blocking" / "merge_review_gate.py"
CREATE_COMMAND = "gh pr create --repo acme/tools --base main --head feature --title t --body b"
FINDINGS_OPEN_EXIT_CODE = 1
USAGE_ERROR_EXIT_CODE = 2


def _git(checkout: Path, *all_arguments: str) -> str:
    all_identity_options = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    return subprocess.run(
        ["git", "-C", str(checkout), *all_identity_options, *all_arguments],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CLAUDE_MERGE_REVIEW_RECEIPT_DIR", str(tmp_path / "receipts"))
    monkeypatch.setenv("GH_CONFIG_DIR", str(tmp_path / "signed-out"))
    for each_name in ("GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.delenv(each_name, raising=False)
    monkeypatch.delenv("CLAUDE_MERGE_REVIEW_EXEMPT_REPOSITORIES", raising=False)
    folder = tmp_path / "checkout"
    subprocess.run(["git", "init", "-q", "-b", "main", str(folder)], check=True)
    _git(folder, "commit", "-q", "--allow-empty", "-m", "base")
    _git(folder, "remote", "add", "origin", "https://github.com/acme/tools.git")
    _git(folder, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(folder, "switch", "-qc", "feature")
    return folder


def _commit_round(checkout: Path, round_number: int) -> str:
    (checkout / "feature.txt").write_text(f"round {round_number}\n", encoding="utf-8")
    _git(checkout, "add", ".")
    _git(checkout, "commit", "-qm", f"round {round_number}")
    return _git(checkout, "rev-parse", "HEAD")


def _record(checkout: Path, head: str, findings: int, *all_options: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(RECORDER), "acme/tools", "open", head, str(findings), *all_options],
        cwd=checkout,
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        check=False,
    )


def test_session_should_be_stopped_at_a_fifth_round_unless_the_fourth_found_a_security_problem(
    checkout: Path,
) -> None:
    all_heads = [_commit_round(checkout, each_round) for each_round in range(1, 6)]
    for each_head in all_heads[:4]:
        assert _record(checkout, each_head, 1).returncode == FINDINGS_OPEN_EXIT_CODE

    refused = _record(checkout, all_heads[4], 0)
    assert refused.returncode == USAGE_ERROR_EXIT_CODE
    assert "follow-up pull request" in refused.stderr

    assert _record(checkout, all_heads[3], 1, "--security", "1").returncode == FINDINGS_OPEN_EXIT_CODE
    assert _record(checkout, all_heads[4], 0).stdout.startswith("CLEAN")


def test_session_that_opens_an_unreviewed_branch_should_be_told_the_round_cap(checkout: Path) -> None:
    _commit_round(checkout, 1)
    payload = {
        "tool_name": "Bash",
        "tool_input": {"command": CREATE_COMMAND},
        "cwd": str(checkout),
    }
    finished = subprocess.run(
        [sys.executable, str(GATE)],
        input=json.dumps(payload),
        cwd=checkout,
        capture_output=True,
        text=True,
        check=True,
    )
    answer = json.loads(finished.stdout)["hookSpecificOutput"]
    assert answer["permissionDecision"] == "deny"
    assert "follow-up pull request" in answer["permissionDecisionReason"]
