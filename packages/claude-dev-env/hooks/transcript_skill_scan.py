"""Find a skill invocation after the last transcript compaction.

A reader gives a large transcript's lines newest first, so a recent invocation answers without reading the whole file.

It also lists the tool calls made since the last user prompt, each with whether its result came back without an error.
"""

from __future__ import annotations

import io
import json
import re
from collections.abc import Callable, Collection, Iterable, Iterator
from io import SEEK_END
from typing import BinaryIO, NamedTuple

from hooks_constants.transcript_skill_scan_constants import (
    ALL_ANTIGRAVITY_READ_PATH_KEYS,
    ALL_LINE_BREAK_BYTES,
    ALL_WHOLE_FILE_BYTE_OFFSETS,
    ANTIGRAVITY_BYTE_OFFSET_KEY,
    ANTIGRAVITY_CHECKPOINT_TYPE,
    ANTIGRAVITY_END_LINE_KEY,
    ANTIGRAVITY_PLANNER_RESPONSE_TYPE,
    ANTIGRAVITY_RESULT_DONE_STATUS,
    ANTIGRAVITY_RESULT_TYPE,
    ANTIGRAVITY_START_LINE_KEY,
    ANTIGRAVITY_STATUS_FIELD,
    ANTIGRAVITY_STEP_INDEX_FIELD,
    ANTIGRAVITY_TOOL_ARGS_FIELD,
    ANTIGRAVITY_TOOL_CALLS_FIELD,
    ASSISTANT_ENTRY_TYPE,
    ALL_BACKGROUND_SHELL_TOOL_NAMES,
    ATTACHMENT_ENTRY_TYPE,
    ATTACHMENT_FIELD,
    CARRIAGE_RETURN_BYTE,
    COMPACT_BOUNDARY_SUBTYPE,
    FORWARD_COPY_BYTE_CAP,
    IS_ERROR_FIELD,
    META_ENTRY_FIELD,
    MOVED_TO_BACKGROUND_RESULT_PATTERN,
    NEWLINE_BYTE,
    ORIGIN_FIELD,
    ORIGIN_KIND_FIELD,
    QUEUED_COMMAND_ATTACHMENT_TYPE,
    QUEUED_COMMAND_PROMPT_FIELD,
    ALL_WHOLE_FILE_READ_OFFSETS,
    POSIX_PATH_SEPARATOR,
    READ_FILE_PATH_INPUT_KEY,
    READ_LIMIT_INPUT_KEY,
    READ_OFFSET_INPUT_KEY,
    READ_TOOL_NAME,
    RESULT_TEXT_FIELD,
    RESULT_TEXT_SEPARATOR,
    RUN_IN_BACKGROUND_INPUT_KEY,
    SKILL_TOOL_NAME,
    TASK_NOTIFICATION_ORIGIN_KIND,
    TASK_NOTIFICATION_ANY_STATUS_PATTERN,
    TASK_NOTIFICATION_CLOSING_TAG,
    TASK_NOTIFICATION_COMPLETED_STATUS_PATTERN,
    TASK_NOTIFICATION_EXIT_ZERO_ENDING_PATTERN,
    TASK_NOTIFICATION_OPENING_TAG,
    TASK_NOTIFICATION_SUMMARY_OPENING_TAG,
    TASK_NOTIFICATION_TOOL_USE_ID_PATTERN,
    TOOL_RESULT_BLOCK_TYPE,
    TOOL_RESULT_SCAN_TEXT,
    TRANSCRIPT_BLOCK_BYTES,
    TRANSCRIPT_LINE_BYTE_CAP,
    TOOL_USE_BLOCK_TYPE,
    TOOL_USE_ID_FIELD,
    USER_ENTRY_TYPE,
    WINDOWS_PATH_SEPARATOR,
)


class TranscriptToolCall(NamedTuple):
    """One tool call in a transcript: its name, its input, and whether its result came back without an error."""

    name: str
    tool_input: dict[str, object]
    succeeded: bool


def _user_command_text(all_entry_fields: dict[str, object]) -> str | None:
    message = all_entry_fields.get("message")
    if all_entry_fields.get("type") != USER_ENTRY_TYPE or not isinstance(message, dict):
        return None
    content = message.get("content")
    return content if isinstance(content, str) else None


