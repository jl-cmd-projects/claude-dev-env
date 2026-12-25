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

import json
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)

from hooks_constants.child_session_logs_prompt_constants import (
    ADDITIONAL_CONTEXT_KEY,
    ARCHIVE_SESSION_TOOL_SUFFIX,
    CHILD_SESSION_LOGS_NOTE,
    CONTENT_KEY,
    CREATE_SESSION_TOOL_SUFFIX,
    CREATED_SESSION_ID_PATTERN,
    ID_KEY,
    INPUT_KEY,
    IS_ERROR_KEY,
    MESSAGE_KEY,
    NAME_KEY,
    SESSION_ID_INPUT_KEY,
    SESSION_ID_SEPARATOR,
    TEXT_KEY,
    TOOL_RESULT_BLOCK_TYPE,
    TOOL_USE_BLOCK_TYPE,
    TOOL_USE_ID_KEY,
    TYPE_KEY,
    UNARCHIVE_SESSION_TOOL_SUFFIX,
)
from hooks_constants.hook_specific_output_keys import (
    HOOK_EVENT_NAME_KEY,
    HOOK_SPECIFIC_OUTPUT_KEY,
)
from hooks_constants.open_tasks_stop_gate_constants import (
    ALLOW_EXIT_CODE,
    PROMPT_KEY,
    PROMPT_SUBMIT_EVENT_NAME,
    TRANSCRIPT_PATH_KEY,
)
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from session_title_transcript import read_transcript_entries
from tracking_nudge import is_event_wake


def _content_blocks(all_entries: list[dict[str, object]]) -> Iterator[dict[str, object]]:
    for each_entry in all_entries:
        message = each_entry.get(MESSAGE_KEY)
        content = message.get(CONTENT_KEY) if isinstance(message, dict) else None
        if isinstance(content, list):
            yield from (each_block for each_block in content if isinstance(each_block, dict))


def _result_text(all_block_fields: Mapping[str, object]) -> str:
    content = all_block_fields.get(CONTENT_KEY)
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "".join(
        str(each_part.get(TEXT_KEY, "")) for each_part in content if isinstance(each_part, dict)
    )


def open_child_session_ids(all_entries: list[dict[str, object]]) -> list[str]:
    """Return the sessions this transcript created and has not archived, oldest first.

    Only a call whose result is no error counts, so a denied create adds no
    session and a failed archive drops none.

    Args:
        all_entries: The transcript entries, oldest first.

    Returns:
        The ``session_`` ids.
    """
    all_calls_by_id: dict[object, dict[str, object]] = {}
    all_open_ids: dict[str, None] = {}
    for each_block in _content_blocks(all_entries):
        if each_block.get(TYPE_KEY) == TOOL_USE_BLOCK_TYPE:
            all_calls_by_id[each_block.get(ID_KEY)] = each_block
            continue
        if each_block.get(TYPE_KEY) != TOOL_RESULT_BLOCK_TYPE or each_block.get(IS_ERROR_KEY):
            continue
        call = all_calls_by_id.get(each_block.get(TOOL_USE_ID_KEY))
        if call is None:
            continue
        tool_name = str(call.get(NAME_KEY))
        call_input = call.get(INPUT_KEY)
        target_id = call_input.get(SESSION_ID_INPUT_KEY) if isinstance(call_input, dict) else None
        if tool_name.endswith(CREATE_SESSION_TOOL_SUFFIX):
            created = CREATED_SESSION_ID_PATTERN.search(_result_text(each_block))
            if created:
                all_open_ids[created.group(1)] = None
        elif tool_name.endswith(UNARCHIVE_SESSION_TOOL_SUFFIX) and isinstance(target_id, str):
            all_open_ids[target_id] = None
        elif tool_name.endswith(ARCHIVE_SESSION_TOOL_SUFFIX) and isinstance(target_id, str):
            all_open_ids.pop(target_id, None)
    return list(all_open_ids)


def main() -> int:
    """Write the note for a typed prompt when a started session is still open."""
    hook_input = read_hook_input_dictionary_from_stdin()
    prompt_value = hook_input.get(PROMPT_KEY) if hook_input is not None else None
    if hook_input is None or not isinstance(prompt_value, str) or is_event_wake(prompt_value):
        return ALLOW_EXIT_CODE
    all_open_ids = open_child_session_ids(
        read_transcript_entries(hook_input.get(TRANSCRIPT_PATH_KEY))
    )
    if all_open_ids:
        note = CHILD_SESSION_LOGS_NOTE.format(session_ids=SESSION_ID_SEPARATOR.join(all_open_ids))
        hook_event_output = {
            HOOK_EVENT_NAME_KEY: PROMPT_SUBMIT_EVENT_NAME,
            ADDITIONAL_CONTEXT_KEY: note,
        }
        sys.stdout.write(json.dumps({HOOK_SPECIFIC_OUTPUT_KEY: hook_event_output}))
    return ALLOW_EXIT_CODE


if __name__ == "__main__":
    sys.exit(main())
