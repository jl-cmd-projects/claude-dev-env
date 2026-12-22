#!/usr/bin/env python3
"""Stop hook that ends a working reply with an In progress footer or a question card round.

The user has already read the reply when a Stop hook runs, so the gate holds no
turn. It saves a note for the next prompt for these shapes, and only in a
session it covers::

    note:  "The backoff setting is your call."      no question card after it
    allow: "I deferred the backoff setting."        the agent's own step, no item for the user
    allow: "Needs you:" then "- Approve the deploy."   the reply is the brief
    note:  "Is the cache limit right?"              a question for the user
    allow: a marker line, then an answered AskUserQuestion call
    allow: an Edit call, then "Done."               nothing in progress, no closing line owed
    note:  an Edit call, then "Done."               task #28 in_progress: the footer is owed
    allow: an Edit call, then the footer naming task #28
    allow: the footer naming #28, a typed prompt, a Bash call, "Read it."   #28 unchanged since
    note:  the first footer of the session names #28 and leaves out in-progress task #29
    allow: a later footer names only #29, whose description changed   #28 unchanged since
    note:  a later footer names #28 and leaves out #29, which started since the last footer
    note:  "Open items: none." beside task #28 in_progress
    note:  an Edit call, then any reply   a later plan list dropped in_progress "Run the rerun"
    note:  a task notification, then 40 words and the footer   task #28 in_progress
    allow: a task notification, then the footer alone
    allow: a task notification, TaskUpdate #29 in_progress, no reply text   the work only started
    note:  a task notification, TaskUpdate #28 completed, no footer   #29 in_progress, a milestone
    allow: the footer naming #28 and #29, a typed prompt, work, #29 back to pending   it only paused

The stretch is every top-level record after the last question call that
reached the user, then the payload's closing reply. The open-item scan reads
the records of the stretch after the last typed prompt. A marker line that
already stood in a record before that point is not noted again, even when a
later reply repeats it. A marker line is one that needs the user, as
``closing_question_round_open_items.user_open_lines`` reads it. A closing
reply that already lists its items under a ``Needs you:`` heading, as
``lists_items_for_user`` reads it, is the brief, so the marker check does not
note it. The closing reply is the newest text after the last work call. Each
reply's In progress footer, as ``closing_question_round_footer.split_footer``
reads it, is scanned with the status markers "pending", "blocked", "not done",
and "not run" left out, so a footer may say where work stands while a
question, a deferral, or an ask of the user in it still counts. A marker line
is a prose line ``closing_question_round_open_items`` finds in the texts: a
wording that addresses the user or a line that ends with a question mark. Work
is any tool call that is no question call and that sits in the stretch after
the last record whose final text ends with the footer, in a record with no
work call of its own. Work is in progress when the session's task list, as
``closing_question_round_tasks`` reads it, holds an ``in_progress`` task, or
the payload's ``background_tasks`` is a non-empty list, object, or string.
That task list is the one the user sees: a desktop plan item that a later list
left out while it was unfinished is carried, and the footer never has to name
it.

- A marker line saves a note with the closing round reason, unless
  background work runs. The reason quotes the last 8 marker lines at most,
  each cut to 160 characters, and counts the earlier ones. Three dots in
  backticks stand where a code span sat.
- A closing reply with no footer that ends with the old declaration ``Open
  items: none.`` beside an in-progress task saves a note.
- Work with work in progress and no footer saves a note, unless the
  newest footer of the session still shows the work, as
  ``is_footer_still_current`` reads it: no task in progress started or
  changed its id, subject, or description, no shown task finished, and the
  background job set is the same. A shown task that went back to pending only
  paused and owes no footer. The user saw that footer, so it is not sent again, after a typed
  prompt too. The reason names only the tasks that started or changed.
- A footer that leaves out a task in progress that started or changed since
  the footer before it saves a note, as ``unshown_tasks`` reads it and
  ``closing_question_round_footer.left_out_tasks`` matches the tasks. The
  first footer of the session, or one with no kept snapshot before it, must
  name every task in progress. A footer the gate cannot tie to a snapshot of
  its own is checked against the snapshot of the newest transcript footer.
- Each footer the user saw is kept as a snapshot line in the temporary
  folder: the digest of each task the user has seen as it stands, and the
  job ids. A snapshot line an older gate wrote is skipped, so its footer is
  read by its lines and must name every task. A file over the read limit is
  read as no snapshot.
- In a turn the footer check covers (work, a footer, or the old declaration),
  a carried ``in_progress`` task saves a note in place of that check, with
  a reason that names each one and tells the agent to put it back on the
  list when it is still open, or to list it once as completed and then send
  the list again without it. A carried ``pending`` task gets no note.
- Nothing in progress and no background work: the reply owes no closing line.
- A turn that a prompt after the last typed prompt started, such as a task
  notification, a helper hand-back, or a scheduled wake, owes no footer
  unless a ``TaskUpdate`` call in it that succeeded marked a task completed
  or deleted, as ``closing_question_round_quiet_wake.closes_task`` reads it,
  or a task the last footer showed has finished, whichever tool tracks it.
  With no snapshot of a last footer left, a TodoWrite or desktop plan call
  in the turn that succeeded owes the footer, as
  ``closing_question_round_quiet_wake.rewrites_task_list`` reads it.
  Work that only started, still runs, or changed where it stands does not
  get such a turn a note, whether its reply has a footer or none. The carried task
  check and the ``Open items: none.`` check still run in it.
- When no footer reason holds, a turn that a prompt after the last typed
  prompt started, such as a task notification, saves a note while work is
  in progress and the reply has more than 25 words before its footer, as
  ``closing_question_round_quiet_wake.quiet_wake_reason`` reads it. A
  question call or a closing ``TaskUpdate`` call in that turn that a tool
  result answered with no error, a ``Needs you:`` list, or a first line that
  starts with ``Milestone:`` passes it. The footer check and this check
  share one read of the session's tasks.
- A quiet wake reply, as ``closing_question_round_quiet_wake.is_quiet_wake_reply``
  names it, is noted for open-item lines only when a line its turn wrote ends
  with a question mark, and a carried task gets it no note when no task
  call in its turn changed a task, as ``changes_task_state`` reads it.

The gate leaves a stop alone, with exit code 0 and no output, when:

- the payload cannot be read, or it carries a non-empty ``agent_id`` (a
  subagent) or a ``conversation_id`` (Cursor);
- ``CLAUDE_CODE_SESSION_ATTENDED`` is ``0`` (a headless run);
- the session turned the gate off: a prompt that held ``--nocards`` set the
  session's flag, and a later prompt with it clears the flag again, as
  ``session/closing_question_gate_bypass.py`` describes;
- the transcript is missing or cannot be read;
- no person started the session. A record that carries ``turnOrigin`` equal to
  ``human`` and starts a turn, as ``claude_prompt_text`` reads it, is a prompt
  a person typed. When no record carries a ``turnOrigin`` key, any record that
  starts a turn counts when ``CLAUDE_CODE_SESSION_ATTENDED`` is ``1``;
- the transcript holds two records of this gate's reasons since the later of
  the last typed prompt and the last question call that reached the user. Such
  a record is a ``user`` record whose text starts with "Stop hook feedback" and
  has a line that starts with the first sentence of any of its reasons, after
  the bracketed hook command;
- the payload is over 16 MiB, which the gate does not parse;
- 7 seconds pass on a monotonic clock, checked before each transcript line
  read, and before each text, paragraph, line, and marker scan window;
- 8 seconds pass, counted from the start of the stdin read. The check runs in
  a child process, which is killed then, and a watchdog thread ends a stdin
  read that never finishes at 8.5 seconds;
- the child exits with a code other than 0;
- stdin, stdout, or stderr is closed;
- stdout or stderr cannot be written, or the write has not finished 1
  second after it starts;
- any step raises.

A transcript line over 16 MiB or a text over 2 MiB is skipped. The gate does
not read ``stop_hook_active``. The closing round reason tells the agent to
read the task list, its notes, and the live state of each item, to write one
short chat brief, and to send each item as its own ``AskUserQuestion`` question. Each footer reason
lists the tasks that started or changed with their key words and asks for a
footer in plain words for the user that names only those. Each reason is saved
for the next prompt through ``defer_stop_finding``, and the gate prints nothing
and exits 0.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from collections.abc import Sequence
from typing import NamedTuple

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)
blocking_directory = str(Path(__file__).resolve().parent)
if blocking_directory not in sys.path:
    sys.path.insert(0, blocking_directory)

from closing_question_gate_flag import is_bypass_on
from closing_question_round_footer import footer_reason, left_out_tasks, split_footer
from closing_question_round_lines import before_deadline, is_within_scan_cap, transcript_lines
from closing_question_round_open_items import (
    declares_no_open_items,
    lists_items_for_user,
    user_open_lines,
    without_needs_you_list,
)
from closing_question_round_quiet_wake import (
    changes_task_state,
    closes_task,
    is_quiet_wake_reply,
    quiet_wake_reason,
    rewrites_task_list,
)
from closing_question_round_tasks import SessionTasks, carried_tasks_reason, session_tasks
from closing_question_round_transcript import (
    _message_id,
    block_texts,
    first_reply_record_after,
    has_work_call,
    is_same_reply,
    joined_reply_parts,
    last_typed_prompt_position,
    reply_lines,
    last_written_reply,
    payload_closing_texts,
    records_with_wake_counts,
    stretch_start,
    top_level_records,
)
from open_tasks_transcript import TaskItem
from open_tasks_transcript_records import _content_blocks, is_assistant_record

from hooks_constants.closing_question_round_gate_constants import (
    ALL_REASON_LEADS,
    BACKGROUND_TASKS_KEY,
    CLIPPED_LINE_END,
    CLOSING_ROUND_INSTRUCTION,
    CLOSING_ROUND_REASON_LEAD,
    CODE_SPAN_SHOWN_TEXT,
    DECISION_PROCESS_FLAG,
    HOOK_COMMAND_LABEL_END_PATTERN,
    HOOK_COMMAND_LABEL_START,
    FOOTER_GAP_REASON_LEAD,
    FOOTER_MISSING_REASON_LEAD,
    FOOTER_CHANGED_REASON_LEAD,
    HEADLESS_SESSION_ATTENDED_TEXT,
    IN_PROGRESS_TASKS_REASON_LEAD,
    MAXIMUM_HOLD_COUNT,
    MAXIMUM_PAYLOAD_BYTES,
    MAXIMUM_QUOTED_LINE_COUNT,
    MAXIMUM_QUOTED_LINE_LENGTH,
    OPEN_ITEM_LINES_LABEL,
    OUTPUT_WATCHDOG_SECONDS,
    QUOTED_LINE_TEMPLATE,
    REASON_PART_SEPARATOR,
    SCANNED_PARAGRAPH_SEPARATOR,
    FOOTER_HEADING_PATTERN,
    FOOTER_ITEM_LINE_PATTERN,
    FOOTER_STATUS_MARKER_PATTERN,
    FOOTER_STATUS_STAND_IN,
    REMAINING_LINES_TEMPLATE,
    SESSION_ATTENDED_ENVIRONMENT_VARIABLE,
    STDIN_WATCHDOG_SECONDS,
    ALL_BACKGROUND_JOB_ID_KEYS,
    FOOTER_JOBS_DIGEST_LENGTH,
    FOOTER_JOBS_FILE_MODE,
    FOOTER_JOBS_TEMP_SUFFIX,
    FOOTER_SNAPSHOT_KEPT_COUNT,
    FOOTER_SNAPSHOT_LINE_SEPARATOR,
    ALL_LEGACY_FOOTER_SNAPSHOT_PART_COUNTS,
    FOOTER_ENDED_LINE_TEMPLATE,
    FOOTER_ENDED_UNNAMED_LINE,
    FOOTER_GAP_LABEL,
    FOOTER_SNAPSHOT_PART_COUNT,
    FOOTER_TASKS_LABEL,
    SHOWN_TASKS_PREFIX,
    SHOWN_TASKS_SEPARATOR,
    TASK_IDENTITY_KEY_LENGTH,
    TASK_KEY_LENGTH,
    NO_REPLY_KEY,
    FOOTER_SNAPSHOT_PENDING_MARK,
    FOOTER_SNAPSHOT_SENT_MARK,
    FOOTER_SNAPSHOT_SEPARATOR,
    FOOTER_JOBS_FILE_TEMPLATE,
    FOOTER_JOBS_READ_LIMIT,
    FOOTER_JOBS_TEXT_ENCODING,
    NO_FOLLOW_FLAG,
    FOOTER_JOBS_KEY_TEMPLATE,
    LAST_ASSISTANT_MESSAGE_KEY,
    LOWER_CASE_FOOTER_HEADING,
    FOOTER_JOBS_MARKER_NAME,
    SESSION_ID_KEY,
    STOP_DEADLINE_SECONDS,
    SUBAGENT_ID_KEY,
    WATCHDOG_GRACE_SECONDS,
)
from hooks_constants.final_reply_gate_constants import QUESTION_MARK, TRAILING_MARKUP_CHARACTERS
from hooks_constants.hook_block_logger import log_hook_block
from hooks_constants.session_file_id import session_file_id
from hooks_constants.setup_project_paths_constants import UTF8_BYTE_ORDER_MARK
from hooks_constants.open_tasks_stop_gate_constants import (
    ALLOW_EXIT_CODE,
    CONTENT_KEY,
    CURSOR_CONVERSATION_ID_KEY,
    HOOK_EVENT_NAME,
    MESSAGE_KEY,
    RECORD_TYPE_KEY,
    STOP_HOOK_FEEDBACK_PREFIX,
    TOOL_USE_BLOCK_TYPE,
    TRANSCRIPT_PATH_KEY,
    USER_RECORD_TYPE,
    WORD_SEPARATOR,
)
from hooks_constants.stop_hook_note import defer_stop_finding
from hooks_constants.user_step_wording_constants import CODE_SPAN_STAND_IN, LINE_BREAK


def is_exempt_stop(all_hook_input_fields: dict[str, object]) -> bool:
    """Return True for a subagent, a Cursor stop, or a headless run."""
    if all_hook_input_fields.get(SUBAGENT_ID_KEY) or all_hook_input_fields.get(
        CURSOR_CONVERSATION_ID_KEY
    ):
        return True
    return os.environ.get(SESSION_ATTENDED_ENVIRONMENT_VARIABLE) == HEADLESS_SESSION_ATTENDED_TEXT


def has_background_work(all_hook_input_fields: dict[str, object]) -> bool:
    """Return True when the payload's ``background_tasks`` is a non-empty list, object, or string."""
    return background_job_count(all_hook_input_fields) > 0


