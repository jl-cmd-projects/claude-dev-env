"""Specifications that recorded data and vendored code are marked linguist-generated."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
GIT_EXECUTABLE = shutil.which("git") or "git"
GIT_TIMEOUT_SECONDS = 60


def _generated_value(relative_path: str) -> str:
    completed = subprocess.run(
        [GIT_EXECUTABLE, "check-attr", "linguist-generated", "--", relative_path],
        cwd=REPOSITORY_ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=GIT_TIMEOUT_SECONDS,
    )
    return completed.stdout.rsplit(": ", 1)[-1].strip()


@pytest.mark.parametrize(
    "relative_path",
    [
        "packages/claude-dev-env/hooks/_vendor/markdown_it/main.py",
        ".claude/hillclimb/token-reduction/fixture/logs/dispatch.log",
        ".claude/hillclimb/closing-reply-judge/v1/results.jsonl",
        "packages/claude-dev-env/scripts/test_files/review_closure/codex_comments.json",
    ],
)
def should_mark_recorded_data_and_vendored_code_generated(relative_path: str) -> None:
    assert _generated_value(relative_path) == "true"


@pytest.mark.parametrize(
    "relative_path",
    [
        ".claude/hillclimb/closing-reply-judge/cases.json",
        "packages/claude-dev-env/scripts/test_files/review_closure/closure_incidents.json",
        "packages/claude-dev-env/hooks/blocking/pr_lifecycle_skill_gate.py",
    ],
)
def should_leave_hand_written_files_in_the_review_diff(relative_path: str) -> None:
    assert _generated_value(relative_path) == "unspecified"