def _named_skill_inputs(
    all_entry_fields: dict[str, object],
    skill_names: Collection[str],
) -> Iterator[dict[str, object]]:
    for each_block in _named_skill_blocks(all_entry_fields, skill_names):
        skill_input = each_block["input"]
        if isinstance(skill_input, dict):
            yield skill_input


def _named_skill_blocks(
    all_entry_fields: dict[str, object],
    skill_names: Collection[str],
) -> Iterator[dict[str, object]]:
    message = all_entry_fields.get("message")
    if all_entry_fields.get("type") != ASSISTANT_ENTRY_TYPE or not isinstance(message, dict):
        return
    content = message.get("content")
    if not isinstance(content, list):
        return
    for each_block in content:
        if not isinstance(each_block, dict) or each_block.get("type") != TOOL_USE_BLOCK_TYPE:
            continue
        if each_block.get("name") != SKILL_TOOL_NAME or not isinstance(each_block.get("input"), dict):
            continue
        invoked_name = each_block["input"].get("skill")
        if isinstance(invoked_name, str) and any(
            invoked_name == name or invoked_name.endswith(":" + name)
            for name in skill_names
        ):
            yield each_block


def _invokes_skill(
    all_entry_fields: dict[str, object],
    skill_names: Collection[str],
    slash_command_markers: Collection[str],
) -> bool:
    command_text = _user_command_text(all_entry_fields)
    if command_text is not None:
        return any(marker in command_text for marker in slash_command_markers)
    return next(_named_skill_inputs(all_entry_fields, skill_names), None) is not None


def _invokes_skill_with_success(
    all_entry_fields: dict[str, object],
    skill_names: Collection[str],
    slash_command_markers: Collection[str],
    all_succeeded_ids: set[object] | None,
) -> bool:
    command_text = _user_command_text(all_entry_fields)
    if command_text is not None:
        return any(marker in command_text for marker in slash_command_markers)
    return any(
        all_succeeded_ids is None or each_block.get("id") in all_succeeded_ids
        for each_block in _named_skill_blocks(all_entry_fields, skill_names)
    )


def _parsed_entry(each_line: str) -> dict[str, object] | None:
    try:
        all_entry_fields = json.loads(each_line)
    except json.JSONDecodeError:
        return None
    return all_entry_fields if isinstance(all_entry_fields, dict) else None


def _is_compaction_boundary(all_entry_fields: dict[str, object]) -> bool:
    return (
        all_entry_fields.get("subtype") == COMPACT_BOUNDARY_SUBTYPE
        or all_entry_fields.get("type") == ANTIGRAVITY_CHECKPOINT_TYPE
    )


def _relevant_entry(each_line: str, skill_names: Collection[str]) -> dict[str, object] | None:
    if (
        not any(name in each_line for name in skill_names)
        and COMPACT_BOUNDARY_SUBTYPE not in each_line
        and ANTIGRAVITY_CHECKPOINT_TYPE not in each_line
    ):
        return None
    return _parsed_entry(each_line)


def _tool_result_entry(each_line: str) -> dict[str, object]:
    if TOOL_RESULT_SCAN_TEXT not in each_line:
        return {}
    return _parsed_entry(each_line) or {}


def skill_invocation_status(
    all_transcript_lines: Iterable[str],
    skill_names: Collection[str],
    slash_command_markers: Collection[str],
) -> tuple[bool, bool]:
    """Report whether the skill was ever invoked and whether it is loaded now.

    Args:
        all_transcript_lines: JSON transcript entries, one per line.
        skill_names: Accepted skill names, with plugin prefixes accepted.
        slash_command_markers: Accepted user command tags.

    Returns:
        Whether any entry invoked the skill, and whether an invocation follows
        the last compact boundary.
    """
    was_invoked = False
    loaded = False
    for each_line in all_transcript_lines:
        all_entry_fields = _relevant_entry(each_line, skill_names)
        if all_entry_fields is not None:
            loaded = not _is_compaction_boundary(all_entry_fields) and (
                loaded or _invokes_skill(all_entry_fields, skill_names, slash_command_markers)
            )
            was_invoked = was_invoked or loaded
    return was_invoked, loaded


