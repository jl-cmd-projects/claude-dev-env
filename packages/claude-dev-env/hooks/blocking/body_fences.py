"""Find the fenced lines in a pull request body."""

from __future__ import annotations

from collections.abc import Iterator
from typing import NamedTuple

from hooks_constants.body_fences_constants import (
    BACKTICK_FENCE_CHARACTER,
    FENCE_MARKER_GROUP,
    FENCE_PREFIX_CHARACTERS,
    FENCE_OPEN_PATTERN,
    INFO_STRING_GROUP,
    INFO_TAIL_GROUP,
)


def _opening_fence(line: str) -> tuple[str, str] | None:
    fence_match = FENCE_OPEN_PATTERN.match(line)
    if fence_match is None:
        return None
    marker = fence_match.group(FENCE_MARKER_GROUP)
    info_text = fence_match.group(INFO_STRING_GROUP) + fence_match.group(INFO_TAIL_GROUP)
    if marker[0] == BACKTICK_FENCE_CHARACTER and BACKTICK_FENCE_CHARACTER in info_text:
        return None
    return marker, fence_match.group(INFO_STRING_GROUP)


def _closes_fence(line: str, open_fence: str) -> bool:
    stripped_line = line.lstrip(FENCE_PREFIX_CHARACTERS).rstrip()
    return len(stripped_line) >= len(open_fence) and set(stripped_line) == {open_fence[0]}


def _closing_index(all_lines: list[str], start_index: int, open_fence: str) -> int | None:
    return next(
        (each_index for each_index in range(start_index, len(all_lines)) if _closes_fence(all_lines[each_index], open_fence)),
        None,
    )


class FenceSpan(NamedTuple):
    open_index: int
    close_index: int | None
    info_string: str


def _fence_spans(all_lines: list[str]) -> Iterator[FenceSpan]:
    line_index = 0
    while line_index < len(all_lines):
        opening = _opening_fence(all_lines[line_index])
        if opening is None:
            line_index += 1
            continue
        marker, info_string = opening
        close_index = _closing_index(all_lines, line_index + 1, marker)
        yield FenceSpan(line_index, close_index, info_string)
        if close_index is None:
            return
        line_index = close_index + 1


def fenced_line_flags(all_lines: list[str]) -> list[bool]:
    """Return one flag per line: whether the line is a fence line or sits between two.

    ::

        ["a", "```", "# b", "```", "c"]   -> [False, True, True, True, False]
        ["a", "```", "# b"]               -> [False, False, False]

    A fence that never closes turns every flag to False, so one stray fence
    leaves the body readable as plain text. A closing fence is a run of the
    opening fence character at least as long as the opening run.

    Args:
        all_lines: The body split into lines.
    """
    all_flags = [False] * len(all_lines)
    for each_span in _fence_spans(all_lines):
        close_index = each_span.close_index
        if close_index is None:
            return [False] * len(all_lines)
        all_flags[each_span.open_index : close_index + 1] = [True] * (close_index - each_span.open_index + 1)
    return all_flags
