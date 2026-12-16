"""End-to-end test of the pull request judge through the Bash dispatcher, with a stub model."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from conftest import JudgeStub

DISPATCHER_PATH = Path(__file__).resolve().parent / "bash_pre_tool_use_dispatcher.py"
SYSTEM_PATH = os.environ["PATH"]
CREATE = "gh pr create --base main --title t --body-file ../body.md"
CAT_CREATE = 'gh pr create --title t --body "Closes #5. $(cat ../body.md)"'
HEREDOC_CREATE = "gh pr create -t t -b \"$(cat <<'E'\nOld output. New output.\nE\n)\""
FAULT = '{"ok": false, "reason": "It adds a filter and a download command."}'


def _git(checkout: Path, *all_words: str) -> None:
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.com")
    subprocess.run(["git", *identity, *all_words], cwd=checkout, check=True, capture_output=True)


@pytest.mark.parametrize(
    ("command", "body", "answer", "expected_text", "expected_calls"),
    [
        (CREATE, "Old output. New output.", FAULT, "adds a filter and a download", 1),
        (HEREDOC_CREATE, "", FAULT, "adds a filter and a download", 1),
        (CREATE, "Old output. New output.", '```json\n{"ok": true, "reason": ""}\n```', "", 1),
        (CREATE, "Old output. New output.", "I cannot tell.", "", 1),
        (CREATE, "Old output. New output.", '{"ok": false, "reason": null}', "", 1),
        (
            CREATE.replace("--title t", "--title 'Pull request points exception handling'"),
            "Old output. New output.",
            FAULT,
            "adds a filter and a download",
            1,
        ),
        ("echo 'pull request points exception: none'; " + CREATE, "Old output. New output.", FAULT, "adds a filter", 1),
        (CREATE, "Pull request points exception: `a.py` needs both.", FAULT, "", 0),
        (CAT_CREATE, "Old output. New output.", FAULT, "adds a filter and a download", 1),
        (CAT_CREATE, "Pull request points exception: `a.py` needs both.", FAULT, "", 0),
        ("git commit -m x && " + CREATE, "", FAULT, "in a call of its own", 0),
        ("git log -1", "", FAULT, "", 0),
    ],
)
def test_a_create_waits_for_the_judge(
    judge_stub: JudgeStub,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    command: str,
    body: str,
    answer: str,
    expected_text: str,
    expected_calls: int,
) -> None:
    monkeypatch.setenv("PATH", os.environ["PATH"] + os.pathsep + SYSTEM_PATH)
    monkeypatch.setenv("CLAUDE_MERGE_REVIEW_EXEMPT_REPOSITORIES", "o/r")
    judge_stub.answer(result=answer)
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (tmp_path / "body.md").write_text(body, encoding="utf-8")
    _git(checkout, "init", "-b", "main")
    _git(checkout, "remote", "add", "origin", "https://github.com/o/r.git")
    _git(checkout, "commit", "--allow-empty", "-m", "base")
    _git(checkout, "update-ref", "refs/remotes/origin/main", "HEAD")
    (checkout / "a.py").write_text("added = 1\n", encoding="utf-8")
    _git(checkout, "add", ".")
    _git(checkout, "commit", "-m", "change")
    payload = {"tool_name": "Bash", "cwd": str(checkout), "tool_input": {"command": command}}
    dispatcher = subprocess.run(
        [sys.executable, str(DISPATCHER_PATH)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
    )
    all_calls = judge_stub.calls()
    assert expected_text in dispatcher.stdout
    assert ('"deny"' in dispatcher.stdout) == bool(expected_text), dispatcher.stdout
    assert len(all_calls) == expected_calls
    assert all(
        "+added = 1" in each["stdin"] and "New output." in each["stdin"] for each in all_calls
    )