def is_skill_loaded_after_last_compaction(
    all_transcript_lines: Iterable[str],
    skill_names: Collection[str],
    slash_command_markers: Collection[str],
) -> bool:
    """Return whether a matching invocation follows the last compact boundary.

    Args:
        all_transcript_lines: JSON transcript entries, one per line.
        skill_names: Accepted skill names, with plugin prefixes accepted.
        slash_command_markers: Accepted user command tags.
    """
    return skill_invocation_status(all_transcript_lines, skill_names, slash_command_markers)[1]


def _normalized_path(file_path: str) -> str:
    return file_path.replace(WINDOWS_PATH_SEPARATOR, POSIX_PATH_SEPARATOR).casefold()


def _decoded_antigravity_arg(raw_value: object) -> object:
    if not isinstance(raw_value, str):
        return raw_value
    try:
        return json.loads(raw_value)
    except json.JSONDecodeError:
        return raw_value


def _antigravity_done_step_index(each_line: str) -> int | None:
    if ANTIGRAVITY_RESULT_TYPE not in each_line or ANTIGRAVITY_RESULT_DONE_STATUS not in each_line:
        return None
    all_entry_fields = _parsed_entry(each_line)
    if all_entry_fields is None:
        return None
    if (
        all_entry_fields.get("type") != ANTIGRAVITY_RESULT_TYPE
        or all_entry_fields.get(ANTIGRAVITY_STATUS_FIELD) != ANTIGRAVITY_RESULT_DONE_STATUS
    ):
        return None
    step_index = all_entry_fields.get(ANTIGRAVITY_STEP_INDEX_FIELD)
    return step_index if isinstance(step_index, int) and not isinstance(step_index, bool) else None


def _is_whole_antigravity_skill_read(
    all_call_fields: dict[str, object],
    all_folded_suffixes: tuple[str, ...],
) -> bool:
    tool_name = all_call_fields.get("name")
    path_key = ALL_ANTIGRAVITY_READ_PATH_KEYS.get(tool_name) if isinstance(tool_name, str) else None
    raw_args = all_call_fields.get(ANTIGRAVITY_TOOL_ARGS_FIELD)
    if path_key is None or not isinstance(raw_args, dict):
        return False
    file_path = _decoded_antigravity_arg(raw_args.get(path_key))
    if not isinstance(file_path, str):
        return False
    if _decoded_antigravity_arg(raw_args.get(ANTIGRAVITY_END_LINE_KEY)) is not None:
        return False
    byte_offset = _decoded_antigravity_arg(raw_args.get(ANTIGRAVITY_BYTE_OFFSET_KEY))
    start_line = _decoded_antigravity_arg(raw_args.get(ANTIGRAVITY_START_LINE_KEY))
    if isinstance(byte_offset, bool) or byte_offset not in ALL_WHOLE_FILE_BYTE_OFFSETS:
        return False
    if isinstance(start_line, bool) or start_line not in ALL_WHOLE_FILE_READ_OFFSETS:
        return False
    return _normalized_path(file_path).endswith(all_folded_suffixes)


def _reads_whole_antigravity_skill_file(
    all_entry_fields: dict[str, object],
    all_folded_suffixes: tuple[str, ...],
    all_done_step_indices: set[int],
) -> bool:
    if all_entry_fields.get("type") != ANTIGRAVITY_PLANNER_RESPONSE_TYPE:
        return False
    base_step = all_entry_fields.get(ANTIGRAVITY_STEP_INDEX_FIELD)
    all_tool_calls = all_entry_fields.get(ANTIGRAVITY_TOOL_CALLS_FIELD)
    if not isinstance(base_step, int) or isinstance(base_step, bool) or not isinstance(all_tool_calls, list):
        return False
    return any(
        isinstance(each_call, dict)
        and (base_step + 1 + each_offset) in all_done_step_indices
        and _is_whole_antigravity_skill_read(each_call, all_folded_suffixes)
        for each_offset, each_call in enumerate(all_tool_calls)
    )


def _reads_whole_skill_file(
    all_entry_fields: dict[str, object],
    all_folded_suffixes: tuple[str, ...],
    all_succeeded_ids: set[object],
) -> bool:
    for each_id, each_name, each_input in _tool_use_calls(all_entry_fields):
        file_path = each_input.get(READ_FILE_PATH_INPUT_KEY)
        if each_name != READ_TOOL_NAME or each_id not in all_succeeded_ids or not isinstance(file_path, str):
            continue
        if each_input.get(READ_LIMIT_INPUT_KEY) is not None:
            continue
        if each_input.get(READ_OFFSET_INPUT_KEY) not in ALL_WHOLE_FILE_READ_OFFSETS:
            continue
        if _normalized_path(file_path).endswith(all_folded_suffixes):
            return True
    return False


