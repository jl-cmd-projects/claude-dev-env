#!/usr/bin/env python3
"""UserPromptSubmit hook that names the started sessions to read before the agent answers.

A session this one started may have no way to message it, so a report or a
question can sit unread in that session's log while this session tells the user
its status. On each prompt the user types, the hook reads the transcript and
adds one ``additionalContext`` note that names every session this one created
and has not archived::

    create_session returned session_A            -> note naming session_A
    ... then archive_session(session_A)          -> nothing
    create_session failed                        -> nothing
    "<task-notification>...</task-notification>" -> nothing

A read on an earlier turn does not drop a session from the note, because the
log may have grown since.

A Stop hook cannot hold this, because the reply is already on screen when Stop
runs.
"""

from __future__ import annotations

import itertools
import json
import sys
from collections.abc import Iterator
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)

from hooks_constants.child_session_logs_prompt_constants import (
    ADDITIONAL_CONTEXT_KEY,
    ALL_SESSION_TOOL_SUFFIXES,
    CHILD_SESSION_LOGS_NOTE,
    CREATE_SESSION_TOOL_SUFFIX,
    CREATED_SESSION_ID_PATTERN,
    SESSION_ID_INPUT_KEY,
    SESSION_ID_SEPARATOR,
    SESSION_TOOL_MARKER,
    UNARCHIVE_SESSION_TOOL_SUFFIX,
)
from hooks_constants.hook_specific_output_keys import (
    HOOK_EVENT_NAME_KEY,
    HOOK_SPECIFIC_OUTPUT_KEY,
)
from hooks_constants.open_tasks_stop_gate_constants import (
    ALLOW_EXIT_CODE,
    CONTENT_KEY,
    MESSAGE_KEY,
    PROMPT_KEY,
    PROMPT_SUBMIT_EVENT_NAME,
    RECORD_TYPE_KEY,
    TASK_ID_KEY,
    TEXT_KEY,
    TOOL_INPUT_KEY,
    TOOL_NAME_KEY,
    TOOL_RESULT_BLOCK_TYPE,
    TOOL_RESULT_IS_ERROR_KEY,
    TOOL_USE_BLOCK_TYPE,
    TOOL_USE_ID_KEY,
    TRANSCRIPT_PATH_KEY,
    UTF8_ENCODING,
)
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.setup_project_paths_constants import DECODE_ERRORS_POLICY
from tracking_nudge import is_event_wake


def _blocks_of_line(line: str) -> list[dict]:
    try:
        content = json.loads(line)[MESSAGE_KEY][CONTENT_KEY]
    except (ValueError, KeyError, TypeError, RecursionError):
        return []
    if not isinstance(content, list):
        return []
    return [each_block for each_block in content if isinstance(each_block, dict)]


def _session_blocks(all_lines: Iterator[str]) -> Iterator[tuple[dict, dict]]:
    """Yield each successful session tool call as its call block and result block."""
    all_pending_calls: dict[str, dict] = {}
    all_relevant_lines = (
        each_line
        for each_line in all_lines
        if SESSION_TOOL_MARKER in each_line
        or any(each_id in each_line for each_id in all_pending_calls)
    )
    for each_block in itertools.chain.from_iterable(map(_blocks_of_line, all_relevant_lines)):
        block_type = each_block.get(RECORD_TYPE_KEY)
        tool_name = str(each_block.get(TOOL_NAME_KEY))
        if block_type == TOOL_USE_BLOCK_TYPE and tool_name.endswith(ALL_SESSION_TOOL_SUFFIXES):
            all_pending_calls[str(each_block.get(TASK_ID_KEY))] = each_block
        if block_type != TOOL_RESULT_BLOCK_TYPE:
            continue
        call = all_pending_calls.pop(str(each_block.get(TOOL_USE_ID_KEY)), None)
        if call is not None and not each_block.get(TOOL_RESULT_IS_ERROR_KEY):
            yield call, each_block


def _result_text(result_block: dict) -> str:
    content = result_block.get(CONTENT_KEY)
    if not isinstance(content, list):
        return str(content)
    return "".join(str(each.get(TEXT_KEY, "")) for each in content if isinstance(each, dict))


def _created_ids(result_block: dict) -> dict[str, bool]:
    created = CREATED_SESSION_ID_PATTERN.search(_result_text(result_block))
    return {created.group(1): True} if created else {}


def open_child_session_ids(all_lines: Iterator[str]) -> list[str]:
    """Return the sessions a transcript created and has not archived, oldest first.

    Only a call whose result is no error counts, so a denied create adds no
    session and a failed archive drops none. A line is parsed only when it
    names a session tool or answers a pending call.

    Args:
        all_lines: The transcript lines, oldest first.

    Returns:
        The ``session_`` ids.
    """
    all_started_ids: dict[str, bool] = {}
    for each_call, each_result in _session_blocks(all_lines):
        tool_name = str(each_call.get(TOOL_NAME_KEY))
        if tool_name.endswith(CREATE_SESSION_TOOL_SUFFIX):
            all_started_ids.update(_created_ids(each_result))
            continue
        call_input = each_call.get(TOOL_INPUT_KEY)
        target_id = str((call_input or {}).get(SESSION_ID_INPUT_KEY))
        if target_id in all_started_ids:
            all_started_ids[target_id] = tool_name.endswith(UNARCHIVE_SESSION_TOOL_SUFFIX)
    return [each_id for each_id, is_open in all_started_ids.items() if is_open]


def main() -> int:
    """Write the note for a typed prompt when a started session is still open."""
    hook_input = read_hook_input_dictionary_from_stdin() or {}
    prompt_value = hook_input.get(PROMPT_KEY)
    if not isinstance(prompt_value, str) or is_event_wake(prompt_value):
        return ALLOW_EXIT_CODE
    try:
        transcript_path = Path(str(hook_input.get(TRANSCRIPT_PATH_KEY)))
        with transcript_path.open(
            encoding=UTF8_ENCODING, errors=DECODE_ERRORS_POLICY
        ) as transcript:
            all_open_ids = open_child_session_ids(transcript)
    except OSError:
        return ALLOW_EXIT_CODE
    if not all_open_ids:
        return ALLOW_EXIT_CODE
    from background_silence_prompt import is_background_event

    if not is_background_event(prompt_value):
        note = CHILD_SESSION_LOGS_NOTE.format(session_ids=SESSION_ID_SEPARATOR.join(all_open_ids))
        hook_event_output = {
            HOOK_EVENT_NAME_KEY: PROMPT_SUBMIT_EVENT_NAME,
            ADDITIONAL_CONTEXT_KEY: note,
        }
        sys.stdout.write(json.dumps({HOOK_SPECIFIC_OUTPUT_KEY: hook_event_output}))
    return ALLOW_EXIT_CODE


if __name__ == "__main__":
    sys.exit(main())
