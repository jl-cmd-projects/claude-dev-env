#!/usr/bin/env python3
"""Note, at turn end, a live agent-status page that has no timed refresh.

The ``agent-status-page`` skill asks for a write at least once every
``heartbeat_seconds``. A page whose only writer is the session that built it
goes stale whenever no other session reports to it. The gate reads the session
transcript at each Stop::

    status event      a Bash or PowerShell call that runs status_update.mjs, or an
                      ArtifactData set, update or batch write to status/current
    status start      the last status_update.mjs init call; a session with no init
                      call, such as one run of a scheduled refresh, has none
    scheduling call   CronCreate, ScheduleWakeup or a scheduled-task create that
                      did not fail, after the status start

    start, no scheduling call after it, a task still open  -> note
    start, recurring scheduling call after it               -> quiet
    start, one-shot call (ScheduleWakeup, recurring false)
        after the last status event                         -> quiet
    every task done or skipped in the last status           -> quiet
    last status unreadable, or no status start              -> quiet
    stop_hook_active, or an unreadable transcript           -> quiet

The last status is the one the newest status event names: its ArtifactData
``file_path`` file as it stands now, else its inline ``data``, or the ``--state``
JSON file or ``--html`` page that status_update.mjs was given. A note is saved
for the next prompt through ``defer_stop_finding``; the gate holds no turn,
prints nothing and exits 0.
"""

from __future__ import annotations

import itertools
import json
import os
import shlex
import sys
from pathlib import Path, PureWindowsPath

_hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if _hooks_root_directory not in sys.path:
    sys.path.insert(0, _hooks_root_directory)

from auto_mode_question_transcript import TranscriptCall, read_transcript
from hooks_constants.agent_status_refresh_stop_gate_constants import (
    ACTION_INPUT_KEY,
    ALL_CLOSED_TASK_STATES,
    ALL_NODE_PROGRAM_NAMES,
    ALL_ONE_SHOT_TOOL_NAMES,
    ALL_SCHEDULING_TOOL_NAMES,
    ALL_SHELL_SEPARATOR_TOKENS,
    ALL_SHELL_TOOL_NAMES,
    ALL_STATE_OPTIONS,
    ALL_WRITE_ACTIONS,
    ALLOW_EXIT_CODE,
    ARTIFACT_DATA_TOOL_NAME,
    BATCH_ACTION,
    BATCH_OPERATION_KEY,
    BATCH_WRITES_KEY,
    COLLECTION_INPUT_KEY,
    CHANGE_DIRECTORY_COMMAND,
    COMMAND_INPUT_KEY,
    CRON_EXPRESSION_KEY,
    DOCUMENT_ID_INPUT_KEY,
    EMBEDDED_STATUS_PATTERN,
    EXECUTABLE_SUFFIX,
    FILE_PATH_INPUT_KEY,
    FIRE_AT_KEY,
    HALF_DIVISOR,
    HEARTBEAT_SECONDS_KEY,
    HOLD_REASON_TEMPLATE,
    HOOK_EVENT_NAME_KEY,
    INIT_COMMAND_NAME,
    INLINE_STATUS_INPUT_KEY,
    MINIMUM_REFRESH_MINUTES,
    NETWORK_PATH_PREFIX,
    OPTION_PREFIX,
    PATH_SEPARATOR_BACKSLASH,
    PATH_SEPARATOR_SLASH,
    RECURRING_INPUT_KEY,
    REFRESH_INTERVAL_WITH_HEARTBEAT_TEMPLATE,
    REFRESH_INTERVAL_WITHOUT_HEARTBEAT,
    SCHEDULED_TASK_TOOL_NAME,
    SECONDS_PER_MINUTE,
    SHELL_OPTION_PREFIX,
    STATUS_COLLECTION,
    STATUS_DOCUMENT_ID,
    STATUS_FILE_ENCODING,
    STATUS_UPDATE_SCRIPT_NAME,
    STOP_EVENT_NAME,
    STOP_HOOK_ACTIVE_KEY,
    TASK_STATE_KEY,
    TASKS_KEY,
    TRANSCRIPT_PATH_KEY,
    WORKING_DIRECTORY_KEY,
)
from hooks_constants.hook_block_logger import log_hook_block
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.deferred_finding import defer_stop_finding

JsonObject = dict[str, object]