def is_skill_loaded_newest_first(
    all_lines_newest_first: Iterable[str],
    skill_names: Collection[str],
    slash_command_markers: Collection[str],
    all_skill_file_suffixes: Collection[str] = (),
    stops_at_compaction: bool = True,
) -> bool:
    """Return whether a matching invocation follows the last compact boundary, or any load when ``stops_at_compaction`` is False, reading the newest line first.

    ::

        newest first: load, ..., compact boundary   -> True
        newest first: compact boundary, ..., load   -> False
        no load and no compact boundary             -> False
        newest first: result, Read of .../pr-lifecycle/SKILL.md   -> True, with "/pr-lifecycle/SKILL.md" a suffix
        the same Read with a limit, an offset past 1, an error result, or no result -> False
        newest first: compact boundary, ..., load, with stops_at_compaction False  -> True
        newest first: error result, Skill call with that id, stops_at_compaction False -> False
        a Skill call with no result yet, stops_at_compaction False                   -> False

    By default the first load or compact boundary met decides, and with no
    skill file suffixes the answer equals ``is_skill_loaded_after_last_compaction``
    on the same lines in file order. With ``stops_at_compaction`` False, any
    load in the lines decides, and a Skill call counts only once a newer tool
    result carries its id with no ``is_error``. A ``Read`` call counts as a load when its
    ``file_path``, with backslashes read as slashes, ends with one of
    ``all_skill_file_suffixes``, it sets no ``limit`` and no ``offset`` past
    line 1, and a newer tool result carries its id with no ``is_error``. An
    Antigravity ``PLANNER_RESPONSE`` ``read_file`` or ``view_file`` call counts
    the same way when its paired ``GENERIC`` step has status ``DONE``, and an
    Antigravity ``CHECKPOINT`` entry ends the scan as a compact boundary does.
    The ending is compared in any letter case, but only a line that holds a
    skill name as written is read for a call, so the path must hold the name
    in that case. Every tool result line is read for its id.
    A subagent or Antigravity session with no Skill tool loads a skill that way.

    Args:
        all_lines_newest_first: JSON transcript entries, one per line, newest first.
        skill_names: Accepted skill names, with plugin prefixes accepted.
        slash_command_markers: Accepted user command tags.
        all_skill_file_suffixes: Path endings of the skill's own file that a
            whole-file ``Read`` of counts as a load, such as
            ``/pr-lifecycle/SKILL.md``. Empty counts no ``Read``.
        stops_at_compaction: When False, compact boundaries and Antigravity
            checkpoints are passed over, so a load anywhere in the session counts.
    """
    all_folded_suffixes = tuple(_normalized_path(each_suffix) for each_suffix in all_skill_file_suffixes)
    all_succeeded_ids: set[object] = set()
    all_done_step_indices: set[int] = set()
    for each_line in all_lines_newest_first:
        if all_folded_suffixes:
            done_step = _antigravity_done_step_index(each_line)
            if done_step is not None:
                all_done_step_indices.add(done_step)
        all_entry_fields = _relevant_entry(each_line, skill_names)
        if all_entry_fields is None:
            all_succeeded_ids.update(_succeeded_result_ids(_tool_result_entry(each_line)))
            continue
        if _is_compaction_boundary(all_entry_fields):
            if stops_at_compaction:
                return False
            continue
        all_succeeded_ids.update(_succeeded_result_ids(all_entry_fields))
        required_result_ids = None if stops_at_compaction else all_succeeded_ids
        if _invokes_skill_with_success(all_entry_fields, skill_names, slash_command_markers, required_result_ids):
            return True
        if not all_folded_suffixes:
            continue
        if _reads_whole_skill_file(all_entry_fields, all_folded_suffixes, all_succeeded_ids):
            return True
        if _reads_whole_antigravity_skill_file(all_entry_fields, all_folded_suffixes, all_done_step_indices):
            return True
    return False