def background_job_count(all_hook_input_fields: dict[str, object]) -> int:
    """Return how many pieces of background work the payload's ``background_tasks`` names.

    ::

        [{"id": "a"}, {"id": "b"}]   -> 2
        {"a": {...}}                 -> 1
        "ledger"                     -> 1
        missing, empty, or a number  -> 0
    """
    all_background_tasks = all_hook_input_fields.get(BACKGROUND_TASKS_KEY)
    if isinstance(all_background_tasks, (list, dict)):
        return len(all_background_tasks)
    return int(isinstance(all_background_tasks, str) and bool(all_background_tasks))


def _record_text(all_record_fields: dict[str, object]) -> str:
    message_body = all_record_fields.get(MESSAGE_KEY)
    content_value = message_body.get(CONTENT_KEY) if isinstance(message_body, dict) else None
    if isinstance(content_value, str):
        return content_value
    return WORD_SEPARATOR.join(block_texts(all_record_fields))


def _is_own_hold(all_record_fields: dict[str, object]) -> bool:
    if all_record_fields.get(RECORD_TYPE_KEY) != USER_RECORD_TYPE:
        return False
    feedback_text = _record_text(all_record_fields).lstrip()
    if not feedback_text.startswith(STOP_HOOK_FEEDBACK_PREFIX):
        return False
    all_reason_starts = (
        each_start
        for each_line in feedback_text.removeprefix(STOP_HOOK_FEEDBACK_PREFIX).lstrip(":").splitlines()
        for each_start in _reason_line_starts(each_line.strip())
    )
    return any(
        each_reason_start.startswith(each_lead)
        for each_reason_start in all_reason_starts
        for each_lead in ALL_REASON_LEADS
    )


def _reason_line_starts(reason_line: str) -> list[str]:
    if not reason_line.startswith(HOOK_COMMAND_LABEL_START):
        return [reason_line]
    return [
        reason_line[each_label_end.end() :] for each_label_end in HOOK_COMMAND_LABEL_END_PATTERN.finditer(reason_line)
    ]


def prior_hold_count(all_counted_records: list[dict[str, object]]) -> int:
    """Return how many of this gate's reasons the records carry as Stop hook feedback.

    A hold is a ``user`` record whose text starts with "Stop hook feedback" and
    has a line that starts with the first sentence of one of this gate's
    reasons, after the bracketed hook command the host puts before it, however
    long that command is and whatever ``]:`` it holds. A line that quotes the
    sentence further in, such as a worker's report, is no hold.
    """
    return sum(_is_own_hold(each_record) for each_record in all_counted_records)


def _quoted_line(open_line: str) -> str:
    shown_line = open_line.replace(CODE_SPAN_STAND_IN, CODE_SPAN_SHOWN_TEXT)
    if len(shown_line) > MAXIMUM_QUOTED_LINE_LENGTH:
        kept_length = MAXIMUM_QUOTED_LINE_LENGTH - len(CLIPPED_LINE_END)
        shown_line = shown_line[:kept_length] + CLIPPED_LINE_END
    return QUOTED_LINE_TEMPLATE.format(line=shown_line)


