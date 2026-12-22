"""End-to-end run of the pull request gate the way a session starts it: a hook process fed one tool call."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS_DIRECTORY = Path(__file__).resolve().parents[1]
GATE_NAME = "pr_lifecycle_skill_gate.py"
OVERSIZE_LINE_COUNT = 500


def _git(checkout: Path, *all_arguments: str) -> None:
    all_identity_options = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(
        ["git", "-C", str(checkout), *all_identity_options, *all_arguments],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def oversize_checkout(tmp_path: Path) -> Path:
    checkout = tmp_path / "checkout"
    subprocess.run(["git", "init", "-q", "-b", "main", str(checkout)], check=True)
    (checkout / "tool.py").write_text("x = 1\n", encoding="utf-8")
    _git(checkout, "add", ".")
    _git(checkout, "commit", "-qm", "base")
    _git(checkout, "remote", "add", "origin", "https://github.com/o/r.git")
    _git(checkout, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(checkout, "switch", "-qc", "big")
    (checkout / "big.py").write_text("y = 2\n" * OVERSIZE_LINE_COUNT, encoding="utf-8")
    _git(checkout, "add", ".")
    _git(checkout, "commit", "-qm", "big")
    return checkout


def _registered_gate() -> Path:
    registration = json.loads((HOOKS_DIRECTORY / "hooks.json").read_text(encoding="utf-8-sig"))
    all_commands = [
        each_hook.get("command", "")
        for each_group in registration["hooks"]["PreToolUse"]
        for each_hook in each_group["hooks"]
    ]
    command = next(each for each in all_commands if each.endswith(GATE_NAME))
    return HOOKS_DIRECTORY / command.split("/hooks/", 1)[1]


def _hook_answer(checkout: Path, command: str) -> str:
    transcript = checkout.parent / "session.jsonl"
    transcript.write_text(
        json.dumps({"type": "user", "message": {"content": "Start."}}) + "\n", encoding="utf-8"
    )
    payload = {
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "transcript_path": str(transcript),
        "cwd": str(checkout),
    }
    finished = subprocess.run(
        [sys.executable, str(_registered_gate())],
        input=json.dumps(payload),
        cwd=checkout,
        capture_output=True,
        text=True,
        check=True,
    )
    return finished.stdout


@pytest.mark.parametrize(
    "command", ["git commit -m x", "git push origin HEAD", "gh pr merge 7 --squash --repo o/r", "gh pr edit 7 --body-file body.md"]
)
def test_call_that_opens_no_pull_request_should_get_no_answer(
    oversize_checkout: Path, command: str
) -> None:
    assert _hook_answer(oversize_checkout, command) == ""


def test_session_that_opens_an_oversize_pull_request_should_be_told_its_size(
    oversize_checkout: Path,
) -> None:
    answer = _hook_answer(
        oversize_checkout,
        "gh pr create --repo o/r --head big --base main --title 'fix: a' --body 'Adds b.'",
    )
    decision = json.loads(answer)["hookSpecificOutput"]
    assert decision["permissionDecision"] == "deny"
    assert f"changes {OVERSIZE_LINE_COUNT} lines" in decision["permissionDecisionReason"]
