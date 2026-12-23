"""End-to-end tests for the round-4 follow-up pull request flow through CLI and hook entry points."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[3]
RECEIPT_SCRIPT = PACKAGE_ROOT / "scripts" / "merge_review_receipt.py"
GATE_SCRIPT = PACKAGE_ROOT / "hooks" / "blocking" / "merge_review_gate.py"
FOLLOW_UP_URL = "https://github.com/acme/tools/pull/99"
ISSUE_URL = "https://github.com/acme/tools/issues/99"


def _git(repo: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ["git", *arguments], cwd=repo, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def _init_branch_repo(tmp_path: Path) -> tuple[Path, list[str]]:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "--quiet", "-b", "main")
    _git(repo, "config", "user.name", "e2e")
    _git(repo, "config", "user.email", "e2e@example.com")
    _git(repo, "commit", "--quiet", "--allow-empty", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")
    _git(repo, "update-ref", "refs/remotes/origin/main", base)
    _git(repo, "checkout", "--quiet", "-b", "feature")
    all_heads: list[str] = []
    for index in range(4):
        _git(repo, "commit", "--quiet", "--allow-empty", "-m", f"round {index + 1}")
        all_heads.append(_git(repo, "rev-parse", "HEAD"))
    return repo, all_heads


def _install_gh_stub(bin_folder: Path) -> None:
    bin_folder.mkdir()
    payload = json.dumps(
        {
            "html_url": FOLLOW_UP_URL,
            "state": "open",
            "pull_request": {"merged_at": None},
            "body": "Follow-up to #12",
        }
    )
    stub_py = bin_folder / "gh_stub.py"
    stub_py.write_text(
        f"import sys\nif any(arg.endswith('issues/99') for arg in sys.argv[1:]):\n"
        f"    print({payload!r})\n    sys.exit(0)\nsys.exit(1)\n",
        encoding="utf-8",
    )
    if os.name == "nt":
        (bin_folder / "gh.cmd").write_text(
            f'@"{sys.executable}" "{stub_py}" %*\r\n', encoding="utf-8"
        )
    else:
        shim = bin_folder / "gh"
        shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{stub_py}" "$@"\n', encoding="utf-8")
        shim.chmod(0o755)


def _run_receipt(
    repo: Path, env: dict[str, str], *arguments: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(RECEIPT_SCRIPT), "acme/tools", *arguments],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _run_merge_gate(repo: Path, env: dict[str, str], head: str) -> dict[str, object] | None:
    event = {
        "tool_name": "mcp__github__merge_pull_request",
        "tool_input": {"owner": "acme", "repo": "tools", "pullNumber": 12, "expectedHeadSha": head},
        "cwd": str(repo),
    }
    completed = subprocess.run(
        [sys.executable, str(GATE_SCRIPT)],
        cwd=repo,
        env=env,
        input=json.dumps(event),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(completed.stdout) if completed.stdout.strip() else None


def test_round_four_follow_up_pr_flow_end_to_end(tmp_path: Path) -> None:
    repo, all_heads = _init_branch_repo(tmp_path)
    bin_folder = tmp_path / "bin"
    _install_gh_stub(bin_folder)
    env = {
        **os.environ,
        "CLAUDE_MERGE_REVIEW_RECEIPT_DIR": str(tmp_path / "receipts"),
        "PATH": f"{bin_folder}{os.pathsep}{os.environ.get('PATH', '')}",
    }
    for each_head in all_heads[:3]:
        assert _run_receipt(repo, env, "open", each_head, "1").returncode == 1
    rounds_csv = ",".join(all_heads[:3])
    deferred = _run_receipt(repo, env, "open", all_heads[3], "1", "--rounds", rounds_csv)
    assert deferred.returncode == 0
    assert deferred.stdout.startswith("DEFERRED ")
    denied = _run_merge_gate(repo, env, all_heads[3])
    assert denied is not None
    assert "Follow-up to #12" in str(denied["hookSpecificOutput"]["permissionDecisionReason"])
    rejected = _run_receipt(
        repo, env, "12", all_heads[3], "1", "--filed", ISSUE_URL, "--rounds", rounds_csv
    )
    assert rejected.returncode != 0
    assert "follow-up pull request" in rejected.stderr
    filed = _run_receipt(
        repo, env, "12", all_heads[3], "1", "--filed", FOLLOW_UP_URL, "--rounds", rounds_csv
    )
    assert filed.returncode == 0
    assert filed.stdout.startswith("FILED ")
    assert _run_merge_gate(repo, env, all_heads[3]) is None
