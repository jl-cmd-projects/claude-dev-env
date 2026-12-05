"""Check that the fixture log stays tracked and the README documents the runner's records and flags."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

EVAL_ROOT = Path(__file__).resolve().parent
REPOSITORY_ROOT = EVAL_ROOT.parents[2]
README_TEXT = (EVAL_ROOT / "README.md").read_text(encoding="utf-8")


def test_fixture_log_files_are_not_ignored() -> None:
    completed = subprocess.run(
        ["git", "check-ignore", "--no-index", "-q", ".claude/hillclimb/token-reduction/fixture/logs/dispatch.log"],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 1, completed.stderr


@pytest.mark.parametrize(
    "expected_text",
    ["modelusage.<model>", "--seed", "trial-major", "60 turns", "Exit 2", "production_paths", "holds the arm's lock"],
)
def test_readme_documents_aggregate_records_and_runner_flags(expected_text: str) -> None:
    assert expected_text in README_TEXT
    assert "one record per API request" not in README_TEXT


@pytest.mark.parametrize(
    "expected_text",
    [
        "`Records digest` line just above its verdict line",
        "--recollect <task_id>:<trial_id>",
        "Exit 3 means a filesystem error",
        "unittest_harness.py",
        "share one recorded `account_digest`",
    ],
)
def test_readme_documents_the_digest_line_recollect_exit_three_and_the_harness(expected_text: str) -> None:
    assert expected_text in " ".join(README_TEXT.split())
    assert "Each section ends with a sample checksum" not in README_TEXT