def closing_round_reason(all_open_item_lines: list[str]) -> str:
    """Return the hold reason: the fixed first sentence, the quoted lines, and the instruction.

    The last 8 lines at most are quoted, each cut to 160 characters, because
    the newest lines are the ones most likely to still stand. A count of the
    earlier lines follows them when there are more.
    """
    all_quoted_lines = [
        _quoted_line(each_line) for each_line in all_open_item_lines[-MAXIMUM_QUOTED_LINE_COUNT:]
    ]
    remaining_count = len(all_open_item_lines) - len(all_quoted_lines)
    all_remaining_notes = (
        [REMAINING_LINES_TEMPLATE.format(remaining_count=remaining_count)]
        if remaining_count
        else []
    )
    return REASON_PART_SEPARATOR.join(
        [
            CLOSING_ROUND_REASON_LEAD,
            OPEN_ITEM_LINES_LABEL,
            *all_quoted_lines,
            *all_remaining_notes,
            CLOSING_ROUND_INSTRUCTION,
        ]
    )


class FooterSeen(NamedTuple):
    """One footer the user saw, and where it sits among the session's footers.

    Attributes:
        lines: The footer's items.
        occurrence: How many replies in the session end with a footer, up to and including this one.
    """

    lines: tuple[str, ...]
    occurrence: int


class CoveredSession(NamedTuple):
    """The parts of a session the gate reads.

    Attributes:
        all_payload_texts: The closing reply texts the payload adds.
        all_stretch_records: The top-level records after the last question call that reached the user.
        all_counted_records: The stretch records after the last typed prompt, where holds count.
        all_session_records: Every top-level record of the session, in order.
        all_footer_messages: Each reply of the session that ends with the footer, as its
            position in ``all_session_records`` and its text, oldest first.
        all_lines: The transcript's lines.
        written_reply: The reply the transcript ends with, or None when a prompt or work comes after it.
        all_wake_counts: How many prompts came before each counted record, then the total.
        all_earlier_records: The top-level records before the counted ones, which the user already saw.
        all_succeeded_call_ids: The ids of the counted calls a tool result answered with no error.
    """

    all_payload_texts: list[str]
    all_stretch_records: list[dict[str, object]]
    all_counted_records: list[dict[str, object]]
    all_session_records: list[dict[str, object]]
    all_footer_messages: list[tuple[int, str]]
    all_lines: list[str]
    written_reply: str | None
    all_wake_counts: list[int]
    all_earlier_records: list[dict[str, object]]
    all_succeeded_call_ids: frozenset[str]


def _assistant_messages(all_records: list[dict[str, object]]) -> list[tuple[int, str, bool]]:
    return [
        (each_position, joined_reply_parts(all_parts), has_tool_call)
        for each_position, all_parts, has_tool_call in _assistant_message_parts(all_records)
    ]


def _assistant_message_parts(all_records: list[dict[str, object]]) -> list[tuple[int, list[str], bool]]:
    all_parts_by_message: dict[object, list[str]] = {}
    last_text_positions: dict[object, int] = {}
    all_tool_message_keys: set[object] = set()
    for each_position, each_record in enumerate(all_records):
        message_id = _message_id(each_record)
        message_key = each_position if message_id is None else message_id
        if _has_tool_call(each_record):
            all_tool_message_keys.add(message_key)
        all_record_texts = block_texts(each_record) if is_assistant_record(each_record) else []
        if not all_record_texts:
            continue
        all_parts_by_message.setdefault(message_key, []).extend(all_record_texts)
        last_text_positions[message_key] = each_position
    return sorted(
        (
            (last_text_positions[each_key], all_parts, each_key in all_tool_message_keys)
            for each_key, all_parts in all_parts_by_message.items()
        ),
        key=lambda each_message: each_message[0],
    )


def _footer_messages(all_records: list[dict[str, object]], deadline_at: float) -> list[tuple[int, str]]:
    all_footer_messages: list[tuple[int, str]] = []
    for each_position, each_message_parts, each_has_tool_call in before_deadline(
        _assistant_message_parts(all_records), deadline_at
    ):
        if each_has_tool_call or not any(LOWER_CASE_FOOTER_HEADING in each_part.lower() for each_part in each_message_parts):
            continue
        message_text = joined_reply_parts(each_message_parts)
        if split_footer(message_text).footer_items is not None:
            all_footer_messages.append((each_position, message_text))
    return all_footer_messages


def _footer_positions(all_records: list[dict[str, object]], deadline_at: float) -> list[int]:
    return [each_position for each_position, _ in _footer_messages(all_records, deadline_at)]


def _has_tool_call(all_record_fields: dict[str, object]) -> bool:
    return any(
        each_block.get(RECORD_TYPE_KEY) == TOOL_USE_BLOCK_TYPE for each_block in _content_blocks(all_record_fields)
    )


def _job_identity(job_entry: object) -> str:
    all_named_ids = (
        [job_entry.get(each_key) for each_key in ALL_BACKGROUND_JOB_ID_KEYS] if isinstance(job_entry, dict) else []
    )
    return next(
        (each_id for each_id in all_named_ids if isinstance(each_id, str)),
        json.dumps(job_entry, sort_keys=True, default=str),
    )


def _job_identities(all_background_tasks: object) -> list[str]:
    if isinstance(all_background_tasks, dict):
        return [str(each_name) for each_name in all_background_tasks]
    if isinstance(all_background_tasks, list):
        return [_job_identity(each_entry) for each_entry in all_background_tasks]
    if isinstance(all_background_tasks, str) and all_background_tasks:
        return [all_background_tasks]
    return []


class FooterSnapshot(NamedTuple):
    """What the gate keeps about one footer the user saw.

    ::

        footer "I'm fixing the list reader." sent while #28 and #29 ran and job a ran
            -> FooterSnapshot(key of that footer, key of job a, {key of #28})

    #29 is not in the shown set because the footer did not name it and no
    earlier footer showed it as it stands.

    Attributes:
        footer_key: Names the footer's lines and its place among the session's footers.
        jobs_key: Names the background jobs that ran when it went out.
        all_shown_task_keys: The ``task_key`` of each task in progress the user
            had seen as it stood once this footer went out: the ones it named,
            and the ones an earlier footer showed that have not changed since.
        is_pending: Whether the footer came from the payload before the
            transcript held it, so a later stop that carries it again
            writes over this snapshot.
        line_count: How many lines the transcript held when a pending footer
            was kept, so the reply written next is its own.
        reply_key: Names the whole reply a pending footer came in, so only
            that reply, written next, keeps this snapshot.
    """

    footer_key: str
    jobs_key: str
    all_shown_task_keys: frozenset[str]
    is_pending: bool = False
    line_count: int = 0
    reply_key: str = NO_REPLY_KEY


def _short_digest(all_parts: Sequence[object]) -> str:
    digest = hashlib.sha256(json.dumps(list(all_parts)).encode()).hexdigest()
    return FOOTER_JOBS_KEY_TEMPLATE.format(digest=digest[:FOOTER_JOBS_DIGEST_LENGTH])


def footer_key(footer: FooterSeen) -> str:
    """Return a short key that names one footer occurrence in the session.

    ::

        footer F, the first footer of the session    -> "footer-jobs-<digest>"
        the same words as the session's second footer -> another key
    """
    return _short_digest([list(footer.lines), footer.occurrence])


def task_key(task_item: TaskItem, twin_index: int = 0) -> str:
    """Return a short key that names a task as it stands: which task it is, then its subject and description.

    ::

        #28 "Fix list reader", "Tests fail"       -> one key
        #28 "Fix list reader", "Review notes"     -> another key, the same first half
        #29 "Fix list reader", "Tests fail"       -> another key, another task
        plan step 1 "Fix list reader", then step 2 after a step added above -> one key
        two plan steps "Fix list reader", twin index 0 and 1 -> two keys

    The first half names which task it is, so a task that finished with new
    words is still found by its old key. A plan step or a TodoWrite entry
    with no id has its list place as its id, and that place moves when a step
    is added or removed above it, so such a task is named by its subject and
    its twin index instead.

    Args:
        task_item: The task to name.
        twin_index: For a task with no id of its own, how many tasks above it
            in the user's list share its subject. Zero by default.

    Returns:
        The key: ``TASK_IDENTITY_KEY_LENGTH`` characters for which task, then the rest for its words.
    """
    all_identity_parts: list[object] = (
        [task_item.subject, twin_index] if task_item.is_position_id else [task_item.item_id]
    )
    identity_digest = hashlib.sha256(json.dumps(all_identity_parts).encode()).hexdigest()
    words_digest = hashlib.sha256(
        json.dumps([*all_identity_parts, task_item.subject, task_item.description]).encode()
    ).hexdigest()
    return identity_digest[:TASK_IDENTITY_KEY_LENGTH] + words_digest[: TASK_KEY_LENGTH - TASK_IDENTITY_KEY_LENGTH]


