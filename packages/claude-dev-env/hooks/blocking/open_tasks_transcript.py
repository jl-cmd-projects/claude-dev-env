#!/usr/bin/env python3
"""Rebuild a session task list and what its current turn did from a transcript.

The open tasks Stop gate reads four transcript shapes, replayed in order::

    TaskCreate / TaskUpdate calls        (Claude Code)
    TodoWrite input.todos                (Claude Code and Cursor; ``merge`` updates by id)
    update_plan function_call arguments  (Codex rollout)
    mcp__ccd_turn__update_plan input     (Claude Code desktop plan)

A desktop plan call either lists items or moves the current list::

    {"items": [...], "scope": "continuation"}   -> new list, unfinished old items carried after it
    {"done": [2], "start": 3}                    -> 1-based positions in the tool's own items
    {"advance": true}                            -> complete the in_progress item, start the next pending

The user sees only the newest list. ``shown_items`` leaves the carried items
out, and ``carried_items`` returns them. A later list that holds a carried
item's subject again, in any letter case and with any status, takes the item
off the carried part. The item is then on the newest list with the status that
list gives it::

    carried "Run the rerun" in_progress, list 3 holds "run the rerun" pending
        -> shown: "run the rerun" pending; carried: none

Only ``assistant`` records count for a desktop plan call, because Claude Code
also copies each call into ``api-request-blob`` records.

The replay also notes what the current turn did::

    turn_prompt_text         the text of the prompt that started the turn
    has_turn_tracker_write   a TaskCreate, TaskUpdate, TodoWrite, update_plan, or desktop plan call ran
    has_turn_work_tool       any other assistant tool call ran, except the title tool,
                             AskUserQuestion, a hearthbot decision card, ToolSearch,
                             TaskList, TaskGet, and the Codex request_user_input card
    has_turn_question_tool   an AskUserQuestion, hearthbot decision card, or Codex
                             request_user_input call ran, and no hook or error
                             stopped every one; a card the user dismissed
                             counts, and so does any Codex call
    has_turn_read_tool       a call ran that can read state: a shell, a file or web
                             read, a subagent, or a tool whose name carries a read
                             word such as ``get``, ``list`` or ``read`` and no
                             write word such as ``update``
    turn_sent_file_paths     the paths the turn's SendUserFile calls sent
    turn_recap_texts         the recap and ask text of each desktop wrap_up call
                             the turn sent
    turn_key                 the ``uuid`` of the Claude Code prompt record that
                             started the turn, or None for a Codex turn or a
                             record with no ``uuid``
    prompt_key               the ``uuid`` of the newest prompt record, a wake
                             included, or None when it has none
    turn_origin              the ``turnOrigin`` of that prompt record, such as
                             ``human`` or ``sdk``, or None when it has none
    turn_stop_feedback_texts the text of each ``Stop hook feedback`` record
                             the turn holds
    is_codex_turn            a Codex ``response_item`` user message started the turn

Across the whole session, the replay also notes whether a tracker tool exists::

    lists_no_tracker_tool    a prompt_snapshot tools list and a deferred_tools_delta
                             both appeared, and no tracker name appeared in any
                             listing, deferred_tools_record, or tracker call

A turn starts at the last user prompt record. A tool result, a record flagged
``isMeta``, ``isSidechain`` or ``isCompactSummary``, and a ``Stop hook feedback``
message do not start a turn. Tests model Stop hook feedback as an ``isMeta``
user record.
A Codex ``response_item`` user message starts a Codex turn.

The Cursor CLI can also reach TodoWrite through ``CallDynamicTool``, with the
TodoWrite input under ``arguments``; that call counts as the TodoWrite call.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import NamedTuple

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)

from hooks_constants.tool_names import ALL_QUESTION_TOOL_NAMES
from hooks_constants.final_reply_gate_constants import ALL_WRAP_UP_TEXT_KEYS, WRAP_UP_TOOL_NAME
from hooks_constants.open_tasks_stop_gate_constants import (
    ASSISTANT_RECORD_TYPE,
    ALL_TRACKER_TOOL_LISTING_NAMES,
    ALL_TRACKER_TOOL_NAMES,
    CCD_PLAN_ADVANCE_KEY,
    CCD_PLAN_CONTENT_KEY,
    CCD_PLAN_DONE_KEY,
    CCD_PLAN_ITEM_ID_TEMPLATE,
    CCD_PLAN_ITEMS_KEY,
    CCD_PLAN_START_KEY,
    CCD_PLAN_TOOL_NAME,
    CODEX_ARGUMENTS_KEY,
    CODEX_FUNCTION_CALL_TYPE,
    CODEX_PAYLOAD_KEY,
    CODEX_PLAN_KEY,
    CODEX_PLAN_TOOL_NAME,
    CODEX_RESPONSE_ITEM_TYPE,
    CODEX_STEP_KEY,
    COMPLETED_STATUS,
    CONTENT_KEY,
    CREATED_TASK_ID_GROUP_INDEX,
    DEFERRED_TOOLS_DELTA_ATTACHMENT_TYPE,
    DYNAMIC_TOOL_ARGUMENTS_KEY,
    DYNAMIC_TOOL_CALL_NAME,
    DYNAMIC_TOOL_NAME_KEY,
    FIRST_ITEM_NUMBER,
    INCOMPLETE_STATUSES,
    IN_PROGRESS_STATUS,
    PENDING_STATUS,
    PROMPT_SNAPSHOT_ATTACHMENT_TYPE,
    RECORD_TYPE_KEY,
    RECORD_UUID_KEY,
    TASK_CREATED_PATTERN,
    TASK_CREATE_TOOL_NAME,
    TASK_ID_KEY,
    TASK_DESCRIPTION_KEY,
    TASK_STATUS_KEY,
    TASK_SUBJECT_KEY,
    TASK_UPDATE_ID_KEY,
    TOOL_RESULT_IS_ERROR_KEY,
    USER_DISMISSAL_TEXT,
    TASK_UPDATE_TOOL_NAME,
    TEXT_KEY,
    TODOS_KEY,
    TODO_CONTENT_KEY,
    TODO_ID_KEY,
    TODO_MERGE_KEY,
    TODO_WRITE_TOOL_NAME,
    TOOL_INPUT_KEY,
    TOOL_NAME_KEY,
    TOOL_RESULT_BLOCK_TYPE,
    TOOL_USE_BLOCK_TYPE,
    TOOL_USE_ID_KEY,
    WORD_SEPARATOR,
)
from closing_question_round_transcript import is_wake_prompt
from hooks_constants.closing_question_round_gate_constants import TURN_ORIGIN_KEY
from open_tasks_transcript_records import (
    normalized_text,
    parsed_object,
    _transcript_records,
    _content_blocks,
    claude_prompt_text,
    codex_prompt_text,
    is_codex_work_call,
    is_codex_read_call,
    is_codex_question_call,
    is_work_tool_name,
    is_read_tool_name,
    send_call_file_paths,
    is_assistant_record,
    stop_feedback_text,
    listed_tool_names,
)


class TaskItem(NamedTuple):
    """One task list item.

    Attributes:
        item_id: The task number or position, as text.
        subject: The item's wording.
        status: The item's status, such as ``pending`` or ``completed``.
        description: The item's details, such as where the work stands.
        is_position_id: Whether ``item_id`` is the item's place in its list,
            given because the tracker named no id, so the id moves when a step
            is added or removed above it.
    """

    item_id: str
    subject: str
    status: str
    description: str = ""
    is_position_id: bool = False


def _result_text(all_block_fields: dict[str, object]) -> str:
    result_content = all_block_fields.get(CONTENT_KEY)
    if isinstance(result_content, str):
        return result_content
    if not isinstance(result_content, list):
        return ""
    return WORD_SEPARATOR.join(
        str(each_part.get(TEXT_KEY, "")) for each_part in result_content if isinstance(each_part, dict)
    )


def _numbered_items(all_entries: object, subject_key: str) -> list[TaskItem]:
    if not isinstance(all_entries, list):
        return []
    all_dictionaries = [each_entry for each_entry in all_entries if isinstance(each_entry, dict)]
    return [
        TaskItem(
            str(each_number),
            str(each_entry.get(subject_key, "")),
            str(each_entry.get(TASK_STATUS_KEY, "")),
            is_position_id=True,
        )
        for each_number, each_entry in enumerate(all_dictionaries, start=FIRST_ITEM_NUMBER)
    ]


def _todo_items(all_todo_entries: object) -> list[TaskItem]:
    if not isinstance(all_todo_entries, list):
        return []
    all_dictionaries = [each_entry for each_entry in all_todo_entries if isinstance(each_entry, dict)]
    return [
        TaskItem(
            str(each_entry.get(TODO_ID_KEY, each_number)),
            str(each_entry.get(TODO_CONTENT_KEY, "")),
            str(each_entry.get(TASK_STATUS_KEY, "")),
            is_position_id=TODO_ID_KEY not in each_entry,
        )
        for each_number, each_entry in enumerate(all_dictionaries, start=FIRST_ITEM_NUMBER)
    ]


def merged_todo_items(all_earlier_items: list[TaskItem], all_update_entries: object) -> list[TaskItem]:
    """Apply a ``merge`` TodoWrite call: update earlier items by id and append new ones."""
    item_by_id = {each_item.item_id: each_item for each_item in all_earlier_items}
    for each_update in _todo_items(all_update_entries):
        earlier_item = item_by_id.get(each_update.item_id)
        if earlier_item is None:
            item_by_id[each_update.item_id] = each_update
            continue
        item_by_id[each_update.item_id] = earlier_item._replace(
            subject=each_update.subject or earlier_item.subject,
            status=each_update.status or earlier_item.status,
        )
    return list(item_by_id.values())


def codex_plan_items(all_record_fields: dict[str, object]) -> list[TaskItem] | None:
    """Return the plan from a Codex rollout ``update_plan`` call record, or None for any other record."""
    payload_body = all_record_fields.get(CODEX_PAYLOAD_KEY)
    if all_record_fields.get(RECORD_TYPE_KEY) != CODEX_RESPONSE_ITEM_TYPE or not isinstance(payload_body, dict):
        return None
    if payload_body.get(RECORD_TYPE_KEY) != CODEX_FUNCTION_CALL_TYPE or payload_body.get(TOOL_NAME_KEY) != CODEX_PLAN_TOOL_NAME:
        return None
    all_plan_arguments = parsed_object(str(payload_body.get(CODEX_ARGUMENTS_KEY, "")))
    if all_plan_arguments is None:
        return None
    return _numbered_items(all_plan_arguments.get(CODEX_PLAN_KEY), CODEX_STEP_KEY)


def advanced_items(all_own_items: list[TaskItem]) -> list[TaskItem]:
    """Complete the in_progress item and start the next pending one after it, as ``advance`` does."""
    all_advanced_items = list(all_own_items)
    search_start = 0
    for each_position, each_item in enumerate(all_advanced_items):
        if each_item.status == IN_PROGRESS_STATUS:
            all_advanced_items[each_position] = each_item._replace(status=COMPLETED_STATUS)
            search_start = each_position + 1
            break
    for each_position in range(search_start, len(all_advanced_items)):
        if all_advanced_items[each_position].status == PENDING_STATUS:
            all_advanced_items[each_position] = all_advanced_items[each_position]._replace(status=IN_PROGRESS_STATUS)
            break
    return all_advanced_items


def unwrapped_tool_call(tool_name: str, all_input_fields: dict[str, object]) -> tuple[str, dict[str, object]]:
    """Return the inner tool name and arguments of a Cursor ``CallDynamicTool`` call, or the call itself.

    The Cursor CLI can reach TodoWrite through ``CallDynamicTool`` with
    ``{"toolName": "TodoWrite", "arguments": {"todos": [...], "merge": true}}``.
    """
    inner_name = all_input_fields.get(DYNAMIC_TOOL_NAME_KEY)
    all_inner_arguments = all_input_fields.get(DYNAMIC_TOOL_ARGUMENTS_KEY)
    if tool_name != DYNAMIC_TOOL_CALL_NAME or not isinstance(inner_name, str) or not isinstance(all_inner_arguments, dict):
        return tool_name, all_input_fields
    return inner_name, all_inner_arguments


class TranscriptReplay:
    """Fold transcript records into the newest task list they describe and what the current turn did."""

    def __init__(self) -> None:
        self.latest_items: list[TaskItem] | None = None
        self.created_by_id: dict[str, TaskItem] = {}
        self.subject_by_tool_use_id: dict[str, str] = {}
        self.description_by_tool_use_id: dict[str, str] = {}
        self.task_edit_by_tool_use_id: dict[str, tuple[str, object, object]] = {}
        self.plan_items: list[TaskItem] | None = None
        self.own_plan_count = 0
        self.turn_prompt_text = ""
        self.last_typed_text = ""
        self.turn_tool_count = 0
        self.has_turn_tracker_write = False
        self.has_turn_work_tool = False
        self.has_turn_question_tool = False
        self.turn_question_call_ids: set[str] = set()
        self.has_turn_read_tool = False
        self.turn_sent_file_paths: list[str] = []
        self.turn_recap_texts: list[str] = []
        self.turn_key: str | None = None
        self.prompt_key: str | None = None
        self.turn_origin: str | None = None
        self.turn_stop_feedback_texts: list[str] = []
        self.is_codex_turn = False
        self.all_tool_listing_types: set[str] = set()
        self.has_tracker_tool = False

    @property
    def lists_no_tracker_tool(self) -> bool:
        """Return True when the session listed its inline and deferred tools and no tracker ran or appeared."""
        has_full_listing = {PROMPT_SNAPSHOT_ATTACHMENT_TYPE, DEFERRED_TOOLS_DELTA_ATTACHMENT_TYPE} <= self.all_tool_listing_types
        return has_full_listing and not self.has_tracker_tool

    def note_tool_listing(self, listing_type: str, all_tool_names: list[str]) -> None:
        self.all_tool_listing_types.add(listing_type)
        if not ALL_TRACKER_TOOL_LISTING_NAMES.isdisjoint(all_tool_names):
            self.has_tracker_tool = True

    def start_turn(self, prompt_text: str) -> None:
        self.turn_prompt_text = prompt_text
        if not is_wake_prompt(prompt_text):
            self.last_typed_text = prompt_text
        self.turn_tool_count = 0
        self.has_turn_tracker_write = False
        self.has_turn_work_tool = False
        self.has_turn_question_tool = False
        self.turn_question_call_ids = set()
        self.has_turn_read_tool = False
        self.turn_sent_file_paths = []
        self.turn_recap_texts = []
        self.turn_key = None
        self.prompt_key = None
        self.turn_origin = None
        self.turn_stop_feedback_texts = []
        self.is_codex_turn = False

    def apply_record(self, all_record_fields: dict[str, object]) -> None:
        prompt_text = codex_prompt_text(all_record_fields)
        if prompt_text is not None:
            self.start_turn(prompt_text)
            self.is_codex_turn = True
            return
        prompt_text = claude_prompt_text(all_record_fields)
        if prompt_text is not None:
            typed_turn_key = self.turn_key
            typed_turn_origin = self.turn_origin
            self.start_turn(prompt_text)
            prompt_uuid = all_record_fields.get(RECORD_UUID_KEY)
            prompt_origin = all_record_fields.get(TURN_ORIGIN_KEY)
            self.prompt_key = prompt_uuid if isinstance(prompt_uuid, str) and prompt_uuid else None
            self.turn_key = self.prompt_key
            self.turn_origin = prompt_origin if isinstance(prompt_origin, str) else None
            if typed_turn_key is not None and is_wake_prompt(prompt_text):
                self.turn_key = typed_turn_key
                self.turn_origin = typed_turn_origin
            return
        feedback_text = stop_feedback_text(all_record_fields)
        if feedback_text is not None:
            self.turn_stop_feedback_texts.append(feedback_text)
            return
        tool_listing = listed_tool_names(all_record_fields)
        if tool_listing is not None:
            self.note_tool_listing(*tool_listing)
            return
        plan_items = codex_plan_items(all_record_fields)
        if plan_items is not None:
            self.latest_items = plan_items
            self.has_turn_tracker_write = True
            self.has_tracker_tool = True
            return
        if is_codex_question_call(all_record_fields):
            self.has_turn_question_tool = True
            return
        if is_codex_work_call(all_record_fields):
            self.has_turn_work_tool = True
            self.has_turn_read_tool = self.has_turn_read_tool or is_codex_read_call(all_record_fields)
            return
        is_typed_assistant_record = all_record_fields.get(RECORD_TYPE_KEY) == ASSISTANT_RECORD_TYPE
        is_from_assistant = is_assistant_record(all_record_fields)
        for each_block in _content_blocks(all_record_fields):
            plan_input = each_block.get(TOOL_INPUT_KEY)
            if is_typed_assistant_record and each_block.get(TOOL_NAME_KEY) == CCD_PLAN_TOOL_NAME and isinstance(plan_input, dict):
                self.apply_desktop_plan(plan_input)
                self.has_turn_tracker_write = True
                self.has_tracker_tool = True
            else:
                self.apply_block(each_block, is_from_assistant)

    def apply_desktop_plan(self, all_plan_fields: dict[str, object]) -> None:
        all_listed_entries = all_plan_fields.get(CCD_PLAN_ITEMS_KEY)
        if isinstance(all_listed_entries, list):
            self.replace_desktop_plan(all_listed_entries)
            return
        all_own_items = (self.plan_items or [])[: self.own_plan_count]
        all_done_positions = all_plan_fields.get(CCD_PLAN_DONE_KEY)
        for each_position in all_done_positions if isinstance(all_done_positions, list) else []:
            if isinstance(each_position, int) and FIRST_ITEM_NUMBER <= each_position <= len(all_own_items):
                all_own_items[each_position - FIRST_ITEM_NUMBER] = all_own_items[each_position - FIRST_ITEM_NUMBER]._replace(status=COMPLETED_STATUS)
        start_position = all_plan_fields.get(CCD_PLAN_START_KEY)
        if isinstance(start_position, int) and FIRST_ITEM_NUMBER <= start_position <= len(all_own_items):
            all_own_items[start_position - FIRST_ITEM_NUMBER] = all_own_items[start_position - FIRST_ITEM_NUMBER]._replace(status=IN_PROGRESS_STATUS)
        if all_plan_fields.get(CCD_PLAN_ADVANCE_KEY) is True:
            all_own_items = advanced_items(all_own_items)
        self.plan_items = all_own_items + (self.plan_items or [])[self.own_plan_count :]

    def replace_desktop_plan(self, all_listed_entries: list[object]) -> None:
        all_own_items = [
            each_item._replace(item_id=CCD_PLAN_ITEM_ID_TEMPLATE.format(position=each_item.item_id))
            for each_item in _numbered_items(all_listed_entries, CCD_PLAN_CONTENT_KEY)
        ]
        all_listed_subjects = {normalized_text(each_item.subject) for each_item in all_own_items}
        all_carried_items = [
            each_item
            for each_item in self.plan_items or []
            if each_item.status in INCOMPLETE_STATUSES and normalized_text(each_item.subject) not in all_listed_subjects
        ]
        self.plan_items = all_own_items + all_carried_items
        self.own_plan_count = len(all_own_items)

    def apply_block(self, all_block_fields: dict[str, object], is_from_assistant: bool) -> None:
        block_type = all_block_fields.get(RECORD_TYPE_KEY)
        tool_input = all_block_fields.get(TOOL_INPUT_KEY)
        if block_type == TOOL_USE_BLOCK_TYPE and isinstance(tool_input, dict):
            tool_name, all_tool_arguments = unwrapped_tool_call(str(all_block_fields.get(TOOL_NAME_KEY)), tool_input)
            self.apply_tool_use(tool_name, str(all_block_fields.get(TASK_ID_KEY)), all_tool_arguments)
            if is_from_assistant:
                self.note_turn_tool(tool_name)
                if tool_name in ALL_QUESTION_TOOL_NAMES:
                    self.turn_question_call_ids.add(str(all_block_fields.get(TASK_ID_KEY)))
                self.turn_sent_file_paths.extend(send_call_file_paths(tool_name, all_tool_arguments))
                if tool_name == WRAP_UP_TOOL_NAME:
                    self.turn_recap_texts.extend(
                        each_text
                        for each_key in ALL_WRAP_UP_TEXT_KEYS
                        if isinstance(each_text := all_tool_arguments.get(each_key), str)
                    )
        elif block_type == TOOL_RESULT_BLOCK_TYPE:
            self.apply_tool_result(all_block_fields)

    def note_turn_tool(self, tool_name: str) -> None:
        self.turn_tool_count += 1
        if tool_name in ALL_QUESTION_TOOL_NAMES:
            self.has_turn_question_tool = True
        if is_read_tool_name(tool_name):
            self.has_turn_read_tool = True
        if tool_name in ALL_TRACKER_TOOL_NAMES:
            self.has_turn_tracker_write = True
            self.has_tracker_tool = True
        elif is_work_tool_name(tool_name):
            self.has_turn_work_tool = True

    def apply_tool_use(self, tool_name: str, tool_use_id: str, all_input_fields: dict[str, object]) -> None:
        if tool_name == TODO_WRITE_TOOL_NAME:
            all_todo_entries = all_input_fields.get(TODOS_KEY)
            is_merge = all_input_fields.get(TODO_MERGE_KEY) is True and self.latest_items is not None
            self.latest_items = (
                merged_todo_items(self.latest_items or [], all_todo_entries) if is_merge else _todo_items(all_todo_entries)
            )
            return
        if tool_name == TASK_CREATE_TOOL_NAME:
            self.subject_by_tool_use_id[tool_use_id] = str(all_input_fields.get(TASK_SUBJECT_KEY, ""))
            self.description_by_tool_use_id[tool_use_id] = str(all_input_fields.get(TASK_DESCRIPTION_KEY, ""))
            return
        if tool_name == TASK_UPDATE_TOOL_NAME:
            self.apply_task_update(all_input_fields, tool_use_id)

    def apply_task_update(self, all_input_fields: dict[str, object], tool_use_id: str) -> None:
        task_id = str(all_input_fields.get(TASK_UPDATE_ID_KEY, ""))
        new_status = all_input_fields.get(TASK_STATUS_KEY)
        if task_id in self.created_by_id and new_status:
            self.created_by_id[task_id] = self.created_by_id[task_id]._replace(status=str(new_status))
        self.task_edit_by_tool_use_id[tool_use_id] = (
            task_id,
            all_input_fields.get(TASK_SUBJECT_KEY),
            all_input_fields.get(TASK_DESCRIPTION_KEY),
        )

    def drop_refused_question(self, all_block_fields: dict[str, object]) -> None:
        question_call_id = str(all_block_fields.get(TOOL_USE_ID_KEY))
        is_dismissed_by_user = USER_DISMISSAL_TEXT in _result_text(all_block_fields)
        is_refused = bool(all_block_fields.get(TOOL_RESULT_IS_ERROR_KEY)) and not is_dismissed_by_user
        if is_refused and question_call_id in self.turn_question_call_ids:
            self.turn_question_call_ids.remove(question_call_id)
            self.has_turn_question_tool = bool(self.turn_question_call_ids)

    def apply_tool_result(self, all_block_fields: dict[str, object]) -> None:
        self.drop_refused_question(all_block_fields)
        task_edit = self.task_edit_by_tool_use_id.pop(str(all_block_fields.get(TOOL_USE_ID_KEY)), None)
        if task_edit is not None and not all_block_fields.get(TOOL_RESULT_IS_ERROR_KEY):
            edited_id, new_subject, new_description = task_edit
            edited_item = self.created_by_id.get(edited_id)
            if edited_item is not None:
                self.created_by_id[edited_id] = edited_item._replace(
                    subject=new_subject if isinstance(new_subject, str) and new_subject else edited_item.subject,
                    description=new_description if isinstance(new_description, str) else edited_item.description,
                )
        created_subject = self.subject_by_tool_use_id.pop(str(all_block_fields.get(TOOL_USE_ID_KEY)), None)
        created_description = self.description_by_tool_use_id.pop(str(all_block_fields.get(TOOL_USE_ID_KEY)), "")
        created_match = re.search(TASK_CREATED_PATTERN, _result_text(all_block_fields))
        if created_subject is None or created_match is None:
            return
        created_id = created_match.group(CREATED_TASK_ID_GROUP_INDEX)
        self.created_by_id[created_id] = TaskItem(created_id, created_subject, PENDING_STATUS, created_description)

    def items(self) -> list[TaskItem] | None:
        return self._joined_items(self.plan_items)

    def shown_items(self) -> list[TaskItem] | None:
        """Return the items as ``items`` does, without the carried desktop plan items the newest list leaves out."""
        all_own_plan_items = None if self.plan_items is None else self.plan_items[: self.own_plan_count]
        return self._joined_items(all_own_plan_items)

    def carried_items(self) -> list[TaskItem]:
        """Return the unfinished desktop plan items that a later list left out, in the order they were carried."""
        return (self.plan_items or [])[self.own_plan_count :]

    def _joined_items(self, all_plan_items: list[TaskItem] | None) -> list[TaskItem] | None:
        all_sources = [
            list(self.created_by_id.values()) if self.created_by_id else None,
            self.latest_items,
            all_plan_items,
        ]
        all_present_sources = [each_source for each_source in all_sources if each_source is not None]
        if not all_present_sources:
            return None
        return [each_item for each_source in all_present_sources for each_item in each_source]


def replayed_transcript(transcript_path: object) -> TranscriptReplay:
    """Fold every transcript record into one replay of the task list and the current turn."""
    replay = TranscriptReplay()
    for each_record in _transcript_records(transcript_path):
        replay.apply_record(each_record)
    return replay
