"""Behavior tests for the fenced line reader of a pull request body."""

import sys
from pathlib import Path

import pytest

HOOKS_DIRECTORY = Path(__file__).resolve().parent.parent
if str(HOOKS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(HOOKS_DIRECTORY))

from blocking.body_fences import fenced_line_flags


@pytest.mark.parametrize(
    ("all_lines", "expected_flags"),
    [
        (["a", "```", "# b", "```", "c"], [False, True, True, True, False]),
        (["a", "```", "# b"], [False, False, False]),
        (["```", "x", "```", "# h", "~~~", "y", "~~~"], [True, True, True, False, True, True, True]),
        (["````", "```", "# h", "```", "````", "# after"], [True, True, True, True, True, False]),
        (["```", "x", "```", "```", "dangling"], [False] * 5),
        (["> ```", "> # h", "> ```"], [True, True, True]),
        (["plain", "# heading"], [False, False]),
    ],
)
def should_flag_each_line_of_a_closed_fence_and_none_when_a_fence_stays_open(
    all_lines: list[str], expected_flags: list[bool]
) -> None:
    assert fenced_line_flags(all_lines) == expected_flags