def _keyed_tasks(all_chosen: Sequence[TaskItem], all_listed: Sequence[TaskItem]) -> list[tuple[TaskItem, str]]:
    twin_index_by_task: dict[TaskItem, int] = {}
    count_by_subject: dict[str, int] = {}
    for each_item in all_listed:
        if each_item.is_position_id:
            twin_index_by_task.setdefault(each_item, count_by_subject.get(each_item.subject, 0))
            count_by_subject[each_item.subject] = count_by_subject.get(each_item.subject, 0) + 1
    return [(each_task, task_key(each_task, twin_index_by_task.get(each_task, 0))) for each_task in all_chosen]


def _task_identity_key(shown_task_key: str) -> str:
    return shown_task_key[:TASK_IDENTITY_KEY_LENGTH]


def _in_progress_keys(all_tasks: SessionTasks) -> set[str]:
    return {each_key for _, each_key in _keyed_tasks(all_tasks.in_progress, all_tasks.listed)}


def jobs_key(all_hook_input_fields: dict[str, object]) -> str:
    """Return a short key that names the payload's background jobs in any order.

    ::

        [{"id": "b"}, {"id": "a", "status": "running"}]   -> the key of a and b
        [{"id": "a"}, {"id": "b"}]                        -> the same key
        ["ab", "c"] and ["a", "bc"]                       -> two keys
        "ledger" and {"ledger": {}}                       -> one key
    """
    return _short_digest(sorted(_job_identities(all_hook_input_fields.get(BACKGROUND_TASKS_KEY))))


def shown_task_keys(
    all_footer_lines: Sequence[str], all_tasks: SessionTasks, all_shown_before: frozenset[str] | None
) -> frozenset[str]:
    """Return the tasks in progress the user has seen as they stand once this footer goes out.

    ::

        shown before {#28}, footer names #29, both in progress       -> {#28, #29}
        shown before {#28}, #28's description changed, footer names #29 -> {#29}
        nothing shown before, footer names #28 of #28 and #29         -> {#28}

    Args:
        all_footer_lines: The footer's items.
        all_tasks: The session's tasks.
        all_shown_before: The shown set of the footer the user saw before this one, or None.

    Returns:
        The ``task_key`` of each shown task.
    """
    all_current_keys = _in_progress_keys(all_tasks)
    all_left_out_keys = {
        each_key
        for _, each_key in _keyed_tasks(
            left_out_tasks(all_footer_lines, all_tasks.in_progress, all_tasks.still_open), all_tasks.listed
        )
    }
    return frozenset(((all_shown_before or frozenset()) & all_current_keys) | (all_current_keys - all_left_out_keys))


def unshown_tasks(all_tasks: SessionTasks, shown_snapshot: FooterSnapshot | None) -> tuple[TaskItem, ...]:
    """Return each task in progress that started or changed since the footer the snapshot keeps.

    ::

        snapshot shows #28, #28 and #29 in progress     -> (#29,)
        snapshot shows #28, #28's description changed   -> (#28,)
        no snapshot                                     -> every task in progress
    """
    if shown_snapshot is None:
        return all_tasks.in_progress
    return tuple(
        each_task
        for each_task, each_key in _keyed_tasks(all_tasks.in_progress, all_tasks.listed)
        if each_key not in shown_snapshot.all_shown_task_keys
    )


def _renamed_step_count(all_tasks: SessionTasks, shown_snapshot: FooterSnapshot) -> int:
    all_shown_identities = {_task_identity_key(each_key) for each_key in shown_snapshot.all_shown_task_keys}
    return sum(
        each_task.is_position_id and _task_identity_key(each_key) not in all_shown_identities
        for each_task, each_key in _keyed_tasks(all_tasks.in_progress, all_tasks.listed)
    )


def _ended_task_lines(all_tasks: SessionTasks, shown_snapshot: FooterSnapshot | None) -> list[str]:
    if shown_snapshot is None:
        return []
    all_in_progress_keys = _in_progress_keys(all_tasks)
    all_in_progress_identities = {_task_identity_key(each_key) for each_key in all_in_progress_keys}
    all_ended_identities = {
        _task_identity_key(each_key) for each_key in shown_snapshot.all_shown_task_keys - all_in_progress_keys
    } - all_in_progress_identities
    all_ended_tasks = [
        (each_task, _task_identity_key(each_key))
        for each_task, each_key in _keyed_tasks(all_tasks.listed, all_tasks.listed)
        if _task_identity_key(each_key) in all_ended_identities
    ]
    all_named_identities = {each_identity for _, each_identity in all_ended_tasks}
    all_ended_lines = [
        FOOTER_ENDED_LINE_TEMPLATE.format(subject=each_task.subject) for each_task, _ in all_ended_tasks
    ]
    if len(all_ended_identities - all_named_identities) > _renamed_step_count(all_tasks, shown_snapshot):
        all_ended_lines.append(FOOTER_ENDED_UNNAMED_LINE)
    return all_ended_lines


def _snapshot_path(all_hook_input_fields: dict[str, object]) -> Path | None:
    session_id = all_hook_input_fields.get(SESSION_ID_KEY)
    if not isinstance(session_id, str) or not session_id:
        return None
    file_name = FOOTER_JOBS_FILE_TEMPLATE.format(marker=FOOTER_JOBS_MARKER_NAME, session=session_file_id(session_id))
    return Path(tempfile.gettempdir()) / file_name


def _snapshot_line(snapshot: FooterSnapshot) -> str:
    pending_mark = FOOTER_SNAPSHOT_PENDING_MARK if snapshot.is_pending else FOOTER_SNAPSHOT_SENT_MARK
    return FOOTER_SNAPSHOT_SEPARATOR.join(
        [
            snapshot.footer_key,
            snapshot.jobs_key,
            pending_mark,
            str(snapshot.line_count),
            snapshot.reply_key,
            SHOWN_TASKS_PREFIX + SHOWN_TASKS_SEPARATOR.join(sorted(snapshot.all_shown_task_keys)),
        ]
    )


def record_footer_jobs(
    all_hook_input_fields: dict[str, object],
    footer: FooterSeen,
    all_tasks: SessionTasks,
    all_shown_before: frozenset[str] | None = None,
    all_kept_snapshots: tuple[FooterSnapshot, ...] | None = None,
    is_pending: bool = False,
    line_count: int = 0,
    closing_reply: str = "",
) -> FooterSnapshot:
    """Keep this footer, the tasks it showed, and its jobs as the session's snapshot of that footer.

    ::

        footer F with job a, then F with jobs a and b   -> the snapshot of F is F with a and b
        footer F, then footer G                         -> both kept, G first
        payload with no session id                      -> nothing kept, the snapshot returned
        the snapshot name is a symlink                  -> the new file takes the name, the target untouched

    The snapshot sits in the shared temp folder, so it is written to a new
    file created with mode 0600 that no other file can stand behind, and
    then moved onto the snapshot name. A move takes the name, link or not,
    and never follows a link, on Windows too. The file keeps the newest
    three footers, so a footer read from the payload before the transcript
    holds it leaves the snapshot of the footer the transcript shows. A
    caller that already read the kept snapshots passes them, so the file
    is read once. A footer read only from the payload is kept as pending,
    with how many lines the transcript held then and a digest of the whole
    reply it came in.

    Args:
        all_hook_input_fields: The Stop payload, read for ``session_id`` and ``background_tasks``.
        footer: The footer that went out.
        all_tasks: The session's tasks.
        all_shown_before: The shown set of the footer the user saw before this one, or None.
        all_kept_snapshots: The kept snapshots when the caller already read them.
        is_pending: Whether the footer came from the payload alone.
        line_count: How many lines the transcript held, kept for a pending footer.
        closing_reply: The whole reply a pending footer came in.

    Returns:
        The snapshot, whether or not the file could be written.
    """
    snapshot = FooterSnapshot(
        footer_key(footer),
        jobs_key(all_hook_input_fields),
        shown_task_keys(footer.lines, all_tasks, all_shown_before),
        is_pending,
        line_count if is_pending else 0,
        reply_key(closing_reply) if is_pending else NO_REPLY_KEY,
    )
    _keep_snapshot(all_hook_input_fields, snapshot, all_kept_snapshots)
    return snapshot


