#!/usr/bin/env python3
"""PostToolUse hook that blocks a mutating call made on an unchecked claim.

The hook reads the thinking text of the assistant message that made the call,
found in the session transcript by the call's ``tool_use_id``. When a hedged
sentence there shares a word with what the call changes, the hook blocks. A hedge
that names nothing the call changes gets a note with no decision. No message
holds any text from the thinking, because a message that echoes the thinking
back into the chat trips the model's reasoning-extraction safeguard::

    flag: The config probably lives in settings.json.   -> Write settings.json blocks
    note: The config probably lives in settings.json.   -> git push gets a note
    note: The config probably lives in settings.json.   -> Agent gets advice
    ok:   The config lives in settings.json, as read.   -> Write passes
    ok:   The config probably lives in settings.json.   -> gh pr view passes

The tool has already run, so the block reason tells the model to check the
claims the call rests on with a read-only tool and to undo the change when a
check contradicts the call. A spawn in ALL_ADVISORY_TOOL_NAMES (Agent, Task)
has also already run, so a block stops nothing there; the hook adds an
advisory as additionalContext with no decision, and asks the model to check
the claims before it acts on the agent's result.

Before a hook process sends a message, it claims the ``tool_use_id``. Any other
process that finds a hedge in the same call exits silent, so two registrations
of this hook send one message and write one blocked or advised line per call. A
process that finds no record or no hedge claims nothing, so an allowed_clean or
reasoning_unseen line can appear once per registration.

A call counts as mutating when its tool is in ALL_ALWAYS_MUTATING_TOOL_NAMES
(Write, Edit, MultiEdit, NotebookEdit, apply_patch, Agent, Task), when a
segment of its shell command runs a writing program, a git or gh write, an
in-place sed, or a PowerShell write cmdlet, or redirects output into a file,
or when an MCP tool's last name segment is in ALL_MCP_MUTATING_ACTION_NAMES or
holds a write verb as one of its words and no read verb. Shell segments come
from the quote-aware parser after every wrapper is stepped over, so
``rg 'gh pr merge' docs`` reads and ``sudo git push`` writes. A file tool writing into
the session scratchpad, outside any git checkout there, and an update of the
session's task list change none of the work. Those and every other call pass with no
log line.

Each registration of the hook writes at most one JSON line per mutating call to
DECISION_LOG_RELATIVE_PATH under the home directory: blocked, advised,
allowed_clean, or reasoning_unseen when the transcript record is missing or its
thinking text is empty. A clean or unseen call logs in every registration. A
hedged call logs and messages only in the process that wins the claim, except
when the claim file cannot be written. A blocked or advised
line names the matched hedge phrase from ALL_HEDGE_PHRASES and nothing else
from the thinking. A missing or unreadable input always allows, so the hook
never fails closed.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import sys
import time
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)

from hooks_constants.bash_post_call_dispatcher_constants import (
    POST_TOOL_USE_HOOK_EVENT_NAME,
)
from hooks_constants.claim_subject import linked_reasoning
from hooks_constants.hook_specific_output_keys import (
    HOOK_EVENT_NAME_KEY,
    HOOK_SPECIFIC_OUTPUT_KEY,
)
from hooks_constants.hook_block_logger import log_hook_block
from hooks_constants.post_tool_use_context import write_post_tool_use_context_to_stdout
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.shell_command_mutation import is_mutating_shell_command
from hooks_constants.transcript_poll import transcript_scans
from hooks_constants.verify_before_acting_constants import (
    ADVISORY_CONTEXT_TEMPLATE,
    AGENT_ID_KEY,
    AGENT_ID_PATTERN,
    AGENT_TRANSCRIPT_PATH_KEY,
    ALL_ADVISORY_TOOL_NAMES,
    ALL_ALWAYS_MUTATING_TOOL_NAMES,
    ALL_FILE_PATH_KEYS,
    ALL_MCP_MUTATING_ACTION_NAMES,
    ALL_MCP_MUTATING_VERBS,
    ALL_MCP_READ_VERBS,
    ALL_SHELL_TOOL_NAMES,
    ALL_TASK_LIST_TOOL_NAMES,
    ALLOW_EXIT_CODE,
    BLOCK_DECISION,
    BLOCK_ID_KEY,
    BLOCK_REASON_TEMPLATE,
    BLOCK_TYPE_KEY,
    CLAIM_MARKER_DIRECTORY_RELATIVE_PATH,
    CLAIM_MARKER_FILE_MODE,
    CLAIM_MARKER_MAXIMUM_AGE_SECONDS,
    CLAIM_SWEEP_INTERVAL_SECONDS,
    CLAIM_SWEEP_STAMP_NAME,
    COMMAND_KEY,
    CONTENT_KEY,
    DECISION_KEY,
    DECISION_LOG_RELATIVE_PATH,
    GIT_ENTRY_NAME,
    LOG_APPEND_MODE,
    LOG_LINE_END,
    HEDGE_PATTERN,
    LOG_HEDGE_PHRASE_KEY,
    LOG_OUTCOME_KEY,
    LOG_TIMESTAMP_KEY,
    LOG_TOOL_NAME_KEY,
    LOG_TOOL_USE_ID_KEY,
    MCP_ACTION_WORD_SPLIT_PATTERN,
    MCP_SEGMENT_SEPARATOR,
    MCP_TOOL_PREFIX,
    MESSAGE_ID_KEY,
    MESSAGE_KEY,
    OUTCOME_ADVISED,
    OUTCOME_ALLOWED_CLEAN,
    OUTCOME_BLOCKED,
    OUTCOME_REASONING_UNSEEN,
    REASON_KEY,
    SCRATCH_FILE_PATTERN,
    SCRATCH_ROOT_PATTERN,
    SUBAGENT_TRANSCRIPT_DIRECTORY_NAME,
    SUBAGENT_TRANSCRIPT_FILE_TEMPLATE,
    THINKING_BLOCK_TYPE,
    THINKING_JOINER,
    THINKING_TEXT_KEY,
    TOOL_INPUT_KEY,
    TOOL_NAME_KEY,
    TOOL_USE_BLOCK_TYPE,
    TOOL_USE_ID_KEY,
    TRANSCRIPT_DECODE_ERRORS,
    TRANSCRIPT_ENCODING,
    TRANSCRIPT_PATH_KEY,
    TRANSCRIPT_POLL_INTERVAL_SECONDS,
    TRANSCRIPT_POLL_LIMIT_SECONDS,
    UNLINKED_CONTEXT_TEMPLATE,
    WORD_SEPARATOR,
)


def _is_scratch_file(file_path: object) -> bool:
    """Return True for a file in the harness scratchpad that no git checkout under the temp root holds."""
    if not isinstance(file_path, str) or not Path(file_path).is_absolute():
        return False
    resolved_path = Path(file_path).resolve()
    if SCRATCH_FILE_PATTERN.search(resolved_path.as_posix()) is None:
        return False
    return not any(
        (each_folder / GIT_ENTRY_NAME).exists()
        for each_folder in resolved_path.parents
        if SCRATCH_ROOT_PATTERN.search(f"{each_folder.as_posix()}/")
    )


def is_mutating_call(tool_name: str, all_input_fields: dict[str, object]) -> bool:
    """Return True when the call changes the work, sends, or spawns rather than reads."""
    if tool_name in ALL_ALWAYS_MUTATING_TOOL_NAMES:
        return not any(_is_scratch_file(all_input_fields.get(each_key)) for each_key in ALL_FILE_PATH_KEYS)
    if tool_name in ALL_SHELL_TOOL_NAMES:
        command = all_input_fields.get(COMMAND_KEY)
        return isinstance(command, str) and is_mutating_shell_command(command)
    if tool_name in ALL_TASK_LIST_TOOL_NAMES:
        return False
    if tool_name.startswith(MCP_TOOL_PREFIX):
        last_segment = tool_name.rsplit(MCP_SEGMENT_SEPARATOR, maxsplit=1)[-1]
        if last_segment in ALL_MCP_MUTATING_ACTION_NAMES:
            return True
        all_action_words = {
            each_word.lower()
            for each_word in MCP_ACTION_WORD_SPLIT_PATTERN.split(last_segment)
            if each_word
        }
        return bool(all_action_words & ALL_MCP_MUTATING_VERBS) and not (
            all_action_words & ALL_MCP_READ_VERBS
        )
    return False


def _parsed_record(transcript_line: str) -> dict[str, object] | None:
    try:
        parsed_line = json.loads(transcript_line)
    except json.JSONDecodeError:
        return None
    return parsed_line if isinstance(parsed_line, dict) else None


def _message_of(all_record_fields: dict[str, object] | None) -> dict[str, object]:
    message = all_record_fields.get(MESSAGE_KEY) if all_record_fields is not None else None
    return message if isinstance(message, dict) else {}


def _content_blocks(all_record_fields: dict[str, object] | None) -> list[dict[str, object]]:
    all_content = _message_of(all_record_fields).get(CONTENT_KEY)
    if not isinstance(all_content, list):
        return []
    return [each_block for each_block in all_content if isinstance(each_block, dict)]


def _thinking_texts(all_blocks: list[dict[str, object]]) -> list[str]:
    all_thinking_values = [
        each_block.get(THINKING_TEXT_KEY)
        for each_block in all_blocks
        if each_block.get(BLOCK_TYPE_KEY) == THINKING_BLOCK_TYPE
    ]
    return [each_value for each_value in all_thinking_values if isinstance(each_value, str)]


def _tool_use_position(all_blocks: list[dict[str, object]], tool_use_id: str) -> int | None:
    for each_position, each_block in enumerate(all_blocks):
        if (
            each_block.get(BLOCK_TYPE_KEY) == TOOL_USE_BLOCK_TYPE
            and each_block.get(BLOCK_ID_KEY) == tool_use_id
        ):
            return each_position
    return None


def _earlier_thinking(all_earlier_lines: list[str], message_id: str) -> list[str]:
    all_texts: list[str] = []
    for each_line in all_earlier_lines:
        if message_id not in each_line:
            continue
        record = _parsed_record(each_line)
        if _message_of(record).get(MESSAGE_ID_KEY) == message_id:
            all_texts.extend(_thinking_texts(_content_blocks(record)))
    return all_texts


def acting_reasoning(all_transcript_lines: list[str], tool_use_id: str) -> str | None:
    """Return the thinking text of the message that made the call, or None when unfound.

    Scans from the end for the record whose ``tool_use`` block carries the id,
    then joins the thinking blocks of every earlier record sharing its
    ``message.id`` with the thinking that precedes the call in its own record.
    Only lines holding the id substring are parsed, so a long transcript stays
    inside the hook timeout.
    """
    for each_index in range(len(all_transcript_lines) - 1, -1, -1):
        transcript_line = all_transcript_lines[each_index]
        if tool_use_id not in transcript_line:
            continue
        record = _parsed_record(transcript_line)
        all_blocks = _content_blocks(record)
        tool_use_position = _tool_use_position(all_blocks, tool_use_id)
        if tool_use_position is None:
            continue
        message_id = _message_of(record).get(MESSAGE_ID_KEY)
        all_texts = (
            _earlier_thinking(all_transcript_lines[:each_index], message_id)
            if isinstance(message_id, str) and message_id
            else []
        )
        all_texts.extend(_thinking_texts(all_blocks[:tool_use_position]))
        return THINKING_JOINER.join(all_texts)
    return None


def _transcript_lines(transcript_path_value: object) -> list[str] | None:
    if not isinstance(transcript_path_value, str) or not transcript_path_value:
        return None
    try:
        transcript_text = Path(transcript_path_value).read_text(
            encoding=TRANSCRIPT_ENCODING, errors=TRANSCRIPT_DECODE_ERRORS
        )
    except (OSError, ValueError):
        return None
    return transcript_text.splitlines()


def first_hedge_phrase(reasoning: str) -> str | None:
    """Return the first hedge phrase of the reasoning, lower-cased, or None."""
    hedge_match = HEDGE_PATTERN.search(reasoning)
    if hedge_match is None:
        return None
    return WORD_SEPARATOR.join(hedge_match.group().lower().split())


def _claim_marker_directory() -> Path | None:
    try:
        return Path.home() / CLAIM_MARKER_DIRECTORY_RELATIVE_PATH
    except RuntimeError:
        return None


def _is_stale_claim_marker(marker_path: Path, oldest_kept_time: float) -> bool:
    try:
        return marker_path.stat().st_mtime < oldest_kept_time
    except OSError:
        return False


def _sweep_is_due(sweep_stamp_path: Path) -> bool:
    try:
        stamp_age = time.time() - sweep_stamp_path.stat().st_mtime
    except OSError:
        return True
    return stamp_age < 0 or stamp_age >= CLAIM_SWEEP_INTERVAL_SECONDS


def _remove_claim_marker(marker_path: Path) -> None:
    try:
        marker_path.unlink(missing_ok=True)
    except OSError:
        pass


def _remove_stale_claim_markers(marker_directory: Path) -> None:
    sweep_stamp_path = marker_directory / CLAIM_SWEEP_STAMP_NAME
    if not _sweep_is_due(sweep_stamp_path):
        return
    oldest_kept_time = time.time() - CLAIM_MARKER_MAXIMUM_AGE_SECONDS
    try:
        sweep_stamp_path.touch()
        all_markers = list(marker_directory.iterdir())
    except OSError:
        return
    for each_marker in all_markers:
        if each_marker != sweep_stamp_path and _is_stale_claim_marker(each_marker, oldest_kept_time):
            _remove_claim_marker(each_marker)


def claim_call(tool_use_id: str) -> bool:
    """Return True for the first hook process to claim the call, False for any later one.

    The claim is an exclusively created marker file named for the SHA-256 of
    the call id, so two registrations of this hook that run at once cannot
    both pass and two different ids never share a marker. Markers older than
    CLAIM_MARKER_MAXIMUM_AGE_SECONDS are swept at most once per
    CLAIM_SWEEP_INTERVAL_SECONDS. A marker directory that cannot be used lets
    the call through, so the hook never fails closed.
    """
    marker_directory = _claim_marker_directory()
    if marker_directory is None:
        return True
    marker_name = hashlib.sha256(tool_use_id.encode(TRANSCRIPT_ENCODING)).hexdigest()
    try:
        marker_directory.mkdir(parents=True, exist_ok=True)
        _remove_stale_claim_markers(marker_directory)
        marker_descriptor = os.open(
            marker_directory / marker_name,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            CLAIM_MARKER_FILE_MODE,
        )
    except FileExistsError:
        return False
    except OSError:
        return True
    os.close(marker_descriptor)
    return True


def _log_decision(
    tool_name: str, tool_use_id: object, outcome: str, hedge_phrase: str | None
) -> None:
    try:
        log_path = Path.home() / DECISION_LOG_RELATIVE_PATH
    except RuntimeError:
        return
    log_record: dict[str, object] = {
        LOG_TIMESTAMP_KEY: datetime.datetime.now().isoformat(),
        LOG_TOOL_NAME_KEY: tool_name,
        LOG_TOOL_USE_ID_KEY: tool_use_id if isinstance(tool_use_id, str) else None,
        LOG_OUTCOME_KEY: outcome,
    }
    if hedge_phrase is not None:
        log_record[LOG_HEDGE_PHRASE_KEY] = hedge_phrase
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open(LOG_APPEND_MODE, encoding=TRANSCRIPT_ENCODING) as log_file:
            log_file.write(json.dumps(log_record) + LOG_LINE_END)
    except OSError:
        pass


def _target_transcript_path(all_hook_fields: dict[str, object]) -> str | None:
    """Return the transcript path that owns this call, isolating helper calls from the parent transcript."""
    agent_transcript_path = all_hook_fields.get(AGENT_TRANSCRIPT_PATH_KEY)
    if isinstance(agent_transcript_path, str) and agent_transcript_path:
        return agent_transcript_path
    transcript_path = all_hook_fields.get(TRANSCRIPT_PATH_KEY)
    agent_id = all_hook_fields.get(AGENT_ID_KEY)
    if isinstance(agent_id, str) and agent_id:
        if not isinstance(transcript_path, str) or not transcript_path:
            return None
        if AGENT_ID_PATTERN.fullmatch(agent_id) is None:
            return None
        subagent_path = (
            Path(transcript_path).with_suffix("")
            / SUBAGENT_TRANSCRIPT_DIRECTORY_NAME
            / SUBAGENT_TRANSCRIPT_FILE_TEMPLATE.format(agent_id=agent_id)
        )
        return str(subagent_path)
    return transcript_path if isinstance(transcript_path, str) and transcript_path else None


def _call_reasoning(all_hook_fields: dict[str, object]) -> str | None:
    """Return the call's reasoning, polling to a deadline while its record is unwritten.

    PostToolUse can start before the harness appends the tool-use record, so a
    missing record gets another read on change and at the deadline.
    """
    tool_use_id = all_hook_fields.get(TOOL_USE_ID_KEY)
    if not isinstance(tool_use_id, str) or not tool_use_id:
        return None
    transcript_path = _target_transcript_path(all_hook_fields)
    for _ in transcript_scans(
        transcript_path, TRANSCRIPT_POLL_LIMIT_SECONDS, TRANSCRIPT_POLL_INTERVAL_SECONDS, time
    ):
        all_transcript_lines = _transcript_lines(transcript_path)
        if all_transcript_lines is None:
            return None
        reasoning = acting_reasoning(all_transcript_lines, tool_use_id)
        del all_transcript_lines
        if reasoning is not None:
            return reasoning
    return None


def _emit_block(tool_name: str, tool_use_id: object, hedge_phrase: str) -> None:
    block_reason = BLOCK_REASON_TEMPLATE.format(tool_name=tool_name)
    _log_decision(tool_name, tool_use_id, OUTCOME_BLOCKED, hedge_phrase)
    log_hook_block(
        Path(__file__).name,
        POST_TOOL_USE_HOOK_EVENT_NAME,
        block_reason,
        tool_name=tool_name,
    )
    block_payload = {
        DECISION_KEY: BLOCK_DECISION,
        REASON_KEY: block_reason,
        HOOK_SPECIFIC_OUTPUT_KEY: {HOOK_EVENT_NAME_KEY: POST_TOOL_USE_HOOK_EVENT_NAME},
    }
    sys.stdout.write(json.dumps(block_payload))


def _emit_advisory(tool_name: str, tool_use_id: object, hedge_phrase: str, template: str) -> None:
    _log_decision(tool_name, tool_use_id, OUTCOME_ADVISED, hedge_phrase)
    write_post_tool_use_context_to_stdout(template.format(tool_name=tool_name))


def main() -> int:
    hook_input = read_hook_input_dictionary_from_stdin()
    if hook_input is None:
        return ALLOW_EXIT_CODE
    tool_name = hook_input.get(TOOL_NAME_KEY)
    tool_input = hook_input.get(TOOL_INPUT_KEY)
    all_input_fields = tool_input if isinstance(tool_input, dict) else {}
    if not isinstance(tool_name, str) or not is_mutating_call(tool_name, all_input_fields):
        return ALLOW_EXIT_CODE
    tool_use_id = hook_input.get(TOOL_USE_ID_KEY)
    reasoning = _call_reasoning(hook_input)
    if reasoning is None or not reasoning.strip():
        _log_decision(tool_name, tool_use_id, OUTCOME_REASONING_UNSEEN, None)
        return ALLOW_EXIT_CODE
    hedge_phrase = first_hedge_phrase(reasoning)
    if hedge_phrase is None:
        _log_decision(tool_name, tool_use_id, OUTCOME_ALLOWED_CLEAN, None)
        return ALLOW_EXIT_CODE
    if isinstance(tool_use_id, str) and not claim_call(tool_use_id):
        return ALLOW_EXIT_CODE
    if tool_name in ALL_ADVISORY_TOOL_NAMES:
        _emit_advisory(tool_name, tool_use_id, hedge_phrase, ADVISORY_CONTEXT_TEMPLATE)
        return ALLOW_EXIT_CODE
    linked_phrase = first_hedge_phrase(linked_reasoning(reasoning, tool_name, all_input_fields))
    if linked_phrase is None:
        _emit_advisory(tool_name, tool_use_id, hedge_phrase, UNLINKED_CONTEXT_TEMPLATE)
        return ALLOW_EXIT_CODE
    _emit_block(tool_name, tool_use_id, linked_phrase)
    return ALLOW_EXIT_CODE


if __name__ == "__main__":
    sys.exit(main())