def _always_reads() -> bool:
    return True


def _notes_nothing() -> None:
    return None


class ScanCaps(NamedTuple):
    """The byte caps a newest-first read holds to, and what it calls when one is passed.

    ::

        a line over line_byte_cap                      -> the read stops; on_cap_passed runs once
        a copied stream over forward_copy_byte_cap     -> no lines; on_cap_passed runs once
    """

    line_byte_cap: int = TRANSCRIPT_LINE_BYTE_CAP
    forward_copy_byte_cap: int = FORWARD_COPY_BYTE_CAP
    on_cap_passed: Callable[[], None] = _notes_nothing


def _block_ending_at(
    transcript: BinaryIO, end: int, block_size: int
) -> tuple[int, bytes]:
    start = max(0, end - block_size)
    transcript.seek(start)
    block = transcript.read(end - start)
    if start > 0 and block.startswith(NEWLINE_BYTE):
        transcript.seek(start - 1)
        if transcript.read(1) == CARRIAGE_RETURN_BYTE:
            return start - 1, CARRIAGE_RETURN_BYTE + block
    return start, block


def _blocks_newest_first(
    transcript: BinaryIO, block_size: int, keeps_reading: Callable[[], bool]
) -> Iterator[tuple[int, bytes]]:
    end = transcript.seek(0, SEEK_END)
    while end > 0 and keeps_reading():
        end, block = _block_ending_at(transcript, end, block_size)
        yield end, block


def _block_pieces(block: bytes) -> list[bytes]:
    all_pieces = block.splitlines()
    if block.endswith(ALL_LINE_BREAK_BYTES):
        all_pieces.append(b"")
    return all_pieces


def _complete_lines(
    all_pieces: list[bytes], all_newer_parts: list[bytes], is_file_end: bool
) -> list[bytes]:
    newest_line = all_pieces[-1] + b"".join(reversed(all_newer_parts))
    all_older_lines = list(reversed(all_pieces[1:-1]))
    return (
        [newest_line, *all_older_lines]
        if newest_line or not is_file_end
        else all_older_lines
    )


def _lines_within_cap(
    all_lines: list[bytes], may_pass_cap: bool, caps: ScanCaps
) -> tuple[list[bytes], bool]:
    if not may_pass_cap:
        return all_lines, True
    for each_index, each_line in enumerate(all_lines):
        if len(each_line) > caps.line_byte_cap:
            return all_lines[:each_index], False
    return all_lines, True


def _byte_lines_newest_first(
    transcript: BinaryIO,
    block_size: int,
    keeps_reading: Callable[[], bool],
    caps: ScanCaps,
) -> Iterator[bytes]:
    all_newer_parts: list[bytes] = []
    newer_byte_count = 0
    is_file_end = True
    oldest_start = 0
    for each_start, each_block in _blocks_newest_first(
        transcript, block_size, keeps_reading
    ):
        oldest_start = each_start
        all_pieces = _block_pieces(each_block)
        is_within_cap = True
        if len(all_pieces) > 1:
            all_lines = _complete_lines(all_pieces, all_newer_parts, is_file_end)
            may_pass_cap = len(each_block) + newer_byte_count > caps.line_byte_cap
            all_lines, is_within_cap = _lines_within_cap(all_lines, may_pass_cap, caps)
            yield from all_lines
            is_file_end, all_newer_parts, newer_byte_count = False, [], 0
        all_newer_parts.append(all_pieces[0])
        newer_byte_count += len(all_pieces[0])
        if not is_within_cap or newer_byte_count > caps.line_byte_cap:
            caps.on_cap_passed()
            return
    oldest_line = b"".join(reversed(all_newer_parts))
    if oldest_start == 0 and (oldest_line or not is_file_end):
        yield oldest_line


def _open_line_byte_count(block: bytes, earlier_open_byte_count: int) -> int:
    last_break = max(block.rfind(NEWLINE_BYTE), block.rfind(CARRIAGE_RETURN_BYTE))
    return (
        earlier_open_byte_count + len(block)
        if last_break < 0
        else len(block) - last_break - 1
    )