def _keep_snapshot(
    all_hook_input_fields: dict[str, object],
    snapshot: FooterSnapshot,
    all_kept_snapshots: tuple[FooterSnapshot, ...] | None,
) -> None:
    snapshot_path = _snapshot_path(all_hook_input_fields)
    if snapshot_path is None:
        return
    all_other_snapshots = [
        each_snapshot
        for each_snapshot in (
            kept_footer_snapshots(all_hook_input_fields) if all_kept_snapshots is None else all_kept_snapshots
        )
        if each_snapshot.footer_key != snapshot.footer_key
    ]
    all_written_snapshots = [snapshot, *all_other_snapshots][:FOOTER_SNAPSHOT_KEPT_COUNT]
    _write_snapshot_file(snapshot_path, FOOTER_SNAPSHOT_LINE_SEPARATOR.join(_snapshot_line(each) for each in all_written_snapshots))


def _with_unplaced_footer_shown(
    all_hook_input_fields: dict[str, object],
    all_footer_items: tuple[str, ...],
    newest_snapshot: FooterSnapshot | None,
    all_kept_snapshots: tuple[FooterSnapshot, ...],
) -> tuple[FooterSnapshot | None, SessionTasks | None]:
    if newest_snapshot is None:
        return None, None
    all_tasks = session_tasks(all_hook_input_fields)
    widened_snapshot = newest_snapshot._replace(
        all_shown_task_keys=shown_task_keys(all_footer_items, all_tasks, newest_snapshot.all_shown_task_keys)
    )
    if widened_snapshot != newest_snapshot:
        _keep_snapshot(all_hook_input_fields, widened_snapshot, all_kept_snapshots)
    return widened_snapshot, all_tasks


def _write_snapshot_file(snapshot_path: Path, snapshot_text: str) -> None:
    try:
        file_descriptor, temporary_name = tempfile.mkstemp(
            prefix=snapshot_path.name, suffix=FOOTER_JOBS_TEMP_SUFFIX, dir=snapshot_path.parent
        )
    except OSError:
        return
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(
            file_descriptor, "w", encoding=FOOTER_JOBS_TEXT_ENCODING, newline=FOOTER_SNAPSHOT_LINE_SEPARATOR
        ) as snapshot_file:
            snapshot_file.write(snapshot_text)
        os.chmod(temporary_path, FOOTER_JOBS_FILE_MODE)
        os.replace(temporary_path, snapshot_path)
    except OSError:
        temporary_path.unlink(missing_ok=True)


def kept_footer_snapshot(
    all_kept_snapshots: tuple[FooterSnapshot, ...], footer: FooterSeen | None
) -> FooterSnapshot | None:
    """Return the kept snapshot of this footer, or None when none names it.

    ::

        footer F, a snapshot of F and one of G kept      -> the snapshot of F
        footer F, only a snapshot of G kept              -> None
        no footer                                         -> None
    """
    if footer is None:
        return None
    wanted_key = footer_key(footer)
    return next(
        (each_snapshot for each_snapshot in all_kept_snapshots if each_snapshot.footer_key == wanted_key),
        None,
    )


def kept_footer_snapshots(all_hook_input_fields: dict[str, object]) -> tuple[FooterSnapshot, ...]:
    """Return the session's kept footer snapshots, newest first, or none when none can be read.

    ::

        snapshots written by ``record_footer_jobs``      -> those snapshots
        the same lines ended by \r\n                       -> those snapshots
        a line an older gate wrote, with 7 or 8 parts    -> left out, the others kept
        no snapshot, a symlink, or a damaged file       -> ()
        a file longer than the 64 KiB read limit        -> (), its last line would be cut

    The read checks that the name holds a regular file, not a link, and that
    the file it opened is that same file, so a link is refused on Windows
    too, where no open flag refuses one. A line an older gate wrote keys its
    footer by the stretch and holds no task keys, so no footer matches it
    and that footer counts as one the gate kept nothing about.
    """
    snapshot_path = _snapshot_path(all_hook_input_fields)
    if snapshot_path is None:
        return ()
    try:
        name_status = os.lstat(snapshot_path)
        if not stat.S_ISREG(name_status.st_mode):
            return ()
        file_descriptor = os.open(snapshot_path, os.O_RDONLY | NO_FOLLOW_FLAG)
    except OSError:
        return ()
    with os.fdopen(file_descriptor, "rb") as snapshot_file:
        if not os.path.samestat(name_status, os.fstat(snapshot_file.fileno())):
            return ()
        kept_bytes = snapshot_file.read(FOOTER_JOBS_READ_LIMIT + 1)
    if len(kept_bytes) > FOOTER_JOBS_READ_LIMIT:
        return ()
    kept_text = kept_bytes.decode(FOOTER_JOBS_TEXT_ENCODING, errors="replace")
    all_current_lines = [
        each_line
        for each_line in kept_text.splitlines()
        if len(each_line.split(FOOTER_SNAPSHOT_SEPARATOR)) not in ALL_LEGACY_FOOTER_SNAPSHOT_PART_COUNTS
    ]
    all_snapshots = [_parsed_snapshot(each_line) for each_line in all_current_lines]
    if None in all_snapshots:
        return ()
    return tuple(each_snapshot for each_snapshot in all_snapshots if each_snapshot is not None)


def _parsed_snapshot(snapshot_line: str) -> FooterSnapshot | None:
    all_parts = snapshot_line.split(FOOTER_SNAPSHOT_SEPARATOR)
    if len(all_parts) != FOOTER_SNAPSHOT_PART_COUNT:
        return None
    footer_key_text, jobs_key_text, pending_mark, line_count_text, reply_key_text, shown_text = all_parts
    if (
        pending_mark not in (FOOTER_SNAPSHOT_PENDING_MARK, FOOTER_SNAPSHOT_SENT_MARK)
        or not line_count_text.isdigit()
        or not shown_text.startswith(SHOWN_TASKS_PREFIX)
    ):
        return None
    all_shown_keys = frozenset(
        each_key for each_key in shown_text.removeprefix(SHOWN_TASKS_PREFIX).split(SHOWN_TASKS_SEPARATOR) if each_key
    )
    return FooterSnapshot(
        footer_key_text,
        jobs_key_text,
        all_shown_keys,
        pending_mark == FOOTER_SNAPSHOT_PENDING_MARK,
        int(line_count_text),
        reply_key_text,
    )


def _covered_session(
    all_hook_input_fields: dict[str, object], deadline_at: float
) -> CoveredSession | None:
    all_lines = transcript_lines(all_hook_input_fields.get(TRANSCRIPT_PATH_KEY), deadline_at)
    prompt_position = last_typed_prompt_position(all_lines, deadline_at)
    if prompt_position is None:
        return None
    start_position = stretch_start(all_lines, deadline_at)
    count_start = max(start_position, prompt_position + 1)
    all_counted_records, all_wake_counts, all_succeeded_call_ids = records_with_wake_counts(
        all_lines[count_start:], deadline_at
    )
    all_stretch_records = [
        *top_level_records(all_lines[start_position:count_start], deadline_at),
        *all_counted_records,
    ]
    all_earlier_records = top_level_records(all_lines[:count_start], deadline_at)
    all_session_records = [*all_earlier_records, *all_counted_records]
    written_reply = last_written_reply(all_lines, deadline_at)
    return CoveredSession(
        payload_closing_texts(all_hook_input_fields, written_reply),
        all_stretch_records,
        all_counted_records,
        all_session_records,
        _footer_messages(all_session_records, deadline_at),
        all_lines,
        written_reply,
        all_wake_counts,
        all_earlier_records,
        all_succeeded_call_ids,
    )


def _newest_footer(all_footer_messages: list[tuple[int, str]]) -> FooterSeen | None:
    if not all_footer_messages:
        return None
    return FooterSeen(split_footer(all_footer_messages[-1][1]).footer_items or (), len(all_footer_messages))


def _footer_before_newest(all_footer_messages: list[tuple[int, str]]) -> FooterSeen | None:
    return _newest_footer(all_footer_messages[:-1])


def _newest_known_footer(covered_session: CoveredSession, shown_snapshot: FooterSnapshot | None) -> FooterSeen | None:
    """Return the newest footer the user saw, when the gate can tell what it showed.

    ::

        a kept snapshot of the newest footer                     -> that footer
        no snapshot, the footer after the last typed prompt      -> that footer, read by its lines
        no snapshot, the footer before the last typed prompt     -> None, owed again after work
    """
    newest_footer = _newest_footer(covered_session.all_footer_messages)
    if newest_footer is None or shown_snapshot is not None:
        return newest_footer
    is_counted = covered_session.all_footer_messages[-1][0] >= len(covered_session.all_earlier_records)
    return newest_footer if is_counted else None


def _has_work_since_footer(all_stretch_records: list[dict[str, object]], deadline_at: float) -> bool:
    all_footer_positions = _footer_positions(all_stretch_records, deadline_at)
    start_position = all_footer_positions[-1] + 1 if all_footer_positions else 0
    return has_work_call(all_stretch_records[start_position:])


