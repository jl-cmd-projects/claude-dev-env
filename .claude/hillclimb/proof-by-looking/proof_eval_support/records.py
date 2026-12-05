"""Turn a session's tool calls into stored records and back, for a regrade at no cost."""

import json

from proof_eval_support.config.constants import (
    HOME_PATH_PATTERN,
    HOME_PLACEHOLDER,
    STEP_ERROR_FIELD,
    STEP_INPUT_FIELD,
    STEP_NAME_FIELD,
    STEP_TEXT_LIMIT,
    TRACE_CONTENT_FIELD,
    TRACE_ROLE_FIELD,
    TRACE_TOOL_CALL_ROLE,
)
from proof_eval_support.grading import ToolStep


def _cleaned(value: object) -> object:
    if isinstance(value, str):
        return HOME_PATH_PATTERN.sub(HOME_PLACEHOLDER, value)[:STEP_TEXT_LIMIT]
    if isinstance(value, dict):
        return {each_key: _cleaned(each_member) for each_key, each_member in value.items()}
    if isinstance(value, list):
        return [_cleaned(each_member) for each_member in value]
    return value


def without_home_path(row_by_field: dict[str, object]) -> dict[str, object]:
    """Return a row with the home folder name removed from every text.

    Args:
        row_by_field: A stored row.

    Returns:
        The row with each home path cut to the home placeholder.
    """
    return dict(_cleaned(row_by_field))


def step_records(all_steps: list[ToolStep]) -> list[dict[str, object]]:
    """Return the tool calls as JSON-ready records a later regrade can read.

    A path under the home folder keeps its tail and loses the home folder name.

    Args:
        all_steps: The session's tool calls from tool_steps.

    Returns:
        One record per call. Each text is cut to STEP_TEXT_LIMIT characters and
        loses the home folder name, and the reply text stays out.
    """
    return [
        {
            STEP_NAME_FIELD: each_step.name,
            STEP_INPUT_FIELD: _cleaned(dict(each_step.tool_input)),
            STEP_ERROR_FIELD: each_step.is_error,
        }
        for each_step in all_steps
    ]


def steps_from_records(all_records: list[dict[str, object]]) -> list[ToolStep]:
    """Return the tool calls a row's step records describe.

    Args:
        all_records: The ``steps`` field of a stored row.

    Returns:
        One ToolStep per record, with empty reply text.
    """
    return [
        ToolStep(
            str(each_record[STEP_NAME_FIELD]),
            dict(each_record[STEP_INPUT_FIELD]),
            bool(each_record[STEP_ERROR_FIELD]),
            "",
        )
        for each_record in all_records
    ]


def steps_from_trace(all_turns: list[dict[str, str]]) -> list[ToolStep]:
    """Return the tool calls of a stored trace file.

    A trace keeps each call's name and full input and no call id or error
    flag, so it cannot say which calls failed. Every step reads as not
    failed. Only rows stored before the runner wrote a ``steps`` field take
    this path; ``run.py`` writes ``steps``, with each call's error flag, on
    every row.

    Args:
        all_turns: The trace file's turns.

    Returns:
        One ToolStep per tool_call turn.
    """
    return [
        ToolStep(
            each_turn[STEP_NAME_FIELD],
            json.loads(each_turn[TRACE_CONTENT_FIELD]),
            False,
            "",
        )
        for each_turn in all_turns
        if each_turn[TRACE_ROLE_FIELD] == TRACE_TOOL_CALL_ROLE
    ]
