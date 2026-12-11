"""Replay the observed reply failure and check its nearest passing cases."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

CHECKER = Path(__file__).resolve().parents[1] / "reply_prose_check.py"


@pytest.mark.parametrize(
    ("draft", "expected"),
    (
        pytest.param(
            "My earlier \u201cyes\u201d covered the three files I named, not every style rule.",
            "contrast-framing: trailing-comma-not",
            id="recorded-policy-clarification",
        ),
        pytest.param(
            "The CPU really was busy.", "banned-word: really", id="banned-word"
        ),
        pytest.param(
            "CPU use ranged from 66% to 90%.\n"
            "Three busy Python processes ran `pre_review_gate.py` and `mypy_changed.py`.\n"
            "The counters leave 17 percentage points of CPU use unattributed.",
            "",
            id="measured-range-and-diagnostic-detail",
        ),
        pytest.param(
            "The identifier is `really`.\n> A diff regression, not shared code.",
            "",
            id="code-and-attributed-quote",
        ),
    ),
)
def test_reply_preflight_replays_observed_output(draft: str, expected: str) -> None:
    result = subprocess.run(
        [sys.executable, str(CHECKER)], input=draft.encode(), capture_output=True, timeout=5
    )
    assert result.returncode == int(bool(expected)), result.stderr.decode()
    if expected:
        assert result.stdout.decode().strip().split(": ", 1)[1] == expected
    else:
        assert result.stdout == b""


def test_reply_preflight_rejects_missing_report_text() -> None:
    result = subprocess.run(
        [sys.executable, str(CHECKER)], input=b"\n", capture_output=True, timeout=5
    )
    assert result.returncode == 2
    assert b"expected nonempty prose" in result.stderr