def _closing_reply_texts(
    all_stretch_records: list[dict[str, object]], all_payload_texts: list[str]
) -> list[str]:
    all_work_positions = [
        each_position
        for each_position, each_record in enumerate(all_stretch_records)
        if has_work_call([each_record])
    ]
    first_closing_position = all_work_positions[-1] + 1 if all_work_positions else 0
    all_closing_messages = _assistant_messages(all_stretch_records[first_closing_position:])
    return [*(each_text for _, each_text, _ in all_closing_messages), *all_payload_texts]


def _missing_footer_lead(
    all_tasks: SessionTasks, is_declared: bool, did_work: bool, is_recorded: bool
) -> str | None:
    if is_declared and all_tasks.in_progress:
        return IN_PROGRESS_TASKS_REASON_LEAD
    if did_work:
        return FOOTER_MISSING_REASON_LEAD
    if is_recorded:
        return FOOTER_CHANGED_REASON_LEAD
    return None


def has_finished_shown_task(all_tasks: SessionTasks, shown_snapshot: FooterSnapshot | None) -> bool:
    """Return True when a task the last footer showed in progress has finished or left the list.

    ::

        footer showed #28 and #29; #28 is now completed or deleted  -> True
        footer showed #28; #28 went back to pending                 -> False, it only paused
        footer showed a plan step; the step was reworded and runs   -> False, it only changed
        footer showed two plan steps; one is gone, none reworded    -> True
        no snapshot of a last footer                                -> False

    A plan step or a TodoWrite entry with no id is known by its words, so a
    reworded step looks like one step gone and one new step. Each step in
    progress that the footer never showed can stand for one such gone step.
    A gone step the list still holds, as a completed entry, always counts.

    Args:
        all_tasks: The session's tasks as they stand now.
        shown_snapshot: What the last footer the user saw showed, or None.
    """
    if shown_snapshot is None:
        return False
    all_open_identities = {
        _task_identity_key(each_key) for _, each_key in _keyed_tasks(all_tasks.still_open, all_tasks.listed)
    }
    all_closed_identities = {
        _task_identity_key(each_key)
        for each_key in shown_snapshot.all_shown_task_keys - _in_progress_keys(all_tasks)
    } - all_open_identities
    all_listed_identities = {
        _task_identity_key(each_key) for _, each_key in _keyed_tasks(all_tasks.listed, all_tasks.listed)
    }
    if all_closed_identities & all_listed_identities:
        return True
    return len(all_closed_identities) > _renamed_step_count(all_tasks, shown_snapshot)


def is_footer_still_current(
    all_last_footer_lines: tuple[str, ...] | None,
    all_tasks: SessionTasks,
    all_hook_input_fields: dict[str, object],
    shown_snapshot: FooterSnapshot | None,
) -> bool:
    """Return True when the newest footer the user saw still shows the work in progress.

    ::

        snapshot shows #28 and #29 as they stand, the same jobs run  -> True
        snapshot shows #28, #29 started since                        -> False
        snapshot shows #28, #28's description changed since          -> False
        snapshot shows #28 and #29, #29 finished                     -> False
        snapshot shows #28 and #29, #29 back to pending              -> True, the work only paused
        snapshot kept with job a, job b took its place               -> False
        no snapshot, footer names #28 and #29, both in progress      -> True
        no snapshot, footer names #28 and #29, #29 finished          -> False, one line too many
        no snapshot, background work runs                            -> False
        no footer                                                    -> False

    With a snapshot, the footer stands while every task in progress, by
    ``task_key``, is one the user had seen once it went out, each shown task
    that left progress is still open, and the background jobs are the ones
    the user had seen. A paused task owes no footer; a finished one does.
    Without one, the gate knows nothing of what
    the footer showed, so the footer must name every task in progress, with
    no more lines than tasks and no background work.

    Args:
        all_last_footer_lines: The lines of the newest footer sent, or None.
        all_tasks: The session's tasks.
        all_hook_input_fields: The Stop payload, read for ``background_tasks``.
        shown_snapshot: The kept snapshot of that footer, or None.

    Returns:
        Whether the footer can stand for the reply.
    """
    if all_last_footer_lines is None:
        return False
    if shown_snapshot is not None:
        return (
            _in_progress_keys(all_tasks) <= shown_snapshot.all_shown_task_keys
            and not has_finished_shown_task(all_tasks, shown_snapshot)
            and shown_snapshot.jobs_key == jobs_key(all_hook_input_fields)
        )
    if left_out_tasks(all_last_footer_lines, all_tasks.in_progress, all_tasks.still_open):
        return False
    if has_background_work(all_hook_input_fields):
        return False
    return len(all_last_footer_lines) <= len(all_tasks.in_progress)


def footer_hold_reason(
    all_hook_input_fields: dict[str, object],
    closing_reply: str,
    did_work: bool,
    deadline_at: float,
    newest_footer: FooterSeen | None = None,
    all_known_tasks: SessionTasks | None = None,
    shown_snapshot: FooterSnapshot | None = None,
    is_carried_checked: bool = True,
    is_footer_owed: bool = True,
) -> str | None:
    """Return the footer hold reason for the closing reply, or None when the reply may end.

    ::

        a later plan list dropped in_progress "Run the rerun" -> the carried reason
        nothing in progress, no background work           -> None, no closing line owed,
            and the newest footer is kept as showing no work, so work
            that starts again owes a new footer
        "Open items: none."  task #28 in_progress          -> the declaration reason
        a footer that names #29, the one task new since the last footer -> None
        a footer that leaves out #29, new since the last footer -> the gap reason, naming #29
        no snapshot, a footer that leaves out in-progress #29 -> the gap reason, naming #29
        no footer, nothing changed since the newest footer -> None, after a typed prompt and work too
        no footer, a task or job changed since then        -> the missing-footer or changed-work
                                                              reason, naming each changed task
                                                              and each shown task that finished
                                                              or paused
        no work, no footer ever sent in the session        -> None, a chat-only turn
        work, no footer ever sent in the session           -> the missing-footer reason, naming every task
        a hand-back turn that closed no task, any footer or none -> None, the work only started or moved

    Args:
        all_hook_input_fields: The Stop payload, read for ``background_tasks``
            and the task list.
        closing_reply: The newest text after the last work call.
        did_work: Whether the stretch holds work after the last reply that
            ended with the footer.
        deadline_at: The monotonic time the declaration scan stops at.
        newest_footer: The newest footer the session's transcript holds, or None.
        all_known_tasks: The session's tasks when the caller already read
            them, or None to read them here.
        shown_snapshot: The kept snapshot of the newest footer the user saw,
            the closing reply's own footer when it has one, or None when the
            gate kept none. A footer in the reply must name each task it
            leaves out that this snapshot does not show as it stands.
        is_carried_checked: Whether a carried ``in_progress`` task holds the
            stop. A quiet wake reply whose turn changed no task passes False.
        is_footer_owed: Whether the turn owes a footer at all. A turn that a
            background event started, that marked no task completed or
            deleted, in which no shown task finished, and that sent no
            TodoWrite or plan call while no footer snapshot is left passes
            False, so only the carried and declaration checks run.

    Returns:
        The reason, or None.
    """
    footer_items = split_footer(closing_reply).footer_items
    is_declared = footer_items is None and declares_no_open_items(closing_reply, deadline_at)
    if footer_items is None and not is_declared and not did_work and newest_footer is None:
        return None
    all_tasks = all_known_tasks if all_known_tasks is not None else session_tasks(all_hook_input_fields)
    if is_carried_checked and all_tasks.carried_in_progress:
        return carried_tasks_reason(all_tasks.carried_in_progress)
    if not all_tasks.in_progress and not has_background_work(all_hook_input_fields):
        if newest_footer is not None:
            record_footer_jobs(all_hook_input_fields, newest_footer, all_tasks)
        return None
    if not is_footer_owed and not is_declared:
        return None
    if footer_items is not None:
        all_left_out_items = tuple(left_out_tasks(footer_items, all_tasks.in_progress, all_tasks.still_open))
        if shown_snapshot is not None:
            all_unshown = unshown_tasks(all_tasks, shown_snapshot)
            all_left_out_items = tuple(each_task for each_task in all_left_out_items if each_task in all_unshown)
        if not all_left_out_items:
            return None
        return footer_reason(FOOTER_GAP_REASON_LEAD, all_left_out_items, all_tasks.still_open, FOOTER_GAP_LABEL)
    if not is_declared and not did_work and shown_snapshot is None:
        return None
    if not is_declared and is_footer_still_current(
        None if newest_footer is None else newest_footer.lines, all_tasks, all_hook_input_fields, shown_snapshot
    ):
        return None
    reason_lead = _missing_footer_lead(all_tasks, is_declared, did_work, shown_snapshot is not None)
    if reason_lead is None:
        return None
    if is_declared:
        return footer_reason(reason_lead, all_tasks.in_progress, all_tasks.still_open, FOOTER_TASKS_LABEL)
    return footer_reason(
        reason_lead,
        unshown_tasks(all_tasks, shown_snapshot),
        all_tasks.still_open,
        FOOTER_TASKS_LABEL,
        _ended_task_lines(all_tasks, shown_snapshot),
    )