def _forward_copy(
    transcript: BinaryIO,
    block_size: int,
    keeps_reading: Callable[[], bool],
    caps: ScanCaps,
) -> BinaryIO:
    copy = io.BytesIO()
    open_line_byte_count = 0
    while keeps_reading():
        block = transcript.read(block_size)
        if not block:
            return copy
        open_line_byte_count = _open_line_byte_count(block, open_line_byte_count)
        is_over_copy_cap = copy.tell() + len(block) > caps.forward_copy_byte_cap
        if is_over_copy_cap or open_line_byte_count > caps.line_byte_cap:
            caps.on_cap_passed()
            break
        copy.write(block)
    return io.BytesIO()


def _seeks_to_end(transcript: BinaryIO) -> bool:
    if not transcript.seekable():
        return False
    try:
        transcript.seek(0, SEEK_END)
    except OSError:
        return False
    return True


def _seekable_byte_lines(
    transcript: BinaryIO,
    block_size: int,
    keeps_reading: Callable[[], bool],
    caps: ScanCaps,
) -> Iterator[bytes]:
    if not _seeks_to_end(transcript):
        transcript = _forward_copy(transcript, block_size, keeps_reading, caps)
    yield from _byte_lines_newest_first(transcript, block_size, keeps_reading, caps)


def transcript_lines_newest_first(
    transcript: BinaryIO,
    encoding: str,
    errors: str,
    block_size: int = TRANSCRIPT_BLOCK_BYTES,
    keeps_reading: Callable[[], bool] = _always_reads,
    caps: ScanCaps | None = None,
) -> Iterator[str]:
    """Yield each line of a binary transcript, newest first, split where text mode splits it.

    ::

        b"one\\ntwo\\r\\nthree\\rfour"   -> "four", "three", "two", "one"

    ``\\n``, ``\\r\\n`` and a lone ``\\r`` end lines. A no from ``keeps_reading``, or a passed
    cap, stops the reader. A transcript that cannot seek to its end is copied forward first.

    Args:
        transcript: The transcript opened in binary mode.
        encoding: The text encoding of the transcript.
        errors: The decode errors policy, such as ``"replace"``.
        block_size: The bytes read from the file at a time.
        keeps_reading: Whether the reader may read one more block.
        caps: The byte caps, or None for the default ``ScanCaps()``.
    """
    scan_caps = ScanCaps() if caps is None else caps
    all_byte_lines = _seekable_byte_lines(
        transcript, block_size, keeps_reading, scan_caps
    )
    return (each_line.decode(encoding, errors) for each_line in all_byte_lines)


def _is_user_prompt(all_entry_fields: dict[str, object]) -> bool:
    message = all_entry_fields.get("message")
    if all_entry_fields.get("type") != USER_ENTRY_TYPE or all_entry_fields.get(META_ENTRY_FIELD):
        return False
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return True
    return isinstance(content, list) and not any(
        isinstance(each_block, dict) and each_block.get("type") == TOOL_RESULT_BLOCK_TYPE
        for each_block in content
    )


def is_skill_loaded_since_last_prompt(
    all_transcript_lines: Iterable[str],
    skill_names: Collection[str],
    slash_command_markers: Collection[str],
) -> bool:
    """Return whether a matching invocation follows the last user prompt and compact boundary.

    ::

        prompt, Skill verify, tool result, skill body   -> True
        prompt, Skill verify, tool result with is_error -> False
        prompt, Skill verify, no tool result yet        -> False
        prompt, Skill verify, prompt                    -> False
        prompt carrying the /verify command marker      -> True
        prompt with the marker, compact boundary        -> False

    A Skill call counts once its tool result comes back without an error, so a
    refused load leaves the skill unloaded. A tool result and a meta entry, such
    as the skill body, leave the turn open.

    Args:
        all_transcript_lines: JSON transcript entries, one per line.
        skill_names: Accepted skill names, with plugin prefixes accepted.
        slash_command_markers: Accepted user command tags.
    """
    loaded = False
    all_pending_ids: set[object] = set()
    for each_line in all_transcript_lines:
        all_entry_fields = _parsed_entry(each_line)
        if all_entry_fields is None:
            continue
        if _is_compaction_boundary(all_entry_fields) or _is_user_prompt(all_entry_fields):
            loaded = False
            all_pending_ids = set()
        command_text = _user_command_text(all_entry_fields)
        if command_text is not None:
            loaded = loaded or any(marker in command_text for marker in slash_command_markers)
        all_pending_ids.update(
            each_block["id"]
            for each_block in _named_skill_blocks(all_entry_fields, skill_names)
            if each_block.get("id") is not None
        )
        loaded = loaded or bool(all_pending_ids & _succeeded_result_ids(all_entry_fields))
    return loaded


