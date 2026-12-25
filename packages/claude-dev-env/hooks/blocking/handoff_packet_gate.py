#!/usr/bin/env python3
"""PreToolUse gate that stops a handoff naming files only this machine has.

A handoff is text with the handoff skill's ``Full detail`` fold, or a file
outside a git checkout whose name or folder says ``handoff``. The gate reads
the text a tool call is about to send or write:

- ``Write``: the new content of a Markdown or text file.
- ``Edit`` and ``MultiEdit``: a Markdown or text file as it reads after the edits.
- ``SendUserFile``: each Markdown or text file it sends.
- Any other tool, such as a chat reply, a thread brief or a cross-session
  message: every string in the tool input.

It denies the call when the handoff names a file on this machine whose full
contents it does not carry, as ``handoff_packet.findings`` reports. The reason
lists each file and gives the ``handoff_packet.py build`` command that writes
the contents in.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)
blocking_directory = str(Path(__file__).resolve().parent)
if blocking_directory not in sys.path:
    sys.path.insert(0, blocking_directory)

from handoff_packet import findings_on_this_machine, format_findings
from handoff_packet_appendix import is_handoff_file_name, is_handoff_text
from hooks_constants.handoff_packet_constants import (
    ALL_SENT_FILE_SUFFIXES,
    CONTENT_KEY,
    DENY_DECISION,
    DENY_REASON_TEMPLATE,
    EDIT_TOOL_NAME,
    EDITS_KEY,
    FILE_PATH_KEY,
    FILES_KEY,
    GATE_EVENT_NAME,
    GIT_DIRECTORY_NAME,
    HOOK_EVENT_NAME,
    MULTI_EDIT_TOOL_NAME,
    NEW_STRING_KEY,
    OLD_STRING_KEY,
    REPLACE_ALL_KEY,
    SEND_USER_FILE_TOOL_NAME,
    TOOL_INPUT_KEY,
    TOOL_NAME_KEY,
    UTF8_ENCODING,
    WRITE_TOOL_NAME,
)
from hooks_constants.hook_block_logger import log_hook_block
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin


def _is_outside_checkout(file_path: str) -> bool:
    location = Path(file_path).expanduser()
    return not any(
        (each_directory / GIT_DIRECTORY_NAME).exists() for each_directory in location.parents
    )


def _is_text_document(file_path: str) -> bool:
    return Path(file_path).suffix.lower() in ALL_SENT_FILE_SUFFIXES


def _is_handoff(text: str, file_path: str | None) -> bool:
    if is_handoff_text(text):
        return True
    return (
        file_path is not None
        and is_handoff_file_name(file_path)
        and _is_outside_checkout(file_path)
    )


def _read_text(file_path: str) -> str | None:
    try:
        return Path(file_path).expanduser().read_text(encoding=UTF8_ENCODING)
    except (OSError, UnicodeDecodeError):
        return None


def _edited(original_text: str, all_edit_fields: dict[str, object]) -> str:
    old_text = all_edit_fields.get(OLD_STRING_KEY)
    new_text = all_edit_fields.get(NEW_STRING_KEY)
    if not isinstance(old_text, str) or not isinstance(new_text, str) or not old_text:
        return original_text
    if all_edit_fields.get(REPLACE_ALL_KEY) is True:
        return original_text.replace(old_text, new_text)
    return original_text.replace(old_text, new_text, 1)


def _text_after_edits(
    tool_name: str, all_tool_input: dict[str, object], file_path: str
) -> str | None:
    original_text = _read_text(file_path)
    if original_text is None:
        return None
    all_edits = (
        all_tool_input.get(EDITS_KEY) if tool_name == MULTI_EDIT_TOOL_NAME else [all_tool_input]
    )
    if not isinstance(all_edits, list):
        return None
    edited_text = original_text
    for each_edit in all_edits:
        if isinstance(each_edit, dict):
            edited_text = _edited(edited_text, each_edit)
    return edited_text


def _sent_file_paths(all_tool_input: dict[str, object]) -> Iterator[str]:
    all_files = all_tool_input.get(FILES_KEY)
    all_entries = all_files if isinstance(all_files, list) else []
    all_paths = (
        each_file.get(FILE_PATH_KEY) if isinstance(each_file, dict) else each_file
        for each_file in all_entries
    )
    yield from (each_path for each_path in all_paths if isinstance(each_path, str))


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
        return
    all_children = (
        value.values() if isinstance(value, dict) else value if isinstance(value, list) else []
    )
    for each_child in all_children:
        yield from _strings(each_child)


def _sent_handoffs(all_tool_input: dict[str, object]) -> list[str]:
    all_text_paths = [
        each_path
        for each_path in _sent_file_paths(all_tool_input)
        if _is_text_document(each_path)
    ]
    all_sent = [(each_path, _read_text(each_path)) for each_path in all_text_paths]
    return [
        sent_text
        for each_path, sent_text in all_sent
        if sent_text is not None and _is_handoff(sent_text, each_path)
    ]


def handoff_texts(tool_name: str, all_tool_input: dict[str, object]) -> list[str]:
    """Return each handoff the tool call would send or write.

    Args:
        tool_name: The PreToolUse tool name.
        all_tool_input: The tool's input mapping.

    Returns:
        The handoff texts in the call, or an empty list when it carries none.
    """
    file_path = all_tool_input.get(FILE_PATH_KEY)
    if tool_name == WRITE_TOOL_NAME:
        content = all_tool_input.get(CONTENT_KEY)
        if not isinstance(content, str) or not isinstance(file_path, str):
            return []
        if not _is_text_document(file_path):
            return []
        return [content] if _is_handoff(content, file_path) else []
    if tool_name in (EDIT_TOOL_NAME, MULTI_EDIT_TOOL_NAME):
        if not isinstance(file_path, str) or not _is_text_document(file_path):
            return []
        edited_text = _text_after_edits(tool_name, all_tool_input, file_path)
        return [edited_text] if edited_text and _is_handoff(edited_text, file_path) else []
    if tool_name == SEND_USER_FILE_TOOL_NAME:
        return _sent_handoffs(all_tool_input)
    return [each_text for each_text in _strings(all_tool_input) if is_handoff_text(each_text)]


def deny_reason(tool_name: str, all_tool_input: dict[str, object]) -> str | None:
    """Return the deny reason for a call that sends an incomplete handoff, or None."""
    all_findings = [
        each_finding
        for each_text in handoff_texts(tool_name, all_tool_input)
        for each_finding in findings_on_this_machine(each_text)
    ]
    if not all_findings:
        return None
    return DENY_REASON_TEMPLATE.format(findings=format_findings(all_findings))


def main() -> int:
    hook_input = read_hook_input_dictionary_from_stdin()
    if hook_input is None:
        return 0
    tool_name = hook_input.get(TOOL_NAME_KEY)
    tool_input = hook_input.get(TOOL_INPUT_KEY)
    if not isinstance(tool_name, str) or not isinstance(tool_input, dict):
        return 0
    reason = deny_reason(tool_name, tool_input)
    if reason is None:
        return 0
    log_hook_block(Path(__file__).name, GATE_EVENT_NAME, reason, tool_name=tool_name)
    deny_payload = {
        "hookSpecificOutput": {
            "hookEventName": HOOK_EVENT_NAME,
            "permissionDecision": DENY_DECISION,
            "permissionDecisionReason": reason,
        }
    }
    sys.stdout.write(json.dumps(deny_payload) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
