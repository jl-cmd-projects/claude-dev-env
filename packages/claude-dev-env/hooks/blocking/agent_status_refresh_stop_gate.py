#!/usr/bin/env python3
"""Hold a turn end while a live agent-status page has no timed refresh.

The ``agent-status-page`` skill asks for a write at least once every
``heartbeat_seconds``. A page whose only writer is the session that built it
goes stale whenever no other session reports to it. The gate reads the session
transcript at each Stop::

    status start      a Bash or PowerShell call that runs status_update.mjs with
                      the init command (the last one counts), else the first
                      ArtifactData write to status/current
    scheduling call   CronCreate, ScheduleWakeup or a scheduled-task create that
                      did not fail, after the status start

    start, no scheduling call after it, a task still open  -> hold
    start, scheduling call after it                         -> quiet
    every task done or skipped in the written status        -> quiet
    no status start in the session                          -> quiet
    stop_hook_active, or an unreadable transcript           -> quiet

The status object comes from the last status/current write: its ``file_path``
file as it stands now, else its inline ``data``. A status that cannot be read
counts as open. A hold exits 2 with a block object, through ``hold_stop``.
"""

from __future__ import annotations

import itertools
import json
import shlex
import sys
from pathlib import Path

_hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if _hooks_root_directory not in sys.path:
    sys.path.insert(0, _hooks_root_directory)

from auto_mode_question_transcript import TranscriptCall, read_transcript
from hooks_constants.agent_status_refresh_stop_gate_constants import (
    ACTION_INPUT_KEY,
    ALL_CLOSED_TASK_STATES,
    ALL_SCHEDULING_TOOL_NAMES,
    ALL_SHELL_SEPARATOR_TOKENS,
    ALL_SHELL_TOOL_NAMES,
    ALL_WRITE_ACTIONS,
    ALLOW_EXIT_CODE,
    ARTIFACT_DATA_TOOL_NAME,
    COLLECTION_INPUT_KEY,
    COMMAND_INPUT_KEY,
    DOCUMENT_ID_INPUT_KEY,
    FILE_PATH_INPUT_KEY,
    HALF_DIVISOR,
    HEARTBEAT_SECONDS_KEY,
    HOLD_REASON_TEMPLATE,
    HOOK_EVENT_NAME_KEY,
    INIT_COMMAND_NAME,
    INLINE_STATUS_INPUT_KEY,
    MINIMUM_REFRESH_MINUTES,
    PATH_SEPARATOR_BACKSLASH,
    PATH_SEPARATOR_SLASH,
    REFRESH_INTERVAL_WITH_HEARTBEAT_TEMPLATE,
    REFRESH_INTERVAL_WITHOUT_HEARTBEAT,
    SECONDS_PER_MINUTE,
    STATUS_COLLECTION,
    STATUS_DOCUMENT_ID,
    STATUS_FILE_ENCODING,
    STATUS_UPDATE_SCRIPT_NAME,
    STOP_EVENT_NAME,
    STOP_HOOK_ACTIVE_KEY,
    TASK_STATE_KEY,
    TASKS_KEY,
    TRANSCRIPT_PATH_KEY,
)
from hooks_constants.hook_block_logger import log_hook_block
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.stop_hook_hold import hold_stop

JsonObject = dict[str, object]


