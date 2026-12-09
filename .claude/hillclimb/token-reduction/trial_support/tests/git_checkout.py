"""Turn a test eval root into a git checkout with one commit, so the runner's checkout guard can read it."""

from __future__ import annotations

import subprocess
from pathlib import Path

ALL_TEST_IDENTITY_SETTINGS = (
    "-c",
    "user.name=runner-test",
    "-c",
    "user.email=runner-test@example.invalid",
    "-c",
    "commit.gpgsign=false",
    "-c",
    "core.autocrlf=false",
)


def git(root: Path, *all_arguments: str) -> str:
    """Run git in ``root`` with a fixed test identity and return its standard output."""
    completed = subprocess.run(
        ["git", "-C", str(root), *ALL_TEST_IDENTITY_SETTINGS, *all_arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return completed.stdout


def commit_all(root: Path) -> str:
    """Initialize ``root`` as a repository when it is not one, commit every file, and return the commit."""
    if not (root / ".git").exists():
        git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", "test checkout")
    return git(root, "rev-parse", "HEAD").strip()