def _content_blocks(all_entry_fields: dict[str, object], entry_type: str) -> list[dict[str, object]]:
    message = all_entry_fields.get("message")
    if all_entry_fields.get("type") != entry_type or not isinstance(message, dict):
        return []
    content = message.get("content")
    return [each_block for each_block in (content if isinstance(content, list) else []) if isinstance(each_block, dict)]


def _tool_use_calls(all_entry_fields: dict[str, object]) -> list[tuple[object, str, dict[str, object]]]:
    all_tool_use_calls: list[tuple[object, str, dict[str, object]]] = []
    for each_block in _content_blocks(all_entry_fields, ASSISTANT_ENTRY_TYPE):
        tool_name = each_block.get("name")
        tool_input = each_block.get("input")
        if each_block.get("type") == TOOL_USE_BLOCK_TYPE and isinstance(tool_name, str):
            all_tool_use_calls.append((each_block.get("id"), tool_name, tool_input if isinstance(tool_input, dict) else {}))
    return all_tool_use_calls


def _succeeded_result_ids(all_entry_fields: dict[str, object]) -> set[object]:
    return {
        each_block.get(TOOL_USE_ID_FIELD)
        for each_block in _content_blocks(all_entry_fields, USER_ENTRY_TYPE)
        if each_block.get("type") == TOOL_RESULT_BLOCK_TYPE and each_block.get(IS_ERROR_FIELD) is not True
    }


def _queued_command(all_entry_fields: dict[str, object]) -> dict[str, object] | None:
    attachment = all_entry_fields.get(ATTACHMENT_FIELD)
    if all_entry_fields.get("type") != ATTACHMENT_ENTRY_TYPE or not isinstance(attachment, dict):
        return None
    return attachment if attachment.get("type") == QUEUED_COMMAND_ATTACHMENT_TYPE else None


def _is_task_notification_origin(all_fields: dict[str, object]) -> bool:
    origin = all_fields.get(ORIGIN_FIELD)
    return isinstance(origin, dict) and origin.get(ORIGIN_KIND_FIELD) == TASK_NOTIFICATION_ORIGIN_KIND


def _task_notification_text(all_entry_fields: dict[str, object]) -> str | None:
    queued_command = _queued_command(all_entry_fields)
    if queued_command is not None:
        if not _is_task_notification_origin(queued_command):
            return None
        queued_text = queued_command.get(QUEUED_COMMAND_PROMPT_FIELD)
        return queued_text if isinstance(queued_text, str) else ""
    if not _is_task_notification_origin(all_entry_fields):
        return None
    return _user_command_text(all_entry_fields) or ""


def _result_block_text(result_content: object) -> str:
    if isinstance(result_content, str):
        return result_content
    all_parts = result_content if isinstance(result_content, list) else []
    return RESULT_TEXT_SEPARATOR.join(
        each_part[RESULT_TEXT_FIELD]
        for each_part in all_parts
        if isinstance(each_part, dict) and isinstance(each_part.get(RESULT_TEXT_FIELD), str)
    )


def _moved_to_background_result_ids(all_entry_fields: dict[str, object]) -> set[object]:
    return {
        each_block.get(TOOL_USE_ID_FIELD)
        for each_block in _content_blocks(all_entry_fields, USER_ENTRY_TYPE)
        if each_block.get("type") == TOOL_RESULT_BLOCK_TYPE
        and re.search(MOVED_TO_BACKGROUND_RESULT_PATTERN, _result_block_text(each_block.get("content"))) is not None
    }


