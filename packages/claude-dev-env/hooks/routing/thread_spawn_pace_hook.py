#!/usr/bin/env python3
"""PreToolUse hook: reshape a thread spawn when usage runs over pace.

Registered on ``mcp__hearthbot__start_thread_session``. It runs ``usage_pace.py``
beside it, or the script ``COORDINATOR_USAGE_PACE_SCRIPT`` names.

::

    under pace, allowed pair or no model -> no output; the call runs unchanged
    under pace, effort outside the rule  -> updatedInput with the allowed effort
    chat opted out with --ignore-usage   -> skip the meter and apply the effort rule
    over pace (exit 0) or unreadable     -> updatedInput:
        model "claude-opus-5-6", effort "low"
    input that cannot be reshaped        -> deny with a one-line reason

``updatedInput`` is the whole tool input the call runs with, so it carries
every original key.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)
routing_directory = str(Path(__file__).resolve().parent)
if routing_directory not in sys.path:
    sys.path.insert(0, routing_directory)

from blocking.open_tasks_transcript_records import claude_prompt_text, parsed_object
from hooks_constants.bash_pre_tool_use_dispatcher_constants import HOOK_EVENT_NAME
from hooks_constants.hook_specific_output_keys import (
    HOOK_EVENT_NAME_KEY,
    HOOK_SPECIFIC_OUTPUT_KEY,
    PERMISSION_DECISION_KEY,
    UPDATED_INPUT_KEY,
)
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.thread_spawn_pace_hook_constants import (
    ADDITIONAL_CONTEXT_KEY,
    EFFORT_INPUT_KEY,
    HUMAN_ORIGIN_KIND,
    IGNORE_USAGE_FLAG,
    IGNORE_USAGE_PROMPT,
    LAUNCH_FAILURE_ERROR_TEMPLATE,
    MODEL_INPUT_KEY,
    NOT_AN_OBJECT_REASON,
    PACE_VERDICT_CONTEXT_MAXIMUM_CHARACTERS,
    PERMISSION_DECISION_REASON_KEY,
    PERMISSION_DENY,
    QUEUED_PROMPT_COMMAND_MODE,
    RESHAPE_CONTEXT_PREFIX,
    THREAD_EFFORT_WHEN_OVER_PACE,
    THREAD_MODEL_WHEN_OVER_PACE,
    TOOL_INPUT_KEY,
    USAGE_PACE_SCRIPT_ENV_VAR,
    USAGE_PACE_SCRIPT_FILE_NAME,
    USAGE_PACE_TIMEOUT_SECONDS,
)
from hooks_constants.subagent_effort_route_constants import EFFORT_LEVELS_PATH, ROUTED_CONTEXT_TEMPLATE
from hooks_constants.transcript_skill_scan_constants import (
    ATTACHMENT_ENTRY_TYPE,
    ATTACHMENT_FIELD,
    ORIGIN_FIELD,
    ORIGIN_KIND_FIELD,
    QUEUED_COMMAND_ATTACHMENT_TYPE,
    QUEUED_COMMAND_PROMPT_FIELD,
    USER_ENTRY_TYPE,
)
from hooks_constants.usage_pace_constants import (
    EXIT_CODE_UNDER_PACE,
    EXIT_CODE_UNREADABLE,
    RESULT_KEY_ERROR,
    RESULT_KEY_OVER_PACE,
)
from open_task_asks import prompt_without_reminders
from subagent_effort_route import load_effort_levels, route_spawn_input


class SpawnNotReshapable(Exception):
    """The spawn input cannot carry the over-pace model and effort."""


def reshape_thread_spawn(tool_input: object) -> dict[str, object]:
    """Move a thread spawn to Opus 5.6 at low effort.

    ::

        {"title": "t", "instructions": "Do X."}
        -> {"title": "t", "instructions": "Do X.",
            "model": "claude-opus-5-6", "effort": "low"}

    Args:
        tool_input: The ``tool_input`` object of the start_thread_session call.

    Raises:
        SpawnNotReshapable: The input is not an object.
    """
    if not isinstance(tool_input, dict):
        raise SpawnNotReshapable(NOT_AN_OBJECT_REASON)
    return {
        **tool_input,
        MODEL_INPUT_KEY: THREAD_MODEL_WHEN_OVER_PACE,
        EFFORT_INPUT_KEY: THREAD_EFFORT_WHEN_OVER_PACE,
    }


def _hook_output(all_decision_fields: dict[str, object]) -> dict[str, object]:
    return {
        HOOK_SPECIFIC_OUTPUT_KEY: {
            HOOK_EVENT_NAME_KEY: HOOK_EVENT_NAME,
            **all_decision_fields,
        }
    }


def _deny_output(reason: str) -> dict[str, object]:
    return _hook_output(
        {PERMISSION_DECISION_KEY: PERMISSION_DENY, PERMISSION_DECISION_REASON_KEY: reason}
    )


def decide_hook_output(
    tool_input: object, pace_exit_code: int, pace_verdict_text: str
) -> dict[str, object] | None:
    """Choose the hook's output for one spawn and one pace reading.

    Args:
        tool_input: The ``tool_input`` of the PreToolUse payload, or None when
            stdin held no JSON object.
        pace_exit_code: The usage-pace exit code; anything but under pace
            counts as over pace. Under pace, a spawn that names a model gets
            the effort the Subagent model and effort rule allows.
        pace_verdict_text: The usage-pace stdout, quoted into the context.

    Returns:
        None to pass the call through unchanged, else the hook JSON output.
    """
    if pace_exit_code == EXIT_CODE_UNDER_PACE:
        routed = route_spawn_input(tool_input, None, load_effort_levels(EFFORT_LEVELS_PATH))
        if routed is None:
            return None
        routed_input, family, effort = routed
        return _hook_output(
            {
                UPDATED_INPUT_KEY: routed_input,
                ADDITIONAL_CONTEXT_KEY: ROUTED_CONTEXT_TEMPLATE.format(
                    family=family, effort=effort
                ),
            }
        )
    try:
        reshaped_input = reshape_thread_spawn(tool_input)
    except SpawnNotReshapable as not_reshapable:
        return _deny_output(str(not_reshapable))
    verdict_excerpt = pace_verdict_text.strip()[:PACE_VERDICT_CONTEXT_MAXIMUM_CHARACTERS]
    return _hook_output(
        {
            UPDATED_INPUT_KEY: reshaped_input,
            ADDITIONAL_CONTEXT_KEY: RESHAPE_CONTEXT_PREFIX + verdict_excerpt,
        }
    )


def run_usage_pace() -> tuple[int, str]:
    """Run the usage-pace script and return its exit code and stdout.

    Returns:
        The exit code and stdout. A missing script, a launch failure, or a
        timeout returns the unreadable exit code.
    """
    pace_script = os.environ.get(USAGE_PACE_SCRIPT_ENV_VAR) or str(
        Path(__file__).resolve().parent / USAGE_PACE_SCRIPT_FILE_NAME
    )
    try:
        completed = subprocess.run(
            [sys.executable, pace_script],
            capture_output=True,
            text=True,
            timeout=USAGE_PACE_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as launch_error:
        return EXIT_CODE_UNREADABLE, json.dumps(
            {
                RESULT_KEY_OVER_PACE: None,
                RESULT_KEY_ERROR: LAUNCH_FAILURE_ERROR_TEMPLATE.format(
                    failure_type=type(launch_error).__name__
                ),
            }
        )
    return completed.returncode, completed.stdout


def _origin_kind(all_fields: dict[str, object]) -> object:
    origin = all_fields.get(ORIGIN_FIELD)
    return origin.get(ORIGIN_KIND_FIELD) if isinstance(origin, dict) else None


def _queued_typed_prompt(all_entry_fields: dict[str, object]) -> str | None:
    queued = all_entry_fields.get(ATTACHMENT_FIELD)
    if (
        not isinstance(queued, dict)
        or queued.get("type") != QUEUED_COMMAND_ATTACHMENT_TYPE
        or queued.get("commandMode") != QUEUED_PROMPT_COMMAND_MODE
        or queued.get("humanTurn") is not True
        or _origin_kind(queued) != HUMAN_ORIGIN_KIND
    ):
        return None
    return claude_prompt_text(
        {**all_entry_fields, "type": USER_ENTRY_TYPE, "message": {"content": queued.get(QUEUED_COMMAND_PROMPT_FIELD)}}
    )


def _typed_prompt(all_entry_fields: dict[str, object]) -> str | None:
    """Return the text a person typed in this record, or None when no person typed it.

    ::

        user record, turnOrigin human                                  -> its text
        queued_command attachment, origin kind human, humanTurn true   -> its text
        another session's message, a task notice, or a tool result     -> None

    The chat file holds a prompt sent while the chat works as a
    ``queued_command`` attachment.
    """
    if all_entry_fields.get("type") == ATTACHMENT_ENTRY_TYPE:
        return _queued_typed_prompt(all_entry_fields)
    origin_kind = _origin_kind(all_entry_fields)
    if (
        all_entry_fields.get("type") != USER_ENTRY_TYPE
        or origin_kind not in (None, HUMAN_ORIGIN_KIND)
        or all_entry_fields.get("turnOrigin", origin_kind) != HUMAN_ORIGIN_KIND
    ):
        return None
    return claude_prompt_text(all_entry_fields)


def _is_opt_out_prompt(transcript_line: str, session_id: str) -> bool:
    if IGNORE_USAGE_FLAG not in transcript_line:
        return False
    entry = parsed_object(transcript_line)
    if entry is None or entry.get("sessionId") != session_id or entry.get("forkedFrom") is not None:
        return False
    prompt = _typed_prompt(entry)
    return prompt is not None and bool(IGNORE_USAGE_PROMPT.match(prompt_without_reminders(prompt)))


def _session_ignores_usage(all_hook_fields: dict[str, object]) -> bool:
    session_id = all_hook_fields.get("session_id")
    transcript_path = all_hook_fields.get("transcript_path")
    if not isinstance(session_id, str) or not session_id:
        return False
    if not isinstance(transcript_path, str) or not transcript_path:
        return False
    try:
        with Path(transcript_path).open(encoding="utf-8", errors="replace") as transcript:
            return any(_is_opt_out_prompt(line, session_id) for line in transcript)
    except (OSError, ValueError):
        return False


def main() -> int:
    """Read the PreToolUse payload, read the pace, and print the decision.

    Returns:
        0 in every case; a deny travels in the JSON output.
    """
    hook_payload = read_hook_input_dictionary_from_stdin() or {}
    tool_input = hook_payload.get(TOOL_INPUT_KEY)
    pace_exit_code, pace_verdict_text = (
        (EXIT_CODE_UNDER_PACE, "") if _session_ignores_usage(hook_payload) else run_usage_pace()
    )
    hook_output = decide_hook_output(tool_input, pace_exit_code, pace_verdict_text)
    if hook_output is not None:
        sys.stdout.write(json.dumps(hook_output))
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