def _shell_tokens(command: str) -> list[str]:
    normalized_command = command.replace(PATH_SEPARATOR_BACKSLASH, PATH_SEPARATOR_SLASH)
    try:
        lexer = shlex.shlex(normalized_command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        return list(lexer)
    except ValueError:
        return normalized_command.split()


def _command_tokens(call: TranscriptCall) -> list[str] | None:
    if call.tool_name not in ALL_SHELL_TOOL_NAMES or not isinstance(call.tool_input, dict):
        return None
    command = call.tool_input.get(COMMAND_INPUT_KEY)
    if not isinstance(command, str) or STATUS_UPDATE_SCRIPT_NAME not in command:
        return None
    return _shell_tokens(command)


def _program_name(token: str) -> str:
    return Path(token).name.lower().removesuffix(EXECUTABLE_SUFFIX)


def _arguments_after_script(all_segment_tokens: list[str]) -> list[str] | None:
    if not all_segment_tokens or _program_name(all_segment_tokens[0]) not in ALL_NODE_PROGRAM_NAMES:
        return None
    all_script_candidates = [
        each_index
        for each_index, each_token in enumerate(all_segment_tokens)
        if each_index > 0 and not each_token.startswith(SHELL_OPTION_PREFIX)
    ]
    if not all_script_candidates:
        return None
    return all_segment_tokens[all_script_candidates[0] + 1 :]


def _status_update_arguments(call: TranscriptCall) -> list[str] | None:
    all_tokens = _command_tokens(call)
    if all_tokens is None:
        return None
    for each_is_separator, each_segment in itertools.groupby(
        all_tokens, key=lambda each_token: each_token in ALL_SHELL_SEPARATOR_TOKENS
    ):
        all_arguments = None if each_is_separator else _arguments_after_script(list(each_segment))
        if all_arguments is not None:
            return all_arguments
    return None


def _status_command(all_arguments: list[str]) -> str | None:
    all_remaining = iter(all_arguments)
    for each_argument in all_remaining:
        if not each_argument.startswith(OPTION_PREFIX):
            return each_argument
        next(all_remaining, None)
    return None


def _runs_status_init(call: TranscriptCall) -> bool:
    all_arguments = _status_update_arguments(call)
    return all_arguments is not None and _status_command(all_arguments) == INIT_COMMAND_NAME


def _status_writes(call: TranscriptCall) -> list[JsonObject]:
    if call.tool_name != ARTIFACT_DATA_TOOL_NAME or not isinstance(call.tool_input, dict):
        return []
    action = call.tool_input.get(ACTION_INPUT_KEY)
    all_candidates: list[object] = [{**call.tool_input, BATCH_OPERATION_KEY: action}]
    if action == BATCH_ACTION:
        all_batch_writes = call.tool_input.get(BATCH_WRITES_KEY)
        all_candidates = all_batch_writes if isinstance(all_batch_writes, list) else []
    return [
        each_candidate
        for each_candidate in all_candidates
        if isinstance(each_candidate, dict)
        and each_candidate.get(BATCH_OPERATION_KEY) in ALL_WRITE_ACTIONS
        and each_candidate.get(COLLECTION_INPUT_KEY) == STATUS_COLLECTION
        and each_candidate.get(DOCUMENT_ID_INPUT_KEY) == STATUS_DOCUMENT_ID
    ]


def _is_status_event(call: TranscriptCall) -> bool:
    if call.is_error:
        return False
    return _status_update_arguments(call) is not None or bool(_status_writes(call))


def _status_start_index(all_events: list[int], all_calls: list[TranscriptCall]) -> int | None:
    all_init_indexes = [each for each in all_events if _runs_status_init(all_calls[each])]
    return all_init_indexes[-1] if all_init_indexes else None


def _is_recurring(call: TranscriptCall) -> bool:
    if call.tool_name in ALL_ONE_SHOT_TOOL_NAMES:
        return False
    if not isinstance(call.tool_input, dict):
        return True
    if call.tool_name == SCHEDULED_TASK_TOOL_NAME:
        return bool(call.tool_input.get(CRON_EXPRESSION_KEY))
    return call.tool_input.get(RECURRING_INPUT_KEY) is not False


def _never_fires(call: TranscriptCall) -> bool:
    return (
        call.tool_name == SCHEDULED_TASK_TOOL_NAME
        and isinstance(call.tool_input, dict)
        and not call.tool_input.get(CRON_EXPRESSION_KEY)
        and not call.tool_input.get(FIRE_AT_KEY)
    )


def _refreshes_after(call: TranscriptCall, index: int, last_event_index: int) -> bool:
    if call.tool_name not in ALL_SCHEDULING_TOOL_NAMES or call.is_error or _never_fires(call):
        return False
    return index > last_event_index or _is_recurring(call)


def _has_refresh_after(
    all_calls: list[TranscriptCall], start_index: int, last_event_index: int
) -> bool:
    return any(
        _refreshes_after(all_calls[each_index], each_index, last_event_index)
        for each_index in range(start_index + 1, len(all_calls))
    )


def _is_network_path(path_text: str) -> bool:
    backslash_text = path_text.replace(PATH_SEPARATOR_SLASH, PATH_SEPARATOR_BACKSLASH)
    return backslash_text.startswith(NETWORK_PATH_PREFIX) or PureWindowsPath(
        backslash_text
    ).drive.startswith(NETWORK_PATH_PREFIX)


def _is_inside(path_text: str, root_text: str) -> bool:
    all_normalized_texts = [os.path.normcase(each) for each in (path_text, root_text)]
    try:
        return os.path.commonpath(all_normalized_texts) == all_normalized_texts[1]
    except ValueError:
        return False


def _changed_directory(call: TranscriptCall) -> str | None:
    all_tokens = _command_tokens(call) or []
    all_targets = [
        all_tokens[each_index + 1]
        for each_index, each_token in enumerate(all_tokens[:-1])
        if each_token == CHANGE_DIRECTORY_COMMAND
    ]
    return all_targets[-1] if all_targets else None


def _readable_path(
    file_path: str, changed_directory: str | None, session_directory: str | None
) -> Path | None:
    all_path_texts = [file_path, changed_directory or "", session_directory or ""]
    if session_directory is None or any(_is_network_path(each) for each in all_path_texts):
        return None
    session_root = os.path.normpath(session_directory)
    joined_path = os.path.normpath(os.path.join(session_root, changed_directory or "", file_path))
    if not os.path.isabs(session_root) or not _is_inside(joined_path, session_root):
        return None
    try:
        resolved_path = Path(joined_path).resolve()
        if not _is_inside(str(resolved_path), str(Path(session_root).resolve())):
            return None
    except (OSError, ValueError):
        return None
    return resolved_path


def _status_from_file(
    file_path: str, changed_directory: str | None, session_directory: str | None
) -> JsonObject | None:
    readable_path = _readable_path(file_path, changed_directory, session_directory)
    if readable_path is None:
        return None
    try:
        status_text = readable_path.read_text(encoding=STATUS_FILE_ENCODING)
        embedded_match = EMBEDDED_STATUS_PATTERN.search(status_text)
        status = json.loads(embedded_match.group(1) if embedded_match else status_text)
    except (OSError, ValueError):
        return None
    return status if isinstance(status, dict) else None


def _status_file_names(call: TranscriptCall) -> list[str]:
    all_arguments = _status_update_arguments(call) or []
    all_names = [
        all_arguments[each_index + 1]
        for each_index, each_argument in enumerate(all_arguments[:-1])
        if each_argument in ALL_STATE_OPTIONS
    ]
    for each_write in _status_writes(call):
        file_path = each_write.get(FILE_PATH_INPUT_KEY)
        if isinstance(file_path, str):
            all_names.append(file_path)
    return all_names


def _last_status(call: TranscriptCall, session_directory: str | None) -> JsonObject | None:
    all_names = _status_file_names(call)
    if all_names:
        return _status_from_file(all_names[-1], _changed_directory(call), session_directory)
    all_writes = _status_writes(call)
    inline_status = all_writes[-1].get(INLINE_STATUS_INPUT_KEY) if all_writes else None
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
    """Return the finding text for one Stop payload, or None for no finding.

    Args:
        all_stop_fields: The Stop hook input JSON.

    Returns:
        The finding text when the session started a status page, scheduled no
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
    all_events = [each_index for each_index, each in enumerate(all_calls) if _is_status_event(each)]
    start_index = _status_start_index(all_events, all_calls)
    if start_index is None or _has_refresh_after(all_calls, start_index, all_events[-1]):
        return None
    session_directory = all_stop_fields.get(WORKING_DIRECTORY_KEY)
    status = _last_status(
        all_calls[all_events[-1]], session_directory if isinstance(session_directory, str) else None
    )
    if status is None or _is_run_finished(status):
        return None
    return HOLD_REASON_TEMPLATE.format(interval=_refresh_interval(status))


def main() -> int:
    """Save a note while a status page has no timed refresh, else stay quiet.

    Returns:
        Zero, whether or not a note was saved.
    """
    all_stop_fields = read_hook_input_dictionary_from_stdin()
    if all_stop_fields is None:
        return ALLOW_EXIT_CODE
    hold_reason = hold_reason_for_stop(all_stop_fields)
    if hold_reason is None:
        return ALLOW_EXIT_CODE
    log_hook_block(Path(__file__).name, STOP_EVENT_NAME, hold_reason)
    return defer_stop_finding(all_stop_fields, Path(__file__).stem, hold_reason)


if __name__ == "__main__":
    sys.exit(main())