def _background_ids_finished_without_error(notification_text: str) -> set[object]:
    """Return the tool use id of a notice that reports exit code 0, as a set of one, else an empty set.

    ::

        one notice, status completed, summary ends "(exit code 0)"   -> {its id}
        one notice, status failed, summary ends "(exit code 3)"      -> {}
        two notices in one text, either outcome                      -> {}
        a failed notice whose summary quotes "(exit code 0)"         -> {}
        a failed notice whose summary quotes a whole passing notice  -> {}

    The harness writes the id and the status before the summary, and the exit
    code as the last words of the summary. The summary also quotes the
    command's description, which the agent wrote, so only the text before the
    summary and the very end of the notice are read.
    """
    if (
        notification_text.count(TASK_NOTIFICATION_OPENING_TAG) != 1
        or notification_text.count(TASK_NOTIFICATION_CLOSING_TAG) != 1
    ):
        return set()
    harness_header = notification_text.partition(TASK_NOTIFICATION_SUMMARY_OPENING_TAG)[0]
    all_tool_use_ids = re.findall(TASK_NOTIFICATION_TOOL_USE_ID_PATTERN, harness_header)
    if (
        len(all_tool_use_ids) != 1
        or len(re.findall(TASK_NOTIFICATION_ANY_STATUS_PATTERN, harness_header)) != 1
        or re.search(TASK_NOTIFICATION_COMPLETED_STATUS_PATTERN, harness_header) is None
        or re.search(TASK_NOTIFICATION_EXIT_ZERO_ENDING_PATTERN, notification_text) is None
    ):
        return set()
    return set(all_tool_use_ids)


def tool_calls_since_last_prompt(all_transcript_lines: Iterable[str]) -> list[TranscriptToolCall]:
    """Return the tool calls after the last user prompt, in order, each marked by whether it succeeded.

    ::

        prompt, reply call, its result without an error  -> [reply succeeded]
        prompt, reply call, its result with is_error     -> [reply failed]
        prompt, resolve call with no result yet          -> [resolve failed]
        reply call and result, then a new prompt         -> []
        reply call and result, then a queued prompt      -> []
        background call, started                          -> [call failed]
        background call, notice of exit code 0            -> [call succeeded]
        background call, notice of exit code 3            -> [call failed]
        shell call whose result is the harness's own line -> [call failed] until its notice
        any other call whose result holds those words     -> [call succeeded]

    A hook that denies a call leaves an errored result, so a denied call does
    not count as a success. A tool result leaves the turn open. A background
    task notice is no user prompt, so it leaves the turn open too, whether it
    is a user entry or a queued command attachment. Any other queued command
    attachment, such as a prompt the user sent mid-turn, ends the turn as a
    user prompt does. A call runs in the background when its
    ``run_in_background`` input is truthy, or when it is a ``Bash`` or
    ``PowerShell`` call whose result holds a line the harness writes for a
    command in the background, starting ``Command running in background with
    ID:``, ``Command was manually backgrounded by user with ID:`` or ``Command
    did not complete within``. The same words in the result of any other tool,
    or elsewhere in a line, change nothing. Such a call succeeds only
    when the notice that names its tool use id reports a completed status
    with exit code 0.

    Args:
        all_transcript_lines: JSON transcript entries, one per line.
    """
    all_calls: list[tuple[object, str, dict[str, object]]] = []
    all_succeeded_ids: set[object] = set()
    all_finished_background_ids: set[object] = set()
    all_moved_to_background_ids: set[object] = set()
    all_entries = (each_entry for each_entry in map(_parsed_entry, all_transcript_lines) if each_entry is not None)
    for each_entry_fields in all_entries:
        notification_text = _task_notification_text(each_entry_fields)
        if notification_text is not None:
            all_finished_background_ids.update(_background_ids_finished_without_error(notification_text))
            continue
        if _is_user_prompt(each_entry_fields) or _queued_command(each_entry_fields) is not None:
            all_calls, all_succeeded_ids, all_finished_background_ids = [], set(), set()
            all_moved_to_background_ids = set()
            continue
        all_calls.extend(_tool_use_calls(each_entry_fields))
        all_succeeded_ids.update(_succeeded_result_ids(each_entry_fields))
        all_moved_to_background_ids.update(_moved_to_background_result_ids(each_entry_fields))
    return [
        TranscriptToolCall(
            each_name,
            each_input,
            each_id is not None
            and each_id in all_succeeded_ids
            and (
                each_id in all_finished_background_ids
                or not (
                    each_input.get(RUN_IN_BACKGROUND_INPUT_KEY)
                    or (each_name in ALL_BACKGROUND_SHELL_TOOL_NAMES and each_id in all_moved_to_background_ids)
                )
            ),
        )
        for each_id, each_name, each_input in all_calls
    ]
