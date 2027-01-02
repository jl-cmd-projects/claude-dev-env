#!/usr/bin/env python3
"""UserPromptSubmit hook that asks for the smallest edit beside each request for work.

The wording cut code only when it sat beside the request, so it shows on every one::

    "Export the APKs"                                       -> the note
    a <wake> whose triggering message, from a person, asks  -> the note
    "why are the badge numbers black?", "thanks!"           -> nothing
    "<task-notification>...</task-notification>"            -> nothing

It is a hook of its own so its text has its own context budget. It never blocks.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)

from hooks_constants.open_tasks_stop_gate_constants import (
    PROMPT_KEY,
    PROMPT_SUBMIT_EVENT_NAME,
    SMALLEST_CHANGE_NOTE,
    THREAD_MESSAGE_OPENING,
    TRIGGERING_MESSAGE_MARKER,
)
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.spawn_readiness_hook_constants import HUMAN_SENDER_MARKER
from open_task_asks import is_ask, prompt_without_reminders


def is_thread_ask(prompt_text: str) -> bool:
    """Return True when a ``<wake>`` was sent by a person's message that asks for work."""
    envelope = prompt_without_reminders(prompt_text).partition("</wake>")[0]
    if not envelope.startswith("<wake"):
        return False
    all_messages = [
        each_part.partition(">") for each_part in envelope.split(THREAD_MESSAGE_OPENING)[1:]
    ]
    all_triggering = [
        each_message
        for each_message in all_messages
        if TRIGGERING_MESSAGE_MARKER in each_message[0]
    ]
    return any(
        HUMAN_SENDER_MARKER in each_tag and is_ask(each_body.partition("</message>")[0])
        for each_tag, _, each_body in (all_triggering or all_messages)[-1:]
    )


def main() -> None:
    prompt_text = (read_hook_input_dictionary_from_stdin() or {}).get(PROMPT_KEY)
    if isinstance(prompt_text, str) and (is_ask(prompt_text) or is_thread_ask(prompt_text)):
        hook_output = {
            "hookEventName": PROMPT_SUBMIT_EVENT_NAME,
            "additionalContext": SMALLEST_CHANGE_NOTE,
        }
        sys.stdout.write(json.dumps({"hookSpecificOutput": hook_output}))


if __name__ == "__main__":
    main()
