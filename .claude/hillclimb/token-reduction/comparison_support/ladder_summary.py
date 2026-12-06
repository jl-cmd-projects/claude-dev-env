"""Summarize every model-ladder comparison of ``comparisons.md``: each pair's verdict and each step's status.

The summary reads each section's model line and verdict line, so it always
matches the sections written beside it, shows the model each pair ran on, and
lists ladder pairs only::

    ## Ladder summary

    | harness | ladder step | model | reasoning effort | baseline | treatment | verdict | ladder failure |
    | --- | ---: | --- | --- | --- | --- | --- | --- |
    | claude-code | 1 | claude-sonnet-5-5 | medium | baseline-s1 | no-mcp-servers-s1 | inferior-success | yes |

    - claude-code step 1: failed

A step is ``failed`` when any of its pairs is a ladder failure
(``inferior-success`` or ``baseline-too-weak``), ``undecided`` when none
failed and any pair is ``insufficient-data``, and ``passed`` otherwise.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from comparison_support.config.constants import (
    ALL_LADDER_FAILURE_VERDICTS,
    ALL_LADDER_SUMMARY_COLUMN_TITLES,
    COMPARISONS_FILE_NAME,
    INSUFFICIENT_DATA_VERDICT,
    LADDER_SUMMARY_HEADING,
    LADDER_SUMMARY_NUMERIC_COLUMN_INDEX,
    NO_CELL,
    SETTINGS_LINE_PATTERN,
    STEP_FAILED_STATUS,
    STEP_PASSED_STATUS,
    STEP_UNDECIDED_STATUS,
    VERDICT_LINE_PATTERN,
    YES_CELL,
)
from comparison_support.sections import SectionKey, SectionRunFatal, section_heading
from token_table_support.config.constants import (
    CELL_SEPARATOR,
    LEFT_ALIGNMENT,
    LINE_TERMINATOR,
    RIGHT_ALIGNMENT,
)


def _table_line(all_cells: Sequence[str]) -> str:
    return f"| {CELL_SEPARATOR.join(all_cells)} |"


def _single_match(key: SectionKey, section_text: str, pattern: re.Pattern[str], line_name: str) -> re.Match[str]:
    all_matches = list(pattern.finditer(section_text))
    if len(all_matches) != 1:
        raise SectionRunFatal(
            f"{COMPARISONS_FILE_NAME}: section {section_heading(key)!r} must hold one {line_name} line,"
            f" holds {len(all_matches)}"
        )
    return all_matches[0]


def section_verdict(key: SectionKey, section_text: str) -> str:
    """Return the verdict a section's ``Verdict: **...**`` line names.

    Args:
        key: The section's key, named in a refusal.
        section_text: The section's text.

    Returns:
        The verdict.

    Raises:
        SectionRunFatal: The section holds no verdict line or more than one.
    """
    return _single_match(key, section_text, VERDICT_LINE_PATTERN, "verdict")["verdict"]


def section_settings(key: SectionKey, section_text: str) -> tuple[str, str]:
    """Return the model and reasoning effort a section's settings line names.

    Args:
        key: The section's key, named in a refusal.
        section_text: The section's text.

    Returns:
        The model and the reasoning effort cell, ``unset`` when the arms set none.

    Raises:
        SectionRunFatal: The section holds no settings line or more than one.
    """
    settings_match = _single_match(key, section_text, SETTINGS_LINE_PATTERN, "settings")
    return settings_match["model"], settings_match["reasoning_effort"]


def _step_status(all_verdicts: Sequence[str]) -> str:
    if any(each in ALL_LADDER_FAILURE_VERDICTS for each in all_verdicts):
        return STEP_FAILED_STATUS
    if INSUFFICIENT_DATA_VERDICT in all_verdicts:
        return STEP_UNDECIDED_STATUS
    return STEP_PASSED_STATUS


def render_ladder_summary(
    text_by_key: Mapping[SectionKey, str], step_by_key: Mapping[SectionKey, int | None]
) -> str:
    """Render the ladder summary for the sections of ladder pairs.

    Args:
        text_by_key: Each section's text.
        step_by_key: Each section's shared ladder step, None for a legacy pair.

    Returns:
        The summary text ending with one newline, or empty when no section is a ladder pair.

    Raises:
        SectionRunFatal: A ladder section holds no single verdict line or settings line.
    """
    ladder_step_by_key = {
        each_key: each_step
        for each_key in text_by_key
        if (each_step := step_by_key.get(each_key)) is not None
    }
    all_ladder_keys = sorted(
        ladder_step_by_key,
        key=lambda each: (each.harness, ladder_step_by_key[each], each.baseline, each.treatment),
    )
    if not all_ladder_keys:
        return ""
    alignment = [LEFT_ALIGNMENT] * len(ALL_LADDER_SUMMARY_COLUMN_TITLES)
    alignment[LADDER_SUMMARY_NUMERIC_COLUMN_INDEX] = RIGHT_ALIGNMENT
    all_table_lines = [
        _table_line(ALL_LADDER_SUMMARY_COLUMN_TITLES),
        _table_line(alignment),
    ]
    verdicts_by_step: dict[tuple[str, int], list[str]] = {}
    for each_key in all_ladder_keys:
        ladder_step = ladder_step_by_key[each_key]
        verdict = section_verdict(each_key, text_by_key[each_key])
        model, reasoning_effort = section_settings(each_key, text_by_key[each_key])
        verdicts_by_step.setdefault((each_key.harness, ladder_step), []).append(verdict)
        is_failure = verdict in ALL_LADDER_FAILURE_VERDICTS
        all_table_lines.append(
            _table_line(
                [
                    each_key.harness,
                    str(ladder_step),
                    model,
                    reasoning_effort,
                    each_key.baseline,
                    each_key.treatment,
                    verdict,
                    YES_CELL if is_failure else NO_CELL,
                ]
            )
        )
    all_status_lines = [
        f"- {each_harness} step {each_step}: {_step_status(all_verdicts)}"
        for (each_harness, each_step), all_verdicts in sorted(verdicts_by_step.items())
    ]
    all_lines = [LADDER_SUMMARY_HEADING, "", *all_table_lines, "", *all_status_lines]
    return LINE_TERMINATOR.join(all_lines) + LINE_TERMINATOR