def _scanned_text(reply_text: str) -> str:
    split_reply = split_footer(reply_text)
    if split_reply.footer_items is None:
        return reply_text
    all_lines = reply_text.rstrip().split(LINE_BREAK)
    heading_position = max(
        each_position
        for each_position, each_line in enumerate(all_lines)
        if FOOTER_HEADING_PATTERN.fullmatch(each_line.strip()) is not None
    )
    all_scanned_items: list[list[str]] = []
    for each_line in all_lines[heading_position + 1 :]:
        if not each_line.strip():
            continue
        scanned_line = FOOTER_STATUS_MARKER_PATTERN.sub(FOOTER_STATUS_STAND_IN, each_line)
        if FOOTER_ITEM_LINE_PATTERN.match(each_line) is not None or not all_scanned_items:
            all_scanned_items.append([scanned_line])
        else:
            all_scanned_items[-1].append(scanned_line)
    return SCANNED_PARAGRAPH_SEPARATOR.join(
        [split_reply.body, *(LINE_BREAK.join(each_item_lines) for each_item_lines in all_scanned_items)]
    )


def _new_footer(
    all_hook_input_fields: dict[str, object], closing_reply: str, covered_session: CoveredSession
) -> FooterSeen | None:
    payload_reply = all_hook_input_fields.get(LAST_ASSISTANT_MESSAGE_KEY)
    all_footer_items = split_footer(closing_reply).footer_items
    if not isinstance(payload_reply, str) or not payload_reply.strip():
        return _closing_transcript_footer(all_footer_items, covered_session)
    if not is_same_reply(payload_reply, closing_reply) or all_footer_items is None:
        return None
    is_unwritten = any(
        is_same_reply(each_text, closing_reply) for each_text in covered_session.all_payload_texts
    )
    if not is_unwritten:
        return _closing_transcript_footer(all_footer_items, covered_session)
    return FooterSeen(tuple(all_footer_items), len(covered_session.all_footer_messages) + 1)


def _closing_transcript_footer(
    all_footer_items: tuple[str, ...] | None, covered_session: CoveredSession
) -> FooterSeen | None:
    newest_footer = _newest_footer(covered_session.all_footer_messages)
    if newest_footer is None or covered_session.written_reply is None or all_footer_items != newest_footer.lines:
        return None
    all_session_records = covered_session.all_session_records
    last_text_position = next(
        each_position
        for each_position in range(len(all_session_records) - 1, -1, -1)
        if is_assistant_record(all_session_records[each_position]) and block_texts(all_session_records[each_position])
    )
    is_last_text = last_text_position == covered_session.all_footer_messages[-1][0]
    return newest_footer if is_last_text else None


def reply_key(closing_reply: str) -> str:
    """Return a short digest that names a whole closing reply, so two replies that share a footer differ.

    ::

        "Done.\\n\\nIn progress:\\n- I am shipping 8590."  -> one key
        "Merged.\\n\\nIn progress:\\n- I am shipping 8590." -> another key
        the first reply with white space around it        -> the first key
        the first reply with its first line indented as code -> another key
        the first reply with one more blank line           -> the first key
        the first reply with no blank line above "In progress:" -> the first key
        the first reply with its item indented             -> another key

    The digest reads the lines ``reply_lines`` keeps, so a reply written as
    two records of one message matches the whole reply the payload carried,
    while a reply laid out another way does not.
    """
    return _short_digest(reply_lines(closing_reply))


def _is_written_by_its_stop(
    snapshot: FooterSnapshot, covered_session: CoveredSession, deadline_at: float
) -> bool:
    footer_position, footer_reply = covered_session.all_footer_messages[-1]
    if snapshot.reply_key != reply_key(footer_reply):
        return False
    first_record = first_reply_record_after(covered_session.all_lines, snapshot.line_count, deadline_at)
    if first_record is None:
        return False
    footer_record = covered_session.all_session_records[footer_position]
    if first_record == footer_record:
        return True
    footer_message_id = _message_id(footer_record)
    return footer_message_id is not None and _message_id(first_record) == footer_message_id


def _newest_shown_snapshot(
    all_kept_snapshots: tuple[FooterSnapshot, ...], covered_session: CoveredSession, deadline_at: float
) -> FooterSnapshot | None:
    """Return the kept snapshot of the newest footer in the transcript, when it stands.

    ::

        a sent snapshot of the newest footer                       -> it
        a pending snapshot, its reply the next one written         -> it
        a pending snapshot, work or a prompt came before its reply -> None, the snapshot was stale
        a pending snapshot, another reply with the same footer     -> None, the snapshot was stale
    """
    snapshot = kept_footer_snapshot(all_kept_snapshots, _newest_footer(covered_session.all_footer_messages))
    if snapshot is None or not snapshot.is_pending:
        return snapshot
    return snapshot if _is_written_by_its_stop(snapshot, covered_session, deadline_at) else None


def _is_unrecorded(
    all_kept_snapshots: tuple[FooterSnapshot, ...],
    new_footer: FooterSeen,
    is_pending: bool,
    covered_session: CoveredSession,
    deadline_at: float,
) -> bool:
    """Return True when no kept snapshot of this footer should stand.

    ::

        no snapshot of the footer                                -> True
        a sent snapshot of it                                    -> False
        a pending snapshot, the footer read from the payload again -> True
        a pending snapshot, the reply written right after its stop -> False, it stands
        a pending snapshot, other records written before the reply -> True, the snapshot was stale
        a pending snapshot, another reply with the same footer next -> True, the snapshot was stale
        a pending snapshot, its reply written after a later prompt -> True, the snapshot was stale
    """
    snapshot = kept_footer_snapshot(all_kept_snapshots, new_footer)
    if snapshot is None:
        return True
    if not snapshot.is_pending:
        return False
    return is_pending or not _is_written_by_its_stop(snapshot, covered_session, deadline_at)


def _shown_keys(snapshot: FooterSnapshot | None) -> frozenset[str] | None:
    return None if snapshot is None else snapshot.all_shown_task_keys


def _written_line_count(all_lines: list[str]) -> int:
    return len(all_lines) - int(bool(all_lines) and not all_lines[-1])


def _closing_footer_snapshot(
    all_hook_input_fields: dict[str, object],
    closing_reply: str,
    covered_session: CoveredSession,
    deadline_at: float,
) -> tuple[FooterSnapshot | None, SessionTasks | None]:
    """Return the snapshot of the newest footer the user saw with this reply, and the tasks when read.

    ::

        a reply with no footer                         -> the newest transcript footer's snapshot
        a new footer read from the payload             -> a snapshot kept now, its shown set built
                                                          on the newest transcript footer's
        a new footer the transcript already holds      -> a snapshot kept now, its shown set built
                                                          on the footer before it
        a footer already kept                          -> its kept snapshot
        a footer the gate cannot place                 -> the newest transcript footer's snapshot,
                                                          which the reply's footer is checked against,
                                                          kept again with the tasks this footer named
    """
    newest_footer = _newest_footer(covered_session.all_footer_messages)
    new_footer = _new_footer(all_hook_input_fields, closing_reply, covered_session)
    if newest_footer is None and new_footer is None:
        return None, None
    all_kept_snapshots = kept_footer_snapshots(all_hook_input_fields)
    newest_snapshot = _newest_shown_snapshot(all_kept_snapshots, covered_session, deadline_at)
    all_footer_items = split_footer(closing_reply).footer_items
    if all_footer_items is None:
        return newest_snapshot, None
    if new_footer is None:
        return _with_unplaced_footer_shown(all_hook_input_fields, all_footer_items, newest_snapshot, all_kept_snapshots)
    is_pending = new_footer != newest_footer
    if not _is_unrecorded(all_kept_snapshots, new_footer, is_pending, covered_session, deadline_at):
        return kept_footer_snapshot(all_kept_snapshots, new_footer), None
    all_tasks = session_tasks(all_hook_input_fields)
    shown_before_snapshot = (
        newest_snapshot
        if is_pending
        else kept_footer_snapshot(all_kept_snapshots, _footer_before_newest(covered_session.all_footer_messages))
    )
    recorded_snapshot = record_footer_jobs(
        all_hook_input_fields, new_footer, all_tasks, _shown_keys(shown_before_snapshot),
        all_kept_snapshots, is_pending, _written_line_count(covered_session.all_lines), closing_reply,
    )
    return recorded_snapshot, all_tasks


