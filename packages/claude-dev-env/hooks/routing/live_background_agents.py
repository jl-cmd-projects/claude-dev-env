"""Count the background agents a session started that have not reported an end.

The transcript is the source. A background ``Agent`` call records its start as
a tool result that carries ``toolUseResult`` with status ``async_launched`` and
an ``agentId``. The harness records its end as a ``<task-notification>`` block
naming that id, in a user message or a queued-command attachment. A
``SendMessage`` to an agent the session launched makes it live again until its
next notification.

::

    launch a1, launch a2                      -> 2
    launch a1, launch a2, notification a1     -> 1
    ... then SendMessage to a1                -> 2
    sidechain records, unreadable transcript  -> not counted, 0
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

from hooks_constants.agent_quota_throttle_hook_constants import (
    AGENT_ID_KEY,
    ALL_TRANSCRIPT_LINE_PREFILTER_MARKERS,
    ASSISTANT_RECORD_TYPE,
    ASYNC_LAUNCH_STATUS,
    ATTACHMENT_KEY,
    ATTACHMENT_RECORD_TYPE,
    BLOCK_TYPE_KEY,
    CONTENT_KEY,
    INPUT_KEY,
    IS_SIDECHAIN_KEY,
    MESSAGE_KEY,
    NAME_KEY,
    PROMPT_KEY,
    QUEUED_COMMAND_ATTACHMENT_TYPE,
    RECORD_TYPE_KEY,
    SEND_MESSAGE_TARGET_KEY,
    SEND_MESSAGE_TOOL_NAME,
    STATUS_KEY,
    TASK_ID_PATTERN,
    TASK_NOTIFICATION_BLOCK_PATTERN,
    TOOL_USE_BLOCK_TYPE,
    TOOL_USE_RESULT_KEY,
    TRANSCRIPT_DECODE_ERRORS,
    TRANSCRIPT_ENCODING,
    USER_RECORD_TYPE,
)


def _launched_agent_id(all_record_fields: dict[str, object]) -> str | None:
    launch_result = all_record_fields.get(TOOL_USE_RESULT_KEY)
    if not isinstance(launch_result, dict) or launch_result.get(STATUS_KEY) != ASYNC_LAUNCH_STATUS:
        return None
    agent_id = launch_result.get(AGENT_ID_KEY)
    return agent_id if isinstance(agent_id, str) and agent_id else None


def _notification_text(all_record_fields: dict[str, object]) -> str:
    record_type = all_record_fields.get(RECORD_TYPE_KEY)
    if record_type == USER_RECORD_TYPE:
        message = all_record_fields.get(MESSAGE_KEY)
        content = message.get(CONTENT_KEY) if isinstance(message, dict) else None
        return content if isinstance(content, str) else ""
    if record_type == ATTACHMENT_RECORD_TYPE:
        attachment = all_record_fields.get(ATTACHMENT_KEY)
        if isinstance(attachment, dict) and attachment.get(RECORD_TYPE_KEY) == QUEUED_COMMAND_ATTACHMENT_TYPE:
            prompt = attachment.get(PROMPT_KEY)
            return prompt if isinstance(prompt, str) else ""
    return ""


def _ended_task_ids(all_record_fields: dict[str, object]) -> list[str]:
    notification_text = _notification_text(all_record_fields)
    return [
        each_task_id
        for each_block in TASK_NOTIFICATION_BLOCK_PATTERN.findall(notification_text)
        for each_task_id in TASK_ID_PATTERN.findall(each_block)
    ]


def _messaged_agent_ids(all_record_fields: dict[str, object]) -> list[str]:
    if all_record_fields.get(RECORD_TYPE_KEY) != ASSISTANT_RECORD_TYPE:
        return []
    message = all_record_fields.get(MESSAGE_KEY)
    all_blocks = message.get(CONTENT_KEY) if isinstance(message, dict) else None
    if not isinstance(all_blocks, list):
        return []
    all_targets = [
        each_block[INPUT_KEY].get(SEND_MESSAGE_TARGET_KEY)
        for each_block in all_blocks
        if isinstance(each_block, dict)
        and each_block.get(BLOCK_TYPE_KEY) == TOOL_USE_BLOCK_TYPE
        and each_block.get(NAME_KEY) == SEND_MESSAGE_TOOL_NAME
        and isinstance(each_block.get(INPUT_KEY), dict)
    ]
    return [each_target for each_target in all_targets if isinstance(each_target, str)]


def _decoded_record(transcript_line: bytes) -> dict[str, object] | None:
    if not any(each_marker in transcript_line for each_marker in ALL_TRANSCRIPT_LINE_PREFILTER_MARKERS):
        return None
    try:
        decoded = json.loads(transcript_line.decode(TRANSCRIPT_ENCODING, errors=TRANSCRIPT_DECODE_ERRORS))
    except ValueError:
        return None
    if isinstance(decoded, dict) and decoded.get(IS_SIDECHAIN_KEY) is not True:
        return decoded
    return None


def _live_agent_ids(all_transcript_lines: Iterable[bytes]) -> set[str]:
    all_launched_ids: set[str] = set()
    all_live_ids: set[str] = set()
    for each_line in all_transcript_lines:
        each_record = _decoded_record(each_line)
        if each_record is None:
            continue
        launched_id = _launched_agent_id(each_record)
        if launched_id is not None:
            all_launched_ids.add(launched_id)
            all_live_ids.add(launched_id)
        all_live_ids.difference_update(_ended_task_ids(each_record))
        all_live_ids.update(each_id for each_id in _messaged_agent_ids(each_record) if each_id in all_launched_ids)
    return all_live_ids


def live_background_agent_count(transcript_path: object) -> int:
    """Count the session's background agents that have started and not reported an end.

    Args:
        transcript_path: The ``transcript_path`` of the hook payload.

    Returns:
        The number of live agents, or 0 when the transcript cannot be read.
    """
    if not isinstance(transcript_path, str) or not transcript_path:
        return 0
    try:
        with Path(transcript_path).open("rb") as transcript:
            return len(_live_agent_ids(transcript))
    except OSError:
        return 0