def _shell_tokens(command: str) -> list[str]:
    normalized_command = command.replace(PATH_SEPARATOR_BACKSLASH, PATH_SEPARATOR_SLASH)
    try:
        lexer = shlex.shlex(normalized_command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        return list(lexer)
    except ValueError:
        return normalized_command.split()


def _segment_runs_init(all_segment_tokens: list[str]) -> bool:
    all_script_indexes = [
        each_index
        for each_index, each_token in enumerate(all_segment_tokens)
        if each_token.endswith(STATUS_UPDATE_SCRIPT_NAME)
    ]
    return bool(all_script_indexes) and INIT_COMMAND_NAME in all_segment_tokens[all_script_indexes[0] + 1 :]


def _init_follows_status_update(all_tokens: list[str]) -> bool:
    return any(
        _segment_runs_init(list(each_segment))
        for is_separator, each_segment in itertools.groupby(
            all_tokens, key=lambda each_token: each_token in ALL_SHELL_SEPARATOR_TOKENS
        )
        if not is_separator
    )


def _runs_status_init(call: TranscriptCall) -> bool:
    if call.tool_name not in ALL_SHELL_TOOL_NAMES or not isinstance(call.tool_input, dict):
        return False
    command = call.tool_input.get(COMMAND_INPUT_KEY)
    return isinstance(command, str) and _init_follows_status_update(_shell_tokens(command))


def _writes_status_document(call: TranscriptCall) -> bool:
    if call.tool_name != ARTIFACT_DATA_TOOL_NAME or not isinstance(call.tool_input, dict):
        return False
    return (
        call.tool_input.get(ACTION_INPUT_KEY) in ALL_WRITE_ACTIONS
        and call.tool_input.get(COLLECTION_INPUT_KEY) == STATUS_COLLECTION
        and call.tool_input.get(DOCUMENT_ID_INPUT_KEY) == STATUS_DOCUMENT_ID
    )


def _status_start_index(all_calls: list[TranscriptCall]) -> int | None:
    all_init_indexes = [
        each_index for each_index, each_call in enumerate(all_calls) if _runs_status_init(each_call)
    ]
    if all_init_indexes:
        return all_init_indexes[-1]
    for each_index, each_call in enumerate(all_calls):
        if _writes_status_document(each_call):
            return each_index
    return None


def _has_scheduling_call_after(all_calls: list[TranscriptCall], start_index: int) -> bool:
    return any(
        each_call.tool_name in ALL_SCHEDULING_TOOL_NAMES and not each_call.is_error
        for each_call in all_calls[start_index + 1 :]
    )


def _written_status(all_calls: list[TranscriptCall]) -> JsonObject | None:
    all_writes = [each for each in all_calls if _writes_status_document(each)]
    if not all_writes or not isinstance(all_writes[-1].tool_input, dict):
        return None
    write_input = all_writes[-1].tool_input
    file_path = write_input.get(FILE_PATH_INPUT_KEY)
    inline_status = write_input.get(INLINE_STATUS_INPUT_KEY)
    if isinstance(file_path, str):
        try:
            status_text = Path(file_path).read_text(encoding=STATUS_FILE_ENCODING)
            inline_status = json.loads(status_text)
        except (OSError, ValueError):
            inline_status = None
    return inline_status if isinstance(inline_status, dict) else None


def _is_run_finished(status: JsonObject | None) -> bool:
    if status is None:
        return False
    all_tasks = status.get(TASKS_KEY)
    if not isinstance(all_tasks, list) or not all_tasks:
        return False
    return all(
        isinstance(each_task, dict) and each_task.get(TASK_STATE_KEY) in ALL_CLOSED_TASK_STATES
        for each_task in all_tasks
    )


def _refresh_interval(status: JsonObject | None) -> str:
    heartbeat_seconds = status.get(HEARTBEAT_SECONDS_KEY) if status is not None else None
    if not isinstance(heartbeat_seconds, int) or isinstance(heartbeat_seconds, bool):
        return REFRESH_INTERVAL_WITHOUT_HEARTBEAT
    if heartbeat_seconds <= 0:
        return REFRESH_INTERVAL_WITHOUT_HEARTBEAT
    minutes = max(MINIMUM_REFRESH_MINUTES, heartbeat_seconds // HALF_DIVISOR // SECONDS_PER_MINUTE)
    return REFRESH_INTERVAL_WITH_HEARTBEAT_TEMPLATE.format(
        minutes=minutes, heartbeat_seconds=heartbeat_seconds
    )


def hold_reason_for_stop(all_stop_fields: JsonObject) -> str | None:
    """Return the hold text for one Stop payload, or None to let the turn end.

    Args:
        all_stop_fields: The Stop hook input JSON.

    Returns:
        The hold text when the session started a status page, scheduled no
        refresh after it, and has a task still open; otherwise None.
    """
    if all_stop_fields.get(HOOK_EVENT_NAME_KEY) != STOP_EVENT_NAME:
        return None
    if all_stop_fields.get(STOP_HOOK_ACTIVE_KEY) is True:
        return None
    raw_transcript_path = all_stop_fields.get(TRANSCRIPT_PATH_KEY)
    if not isinstance(raw_transcript_path, str):
        return None
    all_calls = read_transcript(Path(raw_transcript_path)).all_calls
    start_index = _status_start_index(all_calls)
    if start_index is None or _has_scheduling_call_after(all_calls, start_index):
        return None
    status = _written_status(all_calls)
    if _is_run_finished(status):
        return None
    return HOLD_REASON_TEMPLATE.format(interval=_refresh_interval(status))


def main() -> int:
    """Hold the turn end while a status page has no timed refresh, else stay quiet.

    Returns:
        Zero for a quiet pass, and the hold exit code for a hold.
    """
    all_stop_fields = read_hook_input_dictionary_from_stdin()
    if all_stop_fields is None:
        return ALLOW_EXIT_CODE
    hold_reason = hold_reason_for_stop(all_stop_fields)
    if hold_reason is None:
        return ALLOW_EXIT_CODE
    log_hook_block(Path(__file__).name, STOP_EVENT_NAME, hold_reason)
    return hold_stop(all_stop_fields, hold_reason)


if __name__ == "__main__":
    sys.exit(main())