def _hold_reason(all_hook_input_fields: dict[str, object], deadline_at: float) -> str | None:
    covered_session = _covered_session(all_hook_input_fields, deadline_at)
    if covered_session is None:
        return None
    all_counted_records = covered_session.all_counted_records
    all_wake_counts = covered_session.all_wake_counts
    all_payload_texts = covered_session.all_payload_texts
    all_closing_texts = (
        _closing_reply_texts(covered_session.all_stretch_records, all_payload_texts)
        if all_payload_texts or covered_session.written_reply is not None
        else []
    )
    closing_reply = all_closing_texts[-1] if all_closing_texts else ""
    shown_snapshot, all_known_tasks = _closing_footer_snapshot(
        all_hook_input_fields, closing_reply, covered_session, deadline_at
    )
    if prior_hold_count(all_counted_records) >= MAXIMUM_HOLD_COUNT:
        return None
    is_quiet_wake = is_quiet_wake_reply(closing_reply, all_wake_counts)
    all_scanned_records = (
        _current_turn_records(all_counted_records, all_wake_counts) if is_quiet_wake else all_counted_records
    )
    all_scanned_texts = [*_open_item_texts(all_scanned_records), *all_payload_texts]
    if lists_items_for_user(closing_reply):
        all_scanned_texts = [without_needs_you_list(closing_reply)]
    all_texts = [_scanned_text(each_text) for each_text in all_scanned_texts]
    if not has_background_work(all_hook_input_fields):
        all_seen_lines = set(
            user_open_lines(
                [_scanned_text(each_text) for each_text in _open_item_texts(covered_session.all_earlier_records)],
                deadline_at,
            )
        )
        all_open_item_lines = [
            each_line
            for each_line in user_open_lines(all_texts, deadline_at)
            if (CODE_SPAN_STAND_IN in each_line or each_line not in all_seen_lines)
            and (not is_quiet_wake or _is_question_line(each_line))
        ]
        if all_open_item_lines:
            return closing_round_reason(all_open_item_lines)
    if all_known_tasks is None and all_wake_counts[-1]:
        all_known_tasks = session_tasks(all_hook_input_fields)
    is_task_change_waived = is_quiet_wake and not changes_task_state(
        all_counted_records, all_wake_counts, covered_session.all_succeeded_call_ids
    )
    is_footer_owed = (
        not all_wake_counts[-1]
        or closes_task(all_counted_records, all_wake_counts, covered_session.all_succeeded_call_ids)
        or (all_known_tasks is not None and has_finished_shown_task(all_known_tasks, shown_snapshot))
        or (
            shown_snapshot is None
            and rewrites_task_list(
                all_counted_records, all_wake_counts, covered_session.all_succeeded_call_ids
            )
        )
    )
    footer_reason_text = footer_hold_reason(
        all_hook_input_fields,
        closing_reply,
        _has_work_since_footer(covered_session.all_stretch_records, deadline_at),
        deadline_at,
        _newest_known_footer(covered_session, shown_snapshot),
        all_known_tasks,
        shown_snapshot,
        not is_task_change_waived,
        is_footer_owed,
    )
    if footer_reason_text is not None or all_known_tasks is None:
        return footer_reason_text
    return quiet_wake_reason(
        closing_reply,
        all_counted_records,
        all_wake_counts,
        bool(all_known_tasks.in_progress) or has_background_work(all_hook_input_fields),
        covered_session.all_succeeded_call_ids,
    )


def _current_turn_records(
    all_counted_records: list[dict[str, object]], all_wake_counts: list[int]
) -> list[dict[str, object]]:
    return [
        each_record
        for each_record, each_wake_count in zip(all_counted_records, all_wake_counts, strict=False)
        if each_wake_count == all_wake_counts[-1]
    ]


def _is_question_line(open_line: str) -> bool:
    return open_line.rstrip(TRAILING_MARKUP_CHARACTERS).endswith(QUESTION_MARK)


def _open_item_texts(all_stretch_records: list[dict[str, object]]) -> list[str]:
    all_parts_by_message: dict[object, list[str]] = {}
    for each_position, each_record in enumerate(all_stretch_records):
        all_record_texts = block_texts(each_record) if is_assistant_record(each_record) else []
        if not all_record_texts:
            continue
        message_id = _message_id(each_record)
        message_key = each_position if message_id is None else message_id
        all_parts_by_message.setdefault(message_key, []).extend(all_record_texts)
    all_texts: list[str] = []
    for each_message_parts in all_parts_by_message.values():
        message_text = joined_reply_parts(each_message_parts)
        all_texts.extend([message_text] if is_within_scan_cap(message_text) else each_message_parts)
    return all_texts


def _capped_hook_input() -> dict[str, object] | None:
    payload_bytes = sys.stdin.buffer.read(MAXIMUM_PAYLOAD_BYTES + 1)
    if len(payload_bytes) > MAXIMUM_PAYLOAD_BYTES:
        return None
    payload_text = payload_bytes.decode(errors="replace").strip().removeprefix(UTF8_BYTE_ORDER_MARK)
    try:
        parsed_payload = json.loads(payload_text)
    except ValueError:
        return None
    return parsed_payload if isinstance(parsed_payload, dict) else None


def _stop_decision(deadline_at: float) -> int:
    all_hook_input_fields = _capped_hook_input()
    if (
        all_hook_input_fields is None
        or is_exempt_stop(all_hook_input_fields)
        or is_bypass_on(all_hook_input_fields)
    ):
        return ALLOW_EXIT_CODE
    block_reason = _hold_reason(all_hook_input_fields, deadline_at)
    if block_reason is None:
        return ALLOW_EXIT_CODE
    log_hook_block(Path(__file__).name, HOOK_EVENT_NAME, block_reason)
    return defer_stop_finding(all_hook_input_fields, Path(__file__).stem, block_reason)


def _allow_now(output_lock: threading.Lock) -> None:
    if output_lock.acquire(blocking=False):
        os._exit(ALLOW_EXIT_CODE)


def main() -> int:
    """Decide the stop in this process and return its exit code."""
    deadline_at = time.monotonic() + STOP_DEADLINE_SECONDS
    try:
        return _stop_decision(deadline_at)
    except Exception:
        return ALLOW_EXIT_CODE


def _decision_run(payload_bytes: bytes, deadline_at: float) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), DECISION_PROCESS_FLAG],
        input=payload_bytes,
        capture_output=True,
        timeout=max(deadline_at - time.monotonic(), 0.0),
        check=False,
    )


def _relayed_exit_code(completed_decision: subprocess.CompletedProcess[bytes]) -> int:
    output_watchdog = threading.Timer(OUTPUT_WATCHDOG_SECONDS, os._exit, args=(ALLOW_EXIT_CODE,))
    output_watchdog.daemon = True
    output_watchdog.start()
    all_outputs = (
        (sys.stderr, completed_decision.stderr),
        (sys.stdout, completed_decision.stdout),
    )
    try:
        for each_stream, each_output in all_outputs:
            each_stream.buffer.write(each_output)
            each_stream.buffer.flush()
    except (OSError, ValueError):
        return ALLOW_EXIT_CODE
    finally:
        output_watchdog.cancel()
    return completed_decision.returncode


def supervised_main() -> int:
    """Run ``main`` in a child process and allow the stop when it outlasts 8 seconds.

    One C-level step, such as a JSON parse, can hold the interpreter for seconds,
    and no thread of the same process runs then. The child is killed at the
    deadline, and a watchdog thread here ends a stdin read that never finishes
    at 8.5 seconds. A child that exits with a code other than 0 allows the
    stop with no output, and so do a closed standard stream and output that
    cannot be written. The child's stderr and then its stdout are written and
    flushed here, and a write that has not finished 1 second after it starts,
    such as one to a full pipe nobody reads, ends the process with 0.
    """
    if sys.stdin is None or sys.stdout is None or sys.stderr is None:
        return ALLOW_EXIT_CODE
    deadline_at = time.monotonic() + STOP_DEADLINE_SECONDS + WATCHDOG_GRACE_SECONDS
    output_lock = threading.Lock()
    watchdog = threading.Timer(STDIN_WATCHDOG_SECONDS, _allow_now, args=(output_lock,))
    watchdog.daemon = True
    watchdog.start()
    try:
        payload_bytes = sys.stdin.buffer.read(MAXIMUM_PAYLOAD_BYTES + 1)
        if len(payload_bytes) > MAXIMUM_PAYLOAD_BYTES:
            return ALLOW_EXIT_CODE
        completed_decision = _decision_run(payload_bytes, deadline_at)
    except (OSError, subprocess.SubprocessError):
        return ALLOW_EXIT_CODE
    finally:
        watchdog.cancel()
    if completed_decision.returncode != ALLOW_EXIT_CODE:
        return ALLOW_EXIT_CODE
    if not output_lock.acquire(blocking=False):
        return ALLOW_EXIT_CODE
    return _relayed_exit_code(completed_decision)


if __name__ == "__main__":
    if DECISION_PROCESS_FLAG in sys.argv[1:]:
        sys.exit(main())
    os._exit(supervised_main())
