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
(``inferior-success`` or ``baseline-too-weak``). Otherwise it is
``undecided`` when any pair is ``insufficient-data``, a treatment arm
planned for the step has no section yet, or the step has no section at all,
and ``passed`` only when at least one pair was compared, every planned
treatment arm has a section, and none of them failed. The planned arms
of a step are its arms with trials and every ``arms.json`` arm of that step,
by ``ladder_step`` key or by name, counted once the step holds a trial, so a step whose baseline or treatment
has not run reads::

    - claude-code step 1: undecided (not compared yet: tidy-s1)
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


def _step_status(all_verdicts: Sequence[str], all_uncompared: Sequence[str]) -> str:
    if any(each in ALL_LADDER_FAILURE_VERDICTS for each in all_verdicts):
        return STEP_FAILED_STATUS
    if all_uncompared:
        return f"{STEP_UNDECIDED_STATUS} (not compared yet: {', '.join(all_uncompared)})"
    if not all_verdicts:
        return f"{STEP_UNDECIDED_STATUS} (no treatment arm compared yet)"
    if INSUFFICIENT_DATA_VERDICT in all_verdicts:
        return STEP_UNDECIDED_STATUS
    return STEP_PASSED_STATUS


def render_ladder_summary(
    text_by_key: Mapping[SectionKey, str],
    step_by_key: Mapping[SectionKey, int | None],
    planned_arms_by_step: Mapping[tuple[str, int], frozenset[str]] | None = None,
) -> str:
    """Render the ladder summary for the sections of ladder pairs and the steps that hold trials.

    Args:
        text_by_key: Each section's text.
        step_by_key: Each section's shared ladder step, None for a legacy pair.
        planned_arms_by_step: ``(harness, step)`` to the treatment arms planned
            for that step; an arm with no section keeps its step undecided.

    Returns:
        The summary text ending with one newline, or empty when no section is a
        ladder pair and ``planned_arms_by_step`` names no step.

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
    all_planned = planned_arms_by_step or {}
    if not all_ladder_keys and not all_planned:
        return ""
    alignment = [LEFT_ALIGNMENT] * len(ALL_LADDER_SUMMARY_COLUMN_TITLES)
    alignment[LADDER_SUMMARY_NUMERIC_COLUMN_INDEX] = RIGHT_ALIGNMENT
    all_table_lines = [
        _table_line(ALL_LADDER_SUMMARY_COLUMN_TITLES),
        _table_line(alignment),
    ]
    verdicts_by_step: dict[tuple[str, int], list[str]] = {each_step: [] for each_step in all_planned}
    compared_by_step: dict[tuple[str, int], set[str]] = {}
    for each_key in all_ladder_keys:
        step_key = (each_key.harness, ladder_step_by_key[each_key])
        verdict = section_verdict(each_key, text_by_key[each_key])
        model, reasoning_effort = section_settings(each_key, text_by_key[each_key])
        verdicts_by_step.setdefault(step_key, []).append(verdict)
        compared_by_step.setdefault(step_key, set()).add(each_key.treatment)
        is_failure = verdict in ALL_LADDER_FAILURE_VERDICTS
        all_table_lines.append(
            _table_line(
                [
                    each_key.harness,
                    str(step_key[1]),
                    model,
                    reasoning_effort,
                    each_key.baseline,
                    each_key.treatment,
                    verdict,
                    YES_CELL if is_failure else NO_CELL,
                ]
            )
        )
    all_status_lines = []
    for each_step_key, all_verdicts in sorted(verdicts_by_step.items()):
        all_uncompared = sorted(all_planned.get(each_step_key, frozenset()) - compared_by_step.get(each_step_key, set()))
        all_status_lines.append(
            f"- {each_step_key[0]} step {each_step_key[1]}: {_step_status(all_verdicts, all_uncompared)}"
        )
    all_lines = [LADDER_SUMMARY_HEADING, "", *all_table_lines, "", *all_status_lines]
    return LINE_TERMINATOR.join(all_lines) + LINE_TERMINATOR
