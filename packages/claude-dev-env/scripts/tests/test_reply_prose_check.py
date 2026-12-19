"""Replay the observed reply failure and check its nearest passing cases."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from dev_env_scripts_constants.banned_prose_word_constants import ALL_BANNED_PROSE_WORDS
from reply_prose_check import find_reply_prose_findings

CHECKER = Path(__file__).resolve().parents[1] / "reply_prose_check.py"
EMPHASIS_WORD = ALL_BANNED_PROSE_WORDS[1]


@pytest.mark.parametrize(
    ("draft", "expected"),
    (
        pytest.param(
            "My earlier \u201cyes\u201d covered the three files I named, not every style rule.",
            "contrast-framing: trailing-comma-not",
            id="recorded-policy-clarification",
        ),
        pytest.param(
            f"The processor {EMPHASIS_WORD} was busy.",
            f"banned-word: {EMPHASIS_WORD}",
            id="banned-word",
        ),
        pytest.param(
            "Processor use ranged from 66% to 90%.\n"
            "Three busy Python processes ran the review gate and the type check.\n"
            "The counters leave 17 percentage points of processor use unattributed.",
            "",
            id="measured-range-and-plain-detail",
        ),
        pytest.param(
            f"The identifier is below.\n```text\n{EMPHASIS_WORD}\n```\n> A diff regression, not shared code.",
            "",
            id="code-and-attributed-quote",
        ),
        pytest.param(
            "PR 01a is open.", "short-form: PR", id="recorded-status-task-title"
        ),
    ),
)
def test_reply_preflight_replays_observed_output(draft: str, expected: str) -> None:
    checker_run = subprocess.run(
        [sys.executable, str(CHECKER)],
        input=draft.encode(),
        capture_output=True,
        timeout=5,
    )
    assert checker_run.returncode == int(bool(expected)), checker_run.stderr.decode()
    if expected:
        assert checker_run.stdout.decode().strip().split(": ", 1)[1] == expected
    else:
        assert checker_run.stdout == b""


def test_reply_preflight_rejects_missing_report_text() -> None:
    checker_run = subprocess.run(
        [sys.executable, str(CHECKER)], input=b"\n", capture_output=True, timeout=5
    )
    assert checker_run.returncode == 2
    assert b"expected nonempty prose" in checker_run.stderr


def test_findings_finder_matches_the_command_line_report() -> None:
    draft = f"The run took 943s.\nThe processor {EMPHASIS_WORD} was busy.\n"
    completed = subprocess.run(
        [sys.executable, str(CHECKER)], input=draft, capture_output=True, text=True, check=False
    )
    reported_lines = [
        f"{each_line}:{each_column}: {each_rule}"
        for each_line, each_column, each_rule in find_reply_prose_findings(draft)
    ]
    assert reported_lines
    assert completed.stdout.splitlines() == reported_lines


def test_findings_finder_passes_plain_prose() -> None:
    assert find_reply_prose_findings("The run took fifteen minutes.\n") == []
