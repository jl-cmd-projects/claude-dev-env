#!/usr/bin/env python3
"""PreToolUse hook: refuse a task list item that is too long, or that makes the open list too long.

The user reads the task list to see where things stand and what is left. A
subject that carries status detail, or a list with one item per worker or pull
request, turns that list into a wall of words, so the gate refuses it and says
how to shorten it::

    TaskCreate subject of 220 characters          -> refused, names the length
    TaskCreate "Me: open the pull request"        -> allowed
    TaskUpdate with only taskId and status        -> allowed
    TodoWrite with one item over 80 characters    -> refused, names that item
    TaskCreate that takes the open subjects past 400 characters in all
                                                  -> refused, says to merge by outcome
    TodoWrite whose open items pass 400 characters in all
                                                  -> refused, says to merge by outcome

The open list for a TaskCreate is the list the user sees, read from the task
store or the transcript. A list that ``CLAUDE_CODE_TASK_LIST_ID`` shares with
other sessions is not measured, because its items belong to those sessions too.
A TodoWrite with ``merge`` set is not measured, because its items change an
earlier list in place.

Another tool, unreadable stdin, a tool_input that is not an object, and a
subject or item that is not a string all pass, so the hook never fails closed.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)

from hooks_constants.once_per_session_constants import SESSION_ID_KEY
from hooks_constants.open_tasks_stop_gate_constants import (
    INCOMPLETE_STATUSES,
    TASK_CREATE_TOOL_NAME,
    TASK_LIST_ID_ENVIRONMENT_VARIABLE,
    TASK_STATUS_KEY,
    TODO_MERGE_KEY,
    TRANSCRIPT_PATH_KEY,
)
from hooks_constants.hook_specific_output_keys import (
    HOOK_EVENT_NAME_KEY,
    HOOK_SPECIFIC_OUTPUT_KEY,
    PERMISSION_DECISION_KEY,
    PERMISSION_DECISION_REASON_KEY,
)
from hooks_constants.pre_tool_use_stdin import print_decision_from_stdin
from hooks_constants.task_subject_length_gate_constants import (
    ALL_SUBJECT_TOOL_NAMES,
    DENY_DECISION,
    LONG_OPEN_LIST_REASON_TEMPLATE,
    LONG_SUBJECT_REASON_TEMPLATE,
    LONG_TODO_ITEM_REASON_TEMPLATE,
    MAXIMUM_OPEN_LIST_CHARACTERS,
    MAXIMUM_SUBJECT_CHARACTERS,
    PRE_TOOL_USE_EVENT_NAME,
    SUBJECT_INPUT_KEY,
    TODO_CONTENT_KEY,
    TODO_WRITE_TOOL_NAME,
    TODOS_INPUT_KEY,
    TOOL_INPUT_KEY,
    TOOL_NAME_KEY,
)
from open_tasks_stop_gate import shown_task_items
from open_tasks_transcript import replayed_transcript


def _long_subject_reason(all_tool_input: dict[object, object]) -> str | None:
    subject = all_tool_input.get(SUBJECT_INPUT_KEY)
    if not isinstance(subject, str) or len(subject) <= MAXIMUM_SUBJECT_CHARACTERS:
        return None
    return LONG_SUBJECT_REASON_TEMPLATE.format(
        length=len(subject), maximum=MAXIMUM_SUBJECT_CHARACTERS
    )


def _long_todo_item_reason(all_tool_input: dict[object, object]) -> str | None:
    all_todos = all_tool_input.get(TODOS_INPUT_KEY)
    if not isinstance(all_todos, list):
        return None
    for each_position, each_todo in enumerate(all_todos, start=1):
        content = each_todo.get(TODO_CONTENT_KEY) if isinstance(each_todo, dict) else None
        if isinstance(content, str) and len(content) > MAXIMUM_SUBJECT_CHARACTERS:
            return LONG_TODO_ITEM_REASON_TEMPLATE.format(
                position=each_position,
                content=content,
                length=len(content),
                maximum=MAXIMUM_SUBJECT_CHARACTERS,
            )
    return None


def _long_open_list_reason(all_open_subjects: list[str]) -> str | None:
    total_length = sum(len(each_subject) for each_subject in all_open_subjects)
    if total_length <= MAXIMUM_OPEN_LIST_CHARACTERS:
        return None
    return LONG_OPEN_LIST_REASON_TEMPLATE.format(
        count=len(all_open_subjects), length=total_length, maximum=MAXIMUM_OPEN_LIST_CHARACTERS
    )


def _created_open_list_reason(
    all_hook_payload: dict[str, object], all_tool_input: dict[object, object]
) -> str | None:
    subject = all_tool_input.get(SUBJECT_INPUT_KEY)
    if not isinstance(subject, str) or os.environ.get(TASK_LIST_ID_ENVIRONMENT_VARIABLE):
        return None
    replay = replayed_transcript(all_hook_payload.get(TRANSCRIPT_PATH_KEY))
    all_shown_items = shown_task_items(all_hook_payload.get(SESSION_ID_KEY), replay)
    all_open_subjects = [
        each_item.subject for each_item in all_shown_items if each_item.status in INCOMPLETE_STATUSES
    ]
    return _long_open_list_reason([*all_open_subjects, subject])


def _written_open_list_reason(all_tool_input: dict[object, object]) -> str | None:
    all_todos = all_tool_input.get(TODOS_INPUT_KEY)
    if not isinstance(all_todos, list) or all_tool_input.get(TODO_MERGE_KEY):
        return None
    all_open_subjects = [
        each_todo[TODO_CONTENT_KEY]
        for each_todo in all_todos
        if isinstance(each_todo, dict)
        and isinstance(each_todo.get(TODO_CONTENT_KEY), str)
        and each_todo.get(TASK_STATUS_KEY) in INCOMPLETE_STATUSES
    ]
    return _long_open_list_reason(all_open_subjects)


def long_subject_decision(all_hook_payload: dict[str, object]) -> dict[str, object] | None:
    """Return the deny decision for a task list item or open list over its limit, else None.

    Args:
        all_hook_payload: The PreToolUse payload the hook read from stdin.
    """
    tool_name = all_hook_payload.get(TOOL_NAME_KEY)
    all_tool_input = all_hook_payload.get(TOOL_INPUT_KEY)
    if not isinstance(all_tool_input, dict):
        return None
    if tool_name in ALL_SUBJECT_TOOL_NAMES:
        refusal_reason = _long_subject_reason(all_tool_input)
        if refusal_reason is None and tool_name == TASK_CREATE_TOOL_NAME:
            refusal_reason = _created_open_list_reason(all_hook_payload, all_tool_input)
    elif tool_name == TODO_WRITE_TOOL_NAME:
        refusal_reason = _long_todo_item_reason(all_tool_input) or _written_open_list_reason(
            all_tool_input
        )
    else:
        return None
    if refusal_reason is None:
        return None
    return {
        HOOK_SPECIFIC_OUTPUT_KEY: {
            HOOK_EVENT_NAME_KEY: PRE_TOOL_USE_EVENT_NAME,
            PERMISSION_DECISION_KEY: DENY_DECISION,
            PERMISSION_DECISION_REASON_KEY: refusal_reason,
        }
    }


def main() -> int:
    """Deny a task list item over the limit, or stay quiet.

    Returns:
        0 in every case; the decision travels in the JSON output.
    """
    return print_decision_from_stdin(long_subject_decision)


if __name__ == "__main__":
    sys.exit(main())
