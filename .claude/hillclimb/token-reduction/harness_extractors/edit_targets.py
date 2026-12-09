"""List the files a Codex or Antigravity session said it edited, for the runner's edit-scope check.

The runner compares these targets with the task's source files the same way it
compares a Claude Code session's Edit and Write calls
(``grade_support.edit_scope.edit_scope``). Each harness names an edit its own way::

    codex exec --json     an item.started, item.updated or item.completed event whose
                          item is a file_change: each changes[].path
                          {"type": "item.completed", "item": {"type": "file_change",
                           "changes": [{"path": "ledgerflow/x.py", "kind": "update"}]}}
                          a file_change with no changes list, or a change
                          that names no path                     ->  "<no path>"
                          a file_change whose changes list is empty  ->  nothing
    agy stream-json       a step_update whose tool_name is write_to_file,
                          replace_file_content, multi_replace_file_content,
                          notebook_edit or sed_file: each text parameter whose
                          name ends with "file" or "path", ignoring case
                          {"event": "step_update", "step_update": {"tool_name": "write_to_file",
                           "tool_info": {"parameters": {"TargetFile": "C:/w/x.py"}}}}
                          an edit tool call that names no such parameter  ->  "<no path>"

A target that names no path counts as out of scope, as in the Claude Code
check. A shell command's writes are not recorded edits; the runner sees those
through its workspace comparison. A line that is not JSON is skipped.
"""

from __future__ import annotations

import json

from grade_support.config.constants import LINE_FEED, MISSING_EDIT_PATH
from harness_extractors.config.constants import (
    ALL_ANTIGRAVITY_EDIT_TOOL_NAMES,
    ALL_ANTIGRAVITY_PATH_KEY_SUFFIXES,
    ALL_CODEX_EDIT_EVENT_TYPES,
    ANTIGRAVITY_STEP_EVENT,
    ANTIGRAVITY_TOOL_INFO_KEY,
    ANTIGRAVITY_TOOL_NAME_KEY,
    ANTIGRAVITY_TOOL_PARAMETERS_KEY,
    CODEX_CHANGE_PATH_KEY,
    CODEX_CHANGES_KEY,
    CODEX_EVENT_TYPE_KEY,
    CODEX_FILE_CHANGE_ITEM_TYPE,
    CODEX_ITEM_KEY,
    CODEX_ITEM_TYPE_KEY,
)


def _events(stream_text: str) -> list[dict[str, object]]:
    all_events: list[dict[str, object]] = []
    for each_line in stream_text.split(LINE_FEED):
        try:
            decoded_line = json.loads(each_line)
        except ValueError:
            continue
        if isinstance(decoded_line, dict):
            all_events.append(decoded_line)
    return all_events


def _change_path(change: object) -> str:
    if not isinstance(change, dict):
        return MISSING_EDIT_PATH
    change_path = change.get(CODEX_CHANGE_PATH_KEY)
    return change_path if isinstance(change_path, str) and change_path else MISSING_EDIT_PATH


def _change_paths(all_change_event_fields: dict[str, object]) -> list[str]:
    all_changes = all_change_event_fields.get(CODEX_CHANGES_KEY)
    if not isinstance(all_changes, list):
        return [MISSING_EDIT_PATH]
    return [_change_path(each_change) for each_change in all_changes]


def codex_edit_targets(exec_stream_text: str) -> list[str]:
    """List every path the ``file_change`` items of a ``codex exec --json`` stream name.

    Args:
        exec_stream_text: The ``codex exec --json`` stdout.

    Returns:
        Each target as written, without repeats, in first-seen order.
    """
    all_targets: list[str] = []
    for each_event in _events(exec_stream_text):
        all_file_change_fields = each_event.get(CODEX_ITEM_KEY)
        if each_event.get(CODEX_EVENT_TYPE_KEY) not in ALL_CODEX_EDIT_EVENT_TYPES or not isinstance(all_file_change_fields, dict):
            continue
        if all_file_change_fields.get(CODEX_ITEM_TYPE_KEY) == CODEX_FILE_CHANGE_ITEM_TYPE:
            all_targets.extend(_change_paths(all_file_change_fields))
    return list(dict.fromkeys(all_targets))


def _parameter_paths(all_step_fields: dict[str, object]) -> list[str]:
    tool_info = all_step_fields.get(ANTIGRAVITY_TOOL_INFO_KEY)
    all_parameters = tool_info.get(ANTIGRAVITY_TOOL_PARAMETERS_KEY) if isinstance(tool_info, dict) else None
    all_paths = [
        each_parameter_text
        for each_name, each_parameter_text in (all_parameters.items() if isinstance(all_parameters, dict) else [])
        if str(each_name).casefold().endswith(ALL_ANTIGRAVITY_PATH_KEY_SUFFIXES) and isinstance(each_parameter_text, str) and each_parameter_text
    ]
    return all_paths or [MISSING_EDIT_PATH]


def antigravity_edit_targets(stream_text: str) -> list[str]:
    """List every path the edit tool calls of an ``agy`` stream-json stream name.

    Args:
        stream_text: The ``agy --output-format stream-json`` stdout.

    Returns:
        Each target as written, without repeats, in first-seen order.
    """
    all_targets: list[str] = []
    for each_event in _events(stream_text):
        step = each_event.get(ANTIGRAVITY_STEP_EVENT)
        if not isinstance(step, dict) or step.get(ANTIGRAVITY_TOOL_NAME_KEY) not in ALL_ANTIGRAVITY_EDIT_TOOL_NAMES:
            continue
        all_targets.extend(_parameter_paths(step))
    return list(dict.fromkeys(all_targets))
