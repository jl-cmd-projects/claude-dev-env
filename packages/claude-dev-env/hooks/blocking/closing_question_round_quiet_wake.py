"""Hold a long reply in a turn that a background hand-back started while work is in progress.

A worker hands back, a task notification starts a turn, and the user should
see the In progress footer and nothing more until a milestone::

    hand-back, 40 words of findings, footer, task #28 in_progress  -> hold
    hand-back, footer alone                                        -> allow
    hand-back, 6 words, footer                                     -> allow, at most 25 words pass
    typed prompt, 40 words of findings, footer                     -> allow, the user asked
    hand-back, TaskUpdate status completed, 40 words               -> allow, a milestone
    hand-back, "Milestone: the pull request is open." first line    -> allow, a milestone
    hand-back, 40 words, a Needs you: list                         -> allow, the user must act
    hand-back, an AskUserQuestion call, 40 words                   -> allow, the user must act
    hand-back, a refused AskUserQuestion call, 40 words           -> hold
    hand-back, a TaskUpdate completed call that errored, 40 words -> hold
    hand-back, 40 words, nothing in progress                       -> allow

The turn is the counted records after the last prompt, as
``closing_question_round_transcript.records_with_wake_counts`` counts them.
Those records sit after the last typed prompt, so a prompt among them is a
hand-back, a task notification, or another harness event. A turn with no
such prompt is a typed turn, and this check passes it. The user must act when
the turn holds a question tool call that succeeded or the reply lists items
under a ``Needs you:`` heading, as
``closing_question_round_open_items.lists_items_for_user`` reads it. A
milestone is a ``TaskUpdate`` call in the turn that succeeded and sets a
task's status to ``completed`` or ``deleted``, or a reply whose first line
starts with ``Milestone:``, alone or in one bold mark. A call succeeded when
a tool result in the turn's lines carries its id and no truthy ``is_error``,
as ``closing_question_round_transcript.succeeded_call_ids`` reads it. A TodoWrite or plan list
call is no milestone signal. The words counted are the reply's
white-space-separated words before its footer, as
``closing_question_round_footer.split_footer`` cuts it, or the whole reply
when it has no footer.
"""

from __future__ import annotations

import sys
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)
blocking_directory = str(Path(__file__).resolve().parent)
if blocking_directory not in sys.path:
    sys.path.insert(0, blocking_directory)

from closing_question_round_footer import split_footer
from closing_question_round_open_items import lists_items_for_user
from closing_question_round_transcript import succeeded_call_ids
from open_tasks_transcript_records import _content_blocks, is_assistant_record

from hooks_constants.closing_question_round_gate_constants import (
    ALL_MILESTONE_TASK_STATUSES,
    MILESTONE_LINE_PATTERN,
    QUIET_WAKE_COUNT_TEMPLATE,
    QUIET_WAKE_INSTRUCTION,
    QUIET_WAKE_REASON_LEAD,
    QUIET_WAKE_WORD_LIMIT,
    REASON_PART_SEPARATOR,
    TOOL_USE_BLOCK_ID_KEY,
)
from hooks_constants.open_tasks_stop_gate_constants import (
    ALL_QUESTION_TOOL_NAMES,
    RECORD_TYPE_KEY,
    TASK_STATUS_KEY,
    TASK_UPDATE_TOOL_NAME,
    TOOL_INPUT_KEY,
    TOOL_NAME_KEY,
    TOOL_USE_BLOCK_TYPE,
)


def _turn_calls(
    all_counted_records: list[dict[str, object]], all_wake_counts: list[int]
) -> list[dict[str, object]]:
    turn_wake_count = all_wake_counts[-1]
    return [
        each_block
        for each_record, each_wake_count in zip(all_counted_records, all_wake_counts, strict=False)
        if each_wake_count == turn_wake_count and is_assistant_record(each_record)
        for each_block in _content_blocks(each_record)
        if each_block.get(RECORD_TYPE_KEY) == TOOL_USE_BLOCK_TYPE
    ]


def _is_task_closing_call(all_call_fields: dict[str, object]) -> bool:
    all_input_fields = all_call_fields.get(TOOL_INPUT_KEY)
    return (
        all_call_fields.get(TOOL_NAME_KEY) == TASK_UPDATE_TOOL_NAME
        and isinstance(all_input_fields, dict)
        and all_input_fields.get(TASK_STATUS_KEY) in ALL_MILESTONE_TASK_STATUSES
    )


def _is_exempting_call(all_call_fields: dict[str, object]) -> bool:
    return all_call_fields.get(TOOL_NAME_KEY) in ALL_QUESTION_TOOL_NAMES or _is_task_closing_call(
        all_call_fields
    )


def _has_succeeded_exempting_call(
    all_counted_records: list[dict[str, object]],
    all_wake_counts: list[int],
    all_counted_lines: list[str],
    deadline_at: float,
) -> bool:
    all_exempting_call_ids = frozenset(
        str(each_call.get(TOOL_USE_BLOCK_ID_KEY))
        for each_call in _turn_calls(all_counted_records, all_wake_counts)
        if _is_exempting_call(each_call)
    )
    return bool(succeeded_call_ids(all_counted_lines, all_exempting_call_ids, deadline_at))


def quiet_wake_reason(
    closing_reply: str,
    all_counted_records: list[dict[str, object]],
    all_wake_counts: list[int],
    is_work_in_progress: bool,
    all_counted_lines: list[str],
    deadline_at: float,
) -> str | None:
    """Return the quiet hand-back hold reason, or None when the reply may end.

    ::

        hand-back turn, 40 words before the footer, work in progress -> the reason, with the count
        a typed turn, or nothing in progress                         -> None
        a question call or a closing TaskUpdate call in the turn
            that a tool result answered with no error                -> None
        the same call refused, errored, or with no result            -> the reason
        a Needs you: list, or a first line that starts Milestone:    -> None
        25 words or fewer before the footer                          -> None

    Args:
        closing_reply: The newest text after the last work call.
        all_counted_records: The records after the last typed prompt or answered question.
        all_wake_counts: How many prompts came before each counted record, then the total.
        is_work_in_progress: Whether a task is in progress or background work runs.
        all_counted_lines: The transcript lines the counted records came from,
            read for the results of the turn's calls.
        deadline_at: The monotonic clock reading at which the result scan gives up.

    Returns:
        The reason, or None.

    Raises:
        TimeoutError: The deadline passed before the result scan ended.
    """
    if not all_wake_counts[-1] or not is_work_in_progress:
        return None
    if lists_items_for_user(closing_reply) or MILESTONE_LINE_PATTERN.match(closing_reply):
        return None
    if _has_succeeded_exempting_call(
        all_counted_records, all_wake_counts, all_counted_lines, deadline_at
    ):
        return None
    word_count = len(split_footer(closing_reply).body.split())
    if word_count <= QUIET_WAKE_WORD_LIMIT:
        return None
    return REASON_PART_SEPARATOR.join(
        [
            QUIET_WAKE_REASON_LEAD,
            QUIET_WAKE_COUNT_TEMPLATE.format(
                word_count=word_count, word_limit=QUIET_WAKE_WORD_LIMIT
            ),
            QUIET_WAKE_INSTRUCTION,
        ]
    )
