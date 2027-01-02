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

from hooks_constants.background_silence_prompt_constants import BACKGROUND_EVENT_PATTERN
from hooks_constants.open_tasks_stop_gate_constants import (
    PROMPT_KEY,
    PROMPT_SUBMIT_EVENT_NAME,
    SMALLEST_CHANGE_NOTE,
    THREAD_MESSAGE_PATTERN,
    TRIGGERING_MESSAGE_MARKER,
    WAKE_OPENING_PATTERN,
)
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.spawn_readiness_hook_constants import HUMAN_SENDER_MARKER
from open_task_asks import is_ask, prompt_without_reminders


def is_thread_ask(prompt_text: str) -> bool:
    """Return True when a ``<wake>`` was sent by a person's message that asks for work.

    Only messages that open the wake, one after another, count. Text an event or another
    message quotes does not.
    """
    envelope = WAKE_OPENING_PATTERN.match(prompt_text)
    all_messages = []
    while envelope and (message := THREAD_MESSAGE_PATTERN.match(prompt_text, envelope.end())):
        all_messages.append(message.groups())
        envelope = message
    all_triggering = [
        each_message
        for each_message in all_messages
        if TRIGGERING_MESSAGE_MARKER in each_message[0]
    ]
    return any(
        HUMAN_SENDER_MARKER in each_tag and is_ask(each_body)
        for each_tag, each_body in (all_triggering or all_messages)[-1:]
    )


def is_work_request(prompt_text: str) -> bool:
    """Return True when a person typed or sent a request for work, and no event did."""
    request = prompt_without_reminders(prompt_text)
    is_event = BACKGROUND_EVENT_PATTERN.match(request) is not None
    return not is_event and (is_ask(request) or is_thread_ask(request))


def main() -> None:
    prompt_text = (read_hook_input_dictionary_from_stdin() or {}).get(PROMPT_KEY)
    if isinstance(prompt_text, str) and is_work_request(prompt_text):
        hook_output = {
            "hookEventName": PROMPT_SUBMIT_EVENT_NAME,
            "additionalContext": SMALLEST_CHANGE_NOTE,
        }
        sys.stdout.write(json.dumps({"hookSpecificOutput": hook_output}))


if __name__ == "__main__":
    main()
