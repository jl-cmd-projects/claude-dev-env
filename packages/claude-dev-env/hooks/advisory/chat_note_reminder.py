#!/usr/bin/env python3
"""PostToolUse context reminder: a working note written before a tool call.

This hook never blocks. It finds the assistant message that made the call, by
the call's ``tool_use_id``, and reads the chat text that message wrote before
its first tool call::

    "Red as expected. Now the fix:"   + Edit            -> reminder
    "Milestone: the clone is ready."  + Bash            -> passes
    "Blocked: the push needs a login" + Bash            -> passes
    (no text)                         + Bash            -> passes
    any text                          + AskUserQuestion -> passes, the text is the brief

The text is already on the user's screen, so the reminder only teaches the
rest of the session. It quotes the note and names the labels chat between tool
calls may open with, which the session prompt in
``.agents/agents/dev-env-session.md`` sets out under ``# Chat``.

Quiet branches, which each emit nothing:

- a subagent's call (the payload carries ``agent_id``);
- a call that is not the first tool call of its message;
- a message in which any tool call shows the text as its brief: a question
  tool, ``ExitPlanMode``, or an ``mcp__ccd_session__`` tool;
- every call while the step-notes flag file exists, because
  ``blocking/step_note_gate.py`` then asks for a status line before each call,
  and the hook then reads no transcript;
- a missing or unreadable transcript;
- a call whose record the tail of the transcript does not hold within
  TRANSCRIPT_POLL_LIMIT_SECONDS.

The hook reads only the last TRANSCRIPT_TAIL_WINDOW_BYTES of the transcript,
so a long session costs the same read as a short one. It runs in every
main-thread session, also one that does not load the session prompt, and the
reminder names the allowed labels for that case.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)

from hooks_constants.chat_note_reminder_constants import (
    ALL_ALLOWED_LABELS,
    ALL_BRIEF_TOOL_NAMES,
    ALL_BRIEF_TOOL_PREFIXES,
    ALLOW_EXIT_CODE,
    ALLOWED_LABEL_PATTERN,
    BLOCK_ID_KEY,
    BLOCK_TYPE_KEY,
    CONTENT_KEY,
    LABEL_FORMAT,
    LABEL_LIST_LAST_SEPARATOR,
    LABEL_LIST_SEPARATOR,
    LINE_END_LOOKBACK_BYTES,
    MAXIMUM_QUOTE_LENGTH,
    MESSAGE_ID_KEY,
    MESSAGE_KEY,
    NOTE_JOINER,
    REMINDER_TEMPLATE,
    SUBAGENT_ID_KEY,
    TEXT_BLOCK_TYPE,
    TEXT_KEY,
    TOOL_NAME_BLOCK_KEY,
    TOOL_NAME_KEY,
    TOOL_USE_BLOCK_TYPE,
    TOOL_USE_ID_KEY,
    TRANSCRIPT_DECODE_ERRORS,
    TRANSCRIPT_ENCODING,
    TRANSCRIPT_LINE_END,
    TRANSCRIPT_PATH_KEY,
    TRANSCRIPT_POLL_INTERVAL_SECONDS,
    TRANSCRIPT_POLL_LIMIT_SECONDS,
    TRANSCRIPT_READ_MODE,
    TRANSCRIPT_TAIL_WINDOW_BYTES,
    TRIM_MARKER,
    WORD_SEPARATOR,
)
from hooks_constants.open_tasks_stop_gate_constants import ALL_QUESTION_TOOL_NAMES
from hooks_constants.post_tool_use_context import write_post_tool_use_context_to_stdout
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.step_note_gate_constants import STEP_NOTES_ON_FLAG_PATH
from hooks_constants.transcript_poll import transcript_scans


def _message_of(transcript_line: str) -> dict[str, object]:
    try:
        parsed_line = json.loads(transcript_line)
    except json.JSONDecodeError:
        return {}
    message = parsed_line.get(MESSAGE_KEY) if isinstance(parsed_line, dict) else None
    return message if isinstance(message, dict) else {}


def _content_blocks(all_message_fields: dict[str, object]) -> list[dict[str, object]]:
    all_content = all_message_fields.get(CONTENT_KEY)
    if not isinstance(all_content, list):
        return []
    return [each_block for each_block in all_content if isinstance(each_block, dict)]


def _call_position(all_blocks: list[dict[str, object]], tool_use_id: str) -> int | None:
    for each_position, each_block in enumerate(all_blocks):
        if (
            each_block.get(BLOCK_TYPE_KEY) == TOOL_USE_BLOCK_TYPE
            and each_block.get(BLOCK_ID_KEY) == tool_use_id
        ):
            return each_position
    return None


def _blocks_of_message(all_transcript_lines: list[str], message_id: object) -> list[dict[str, object]]:
    if not isinstance(message_id, str) or not message_id:
        return []
    all_blocks: list[dict[str, object]] = []
    for each_line in all_transcript_lines:
        if message_id not in each_line:
            continue
        all_message_fields = _message_of(each_line)
        if all_message_fields.get(MESSAGE_ID_KEY) == message_id:
            all_blocks.extend(_content_blocks(all_message_fields))
    return all_blocks


def _calling_message(
    all_transcript_lines: list[str], tool_use_id: str
) -> tuple[list[dict[str, object]], list[dict[str, object]]] | None:
    """Return the blocks before the call and every block of the calling message."""
    for each_index in range(len(all_transcript_lines) - 1, -1, -1):
        if tool_use_id not in all_transcript_lines[each_index]:
            continue
        all_message_fields = _message_of(all_transcript_lines[each_index])
        all_blocks = _content_blocks(all_message_fields)
        call_position = _call_position(all_blocks, tool_use_id)
        if call_position is None:
            continue
        message_id = all_message_fields.get(MESSAGE_ID_KEY)
        all_earlier_blocks = _blocks_of_message(all_transcript_lines[:each_index], message_id)
        all_later_blocks = _blocks_of_message(all_transcript_lines[each_index + 1 :], message_id)
        return (
            all_earlier_blocks + all_blocks[:call_position],
            all_earlier_blocks + all_blocks + all_later_blocks,
        )
    return None


def _tool_names(all_blocks: list[dict[str, object]]) -> list[str]:
    all_names = [
        each_block.get(TOOL_NAME_BLOCK_KEY)
        for each_block in all_blocks
        if each_block.get(BLOCK_TYPE_KEY) == TOOL_USE_BLOCK_TYPE
    ]
    return [each_name for each_name in all_names if isinstance(each_name, str)]


def note_before_call(all_transcript_lines: list[str], tool_use_id: str) -> str | None:
    """Return the chat text the calling message wrote before its first tool call.

    Returns None when the transcript does not hold the call. Returns an empty
    string when an earlier tool call of the same message already stands
    before this one, when any tool call of the message shows the text as its
    brief, or when the message wrote no text. Only lines holding the id
    substring are parsed, so a long transcript stays inside the hook timeout.
    """
    calling_message = _calling_message(all_transcript_lines, tool_use_id)
    if calling_message is None:
        return None
    all_earlier_blocks, all_message_blocks = calling_message
    if _tool_names(all_earlier_blocks):
        return ""
    if any(shows_text_as_brief(each_name) for each_name in _tool_names(all_message_blocks)):
        return ""
    all_texts = [
        each_block.get(TEXT_KEY)
        for each_block in all_earlier_blocks
        if each_block.get(BLOCK_TYPE_KEY) == TEXT_BLOCK_TYPE
    ]
    return NOTE_JOINER.join(
        each_text.strip()
        for each_text in all_texts
        if isinstance(each_text, str) and each_text.strip()
    )


def _decoded(transcript_bytes: bytes) -> str:
    return transcript_bytes.decode(TRANSCRIPT_ENCODING, errors=TRANSCRIPT_DECODE_ERRORS)


def transcript_tail(transcript_path_value: object) -> tuple[str, list[str]] | None:
    """Return the cut first line and the whole lines of the transcript's tail window.

    The window is the last TRANSCRIPT_TAIL_WINDOW_BYTES of the file, so a long
    session costs the same read as a short one. A window that starts inside a
    line returns that partial line apart from the whole lines after it. The
    read starts one byte before the window, so a window that starts on a line
    start keeps that line whole and returns an empty cut line. Returns None
    when the path is missing or the file cannot be read.
    """
    if not isinstance(transcript_path_value, str) or not transcript_path_value:
        return None
    try:
        with Path(transcript_path_value).open(TRANSCRIPT_READ_MODE) as transcript_file:
            window_start = max(0, transcript_file.seek(0, os.SEEK_END) - TRANSCRIPT_TAIL_WINDOW_BYTES)
            transcript_file.seek(max(0, window_start - LINE_END_LOOKBACK_BYTES))
            all_window_lines = transcript_file.read().split(TRANSCRIPT_LINE_END)
    except (OSError, ValueError):
        return None
    cut_line = all_window_lines.pop(0) if window_start > 0 else b""
    return _decoded(cut_line), [_decoded(each_line) for each_line in all_window_lines]


def _call_note(all_hook_fields: dict[str, object]) -> str:
    """Return the note before the call, polling to a deadline while its record is unwritten.

    PostToolUse can start before the harness appends the tool-use record, so a
    missing record gets another read on change and at the deadline. A
    call whose own record is larger than the tail window shows only in the cut
    line, and it gets no note and no further read.
    """
    tool_use_id = all_hook_fields.get(TOOL_USE_ID_KEY)
    if not isinstance(tool_use_id, str) or not tool_use_id:
        return ""
    transcript_path = all_hook_fields.get(TRANSCRIPT_PATH_KEY)
    for _ in transcript_scans(
        transcript_path, TRANSCRIPT_POLL_LIMIT_SECONDS, TRANSCRIPT_POLL_INTERVAL_SECONDS, time
    ):
        tail = transcript_tail(transcript_path)
        if tail is None:
            return ""
        cut_line, all_transcript_lines = tail
        note = note_before_call(all_transcript_lines, tool_use_id)
        if note is not None:
            return note
        if tool_use_id in cut_line:
            return ""
        del tail, cut_line, all_transcript_lines
    return ""


def shows_text_as_brief(tool_name: str) -> bool:
    """Return True for a tool whose card the text before it introduces."""
    return (
        tool_name in ALL_QUESTION_TOOL_NAMES
        or tool_name in ALL_BRIEF_TOOL_NAMES
        or tool_name.startswith(ALL_BRIEF_TOOL_PREFIXES)
    )


def reminder_for(note: str) -> str:
    """Return the reminder that quotes the note and lists the allowed labels."""
    single_line_note = WORD_SEPARATOR.join(note.split())
    quote = (
        single_line_note
        if len(single_line_note) <= MAXIMUM_QUOTE_LENGTH
        else single_line_note[:MAXIMUM_QUOTE_LENGTH].rstrip() + TRIM_MARKER
    )
    all_labels = [LABEL_FORMAT.format(label=each_label) for each_label in ALL_ALLOWED_LABELS]
    label_list = (
        LABEL_LIST_SEPARATOR.join(all_labels[:-1]) + LABEL_LIST_LAST_SEPARATOR + all_labels[-1]
    )
    return REMINDER_TEMPLATE.format(quote=quote, labels=label_list)


def main() -> int:
    hook_input = read_hook_input_dictionary_from_stdin()
    if hook_input is None or hook_input.get(SUBAGENT_ID_KEY):
        return ALLOW_EXIT_CODE
    tool_name = hook_input.get(TOOL_NAME_KEY)
    if not isinstance(tool_name, str) or shows_text_as_brief(tool_name):
        return ALLOW_EXIT_CODE
    if STEP_NOTES_ON_FLAG_PATH.exists():
        return ALLOW_EXIT_CODE
    note = _call_note(hook_input)
    if not note or ALLOWED_LABEL_PATTERN.match(note):
        return ALLOW_EXIT_CODE
    write_post_tool_use_context_to_stdout(reminder_for(note))
    return ALLOW_EXIT_CODE


if __name__ == "__main__":
    sys.exit(main())
