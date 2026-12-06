"""Split ``comparisons.md`` into sections keyed by ``(harness, baseline, treatment)`` and join them back.

The file is the title line, a blank line, then each section sorted by key and
separated by one blank line::

    # Arm comparisons

    ## claude-code: baseline versus lean-prefix
    ...
    Verdict: **no-effect**

Every line starting with ``## `` opens a section and must match the heading
grammar, except ``## Ladder summary``, which opens the ladder summary that
follows every keyed section. A section runs to the next heading or the end of
the file. The summary is derived from the sections, so ``parse_sections``
drops it and ``compose_sections`` appends the regenerated one.
"""

from __future__ import annotations

import difflib
from collections.abc import Mapping
from typing import NamedTuple

from comparison_support.config.constants import (
    COMPARISONS_FILE_NAME,
    COMPARISONS_TITLE_LINE,
    DIFF_FROM_LABEL,
    DIFF_TO_LABEL,
    LADDER_SUMMARY_HEADING,
    SECTION_HEADING_PATTERN,
    SECTION_HEADING_PREFIX,
    SECTION_HEADING_TEMPLATE,
)
from token_table_support.config.constants import LINE_TERMINATOR
from token_table_support.records import TableBuildRunFatal


class SectionKey(NamedTuple):
    harness: str
    baseline: str
    treatment: str


class SectionRunFatal(TableBuildRunFatal):
    """Refuse a ``comparisons.md`` whose headings cannot be keyed."""


def section_heading(key: SectionKey) -> str:
    """Return the heading line, without its newline, that opens the key's section."""
    return SECTION_HEADING_TEMPLATE.format(harness=key.harness, baseline=key.baseline, treatment=key.treatment)


def _section_text(all_lines: list[str]) -> str:
    while all_lines and not all_lines[-1]:
        all_lines.pop()
    return LINE_TERMINATOR.join(all_lines) + LINE_TERMINATOR


def _heading_key(heading_line: str, line_number: int) -> SectionKey:
    heading_match = SECTION_HEADING_PATTERN.fullmatch(heading_line)
    if heading_match is None:
        raise SectionRunFatal(
            f"{COMPARISONS_FILE_NAME}:{line_number}: heading {heading_line!r} does not match"
            f" {SECTION_HEADING_TEMPLATE!r}"
        )
    return SectionKey(*heading_match.groups())


def parse_sections(file_text: str) -> dict[SectionKey, str]:
    """Read every keyed section of ``comparisons.md``.

    Args:
        file_text: The file's text.

    Returns:
        Each section's text, heading line first, trailing blank lines dropped,
        ending with one newline; the ladder summary is left out.

    Raises:
        SectionRunFatal: A heading does not match the grammar or repeats a key.
    """
    all_lines = file_text.split(LINE_TERMINATOR)
    all_starts = [
        (each_index, None if each_line == LADDER_SUMMARY_HEADING else _heading_key(each_line, each_index + 1))
        for each_index, each_line in enumerate(all_lines)
        if each_line.startswith(SECTION_HEADING_PREFIX)
    ]
    all_ends = [each_start for each_start, _ in all_starts[1:]] + [len(all_lines)]
    text_by_key: dict[SectionKey, str] = {}
    for (each_start, each_key), each_end in zip(all_starts, all_ends):
        if each_key is None:
            continue
        if each_key in text_by_key:
            raise SectionRunFatal(
                f"{COMPARISONS_FILE_NAME}:{each_start + 1}: repeats heading {all_lines[each_start]!r}"
            )
        text_by_key[each_key] = _section_text(all_lines[each_start:each_end])
    return text_by_key


def compose_sections(text_by_key: Mapping[SectionKey, str], ladder_summary_text: str = "") -> str:
    """Join sections under the title, sorted by key, then the ladder summary when there is one.

    Args:
        text_by_key: Each section's text ending with one newline.
        ladder_summary_text: The summary ending with one newline, or empty for none.

    Returns:
        The full ``comparisons.md`` text.
    """
    all_parts = [COMPARISONS_TITLE_LINE + LINE_TERMINATOR]
    all_parts.extend(text_by_key[each_key] for each_key in sorted(text_by_key))
    if ladder_summary_text:
        all_parts.append(ladder_summary_text)
    return LINE_TERMINATOR.join(all_parts)


def _lines_keeping_terminator(text: str) -> list[str]:
    all_pieces = text.split(LINE_TERMINATOR)
    all_lines = [each_piece + LINE_TERMINATOR for each_piece in all_pieces[:-1]]
    if all_pieces[-1]:
        all_lines.append(all_pieces[-1])
    return all_lines


def drift_diff(committed_text: str, regenerated_text: str) -> str:
    """Return a unified diff from the committed file to the regenerated one.

    Args:
        committed_text: Contents of ``comparisons.md``.
        regenerated_text: The file as every section regenerates it.

    Returns:
        The diff text, split into lines on ``"\\n"`` only.
    """
    return "".join(
        difflib.unified_diff(
            _lines_keeping_terminator(committed_text),
            _lines_keeping_terminator(regenerated_text),
            fromfile=DIFF_FROM_LABEL,
            tofile=DIFF_TO_LABEL,
        )
    )
