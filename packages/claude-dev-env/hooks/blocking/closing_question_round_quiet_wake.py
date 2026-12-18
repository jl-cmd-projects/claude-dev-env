"""Hold a long reply in a turn that a background hand-back started while work is in progress.

A worker hands back, a task notification starts a turn, and the user should
see no text until a milestone or until something needs them::

    hand-back, 40 words of findings, footer, task #28 in_progress  -> hold
    hand-back, no reply text                                       -> allow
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
a tool result in the turn's lines carries its id and no truthy
``is_error``, as ``closing_question_round_transcript.records_with_wake_counts``
collects it. A TodoWrite or plan list call is no milestone signal. The words
counted are the reply's
white-space-separated words before its footer, as
``closing_question_round_footer.split_footer`` cuts it, or the whole reply
when it has no footer.

A quiet wake reply is a reply in such a turn that ends with no footer and has
25 words or fewer, an empty reply included. ``is_quiet_wake_reply`` names it,
and the gate asks less of it::

    hand-back, "No new runs yet.", a tool call, task #28 in_progress  -> no footer owed
    Monitor stream ended, no reply text, its job gone from the list    -> no footer owed
    hand-back, "Pull request 8801 needs your review."                  -> no question card owed
    hand-back, "Should I merge pull request 8801?"                     -> the question card is owed
    hand-back, TaskUpdate #29 status in_progress, no reply text        -> no footer owed, the work only started
    hand-back, TaskUpdate #28 status completed, no footer               -> the footer is owed, a milestone

``changes_task_state`` reads whether the turn started, finished, or moved a
task: a ``TaskCreate``, ``TodoWrite``, or desktop plan call, or a
``TaskUpdate`` call that sets a ``status``, that a tool result answered with
no error. ``closes_task`` reads whether the turn reached a milestone: a
``TaskUpdate`` call that sets ``completed`` or ``deleted`` and succeeded. A
turn such a prompt started owes no footer without one, unless a task the
last footer showed has finished, which the gate reads from the task list.
``rewrites_task_list`` reads whether the turn sent a TodoWrite or desktop plan
call that succeeded. With no snapshot of a last footer left, the gate cannot
compare the list, so such a call owes the footer.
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
from hooks_constants.tool_names import ALL_QUESTION_TOOL_NAMES
from hooks_constants.open_tasks_stop_gate_constants import (
    CCD_PLAN_TOOL_NAME,
    RECORD_TYPE_KEY,
    TASK_CREATE_TOOL_NAME,
    TASK_STATUS_KEY,
    TASK_UPDATE_TOOL_NAME,
    TODO_WRITE_TOOL_NAME,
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
    all_succeeded_call_ids: frozenset[str],
) -> bool:
    return any(
        _is_exempting_call(each_call)
        and each_call.get(TOOL_USE_BLOCK_ID_KEY) in all_succeeded_call_ids
        for each_call in _turn_calls(all_counted_records, all_wake_counts)
    )


def is_short_reply(closing_reply: str) -> bool:
    """Return True when the reply has 25 words or fewer before its footer, or in all when it has none.

    ::

        ""                                              -> True
        "No new runs yet."                              -> True
        40 words, then the In progress footer           -> False
    """
    return len(split_footer(closing_reply).body.split()) <= QUIET_WAKE_WORD_LIMIT


def is_quiet_wake_reply(closing_reply: str, all_wake_counts: list[int]) -> bool:
    """Return True for a short reply with no footer in a turn that a prompt after the last typed prompt started.

    ::

        a task notification, then "No new runs yet."           -> True
        a task notification, then no reply text                -> True
        a task notification, then a short line and the footer  -> False, the footer is checked
        a typed turn, then "No new runs yet."                   -> False
        a task notification, then 40 words                     -> False

    Args:
        closing_reply: The newest text after the last work call.
        all_wake_counts: How many prompts came before each counted record, then the total.
    """
    if not all_wake_counts[-1] or split_footer(closing_reply).footer_items is not None:
        return False
    return is_short_reply(closing_reply)


def _is_task_state_call(all_call_fields: dict[str, object]) -> bool:
    tool_name = all_call_fields.get(TOOL_NAME_KEY)
    if tool_name == TASK_UPDATE_TOOL_NAME:
        all_input_fields = all_call_fields.get(TOOL_INPUT_KEY)
        return isinstance(all_input_fields, dict) and TASK_STATUS_KEY in all_input_fields
    return tool_name in (TASK_CREATE_TOOL_NAME, TODO_WRITE_TOOL_NAME, CCD_PLAN_TOOL_NAME)


def changes_task_state(
    all_counted_records: list[dict[str, object]],
    all_wake_counts: list[int],
    all_succeeded_call_ids: frozenset[str],
) -> bool:
    """Return True when the turn started, finished, or moved a task with a call that succeeded.

    ::

        TaskUpdate #29 status in_progress, answered with no error  -> True
        TaskCreate, TodoWrite, or a desktop plan call that succeeded -> True
        TaskUpdate #29 with a new description only                 -> False
        the same call refused, errored, or with no result          -> False
        a task call before the last wake                            -> False

    Args:
        all_counted_records: The records after the last typed prompt or answered question.
        all_wake_counts: How many prompts came before each counted record, then the total.
        all_succeeded_call_ids: The ids of the calls a tool result answered with no error.
    """
    return any(
        _is_task_state_call(each_call) and each_call.get(TOOL_USE_BLOCK_ID_KEY) in all_succeeded_call_ids
        for each_call in _turn_calls(all_counted_records, all_wake_counts)
    )


def closes_task(
    all_counted_records: list[dict[str, object]],
    all_wake_counts: list[int],
    all_succeeded_call_ids: frozenset[str],
) -> bool:
    """Return True when the turn marked a task completed or deleted with a call that succeeded.

    ::

        TaskUpdate #28 status completed, answered with no error  -> True
        TaskUpdate #28 status deleted, answered with no error    -> True
        TaskUpdate #29 status in_progress                        -> False, the work only started
        TaskUpdate #28 status completed, errored or refused      -> False
        a closing call before the last wake                      -> False

    Args:
        all_counted_records: The records after the last typed prompt or answered question.
        all_wake_counts: How many prompts came before each counted record, then the total.
        all_succeeded_call_ids: The ids of the calls a tool result answered with no error.
    """
    return any(
        _is_task_closing_call(each_call) and each_call.get(TOOL_USE_BLOCK_ID_KEY) in all_succeeded_call_ids
        for each_call in _turn_calls(all_counted_records, all_wake_counts)
    )


def rewrites_task_list(
    all_counted_records: list[dict[str, object]],
    all_wake_counts: list[int],
    all_succeeded_call_ids: frozenset[str],
) -> bool:
    """Return True when the turn sent a TodoWrite or desktop plan call that succeeded.

    ::

        TodoWrite with the whole list, answered with no error  -> True
        a desktop plan call, answered with no error            -> True
        TaskUpdate #28 status completed                        -> False, closes_task reads it
        the same list call refused, errored, or with no result -> False
        a list call before the last wake                        -> False

    Such a call sends the whole list, so the call alone does not say whether
    a step finished. The gate compares the list with the last footer. With no
    snapshot of that footer left, this call is the only sign that one may have.

    Args:
        all_counted_records: The records after the last typed prompt or answered question.
        all_wake_counts: How many prompts came before each counted record, then the total.
        all_succeeded_call_ids: The ids of the calls a tool result answered with no error.
    """
    return any(
        each_call.get(TOOL_NAME_KEY) in (TODO_WRITE_TOOL_NAME, CCD_PLAN_TOOL_NAME)
        and each_call.get(TOOL_USE_BLOCK_ID_KEY) in all_succeeded_call_ids
        for each_call in _turn_calls(all_counted_records, all_wake_counts)
    )


def quiet_wake_reason(
    closing_reply: str,
    all_counted_records: list[dict[str, object]],
    all_wake_counts: list[int],
    is_work_in_progress: bool,
    all_succeeded_call_ids: frozenset[str],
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
        all_succeeded_call_ids: The ids of the calls a tool result answered
            with no error.

    Returns:
        The reason, or None.
    """
    if not all_wake_counts[-1] or not is_work_in_progress:
        return None
    if lists_items_for_user(closing_reply) or MILESTONE_LINE_PATTERN.match(closing_reply):
        return None
    if is_short_reply(closing_reply):
        return None
    word_count = len(split_footer(closing_reply).body.split())
    if _has_succeeded_exempting_call(all_counted_records, all_wake_counts, all_succeeded_call_ids):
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
