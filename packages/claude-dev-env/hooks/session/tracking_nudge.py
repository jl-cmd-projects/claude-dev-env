#!/usr/bin/env python3
"""UserPromptSubmit hook that reminds the agent to track a new ask before it starts.

The user follows what the agent does in the task list, so the hook adds a short
``additionalContext`` note when the prompt asks for work. A prompt that asks for work
or asks a question also gets the fault note. Each of these two shows once per
session and once after each compaction. Every prompt that asks for work ends with
the smallest change note, which cut code only when it sat beside the request::

    "Export the APKs", first ask             -> task list, fault and smallest change notes
    "Sign the APKs", a later ask             -> smallest change note
    "why are the badge numbers black?"       -> fault note, once as above
    "<task-notification>...</task-notification>"
                                             -> nothing

``is_event_wake`` tells a prompt an event sent from one the user typed. It
counts a prompt as an event when it is one ``<task-notification>`` envelope,
such as a finished delegate, a pull request wake, or a turn review notice, or
one queued ``<agent-message>`` hand-back, followed by nothing but reminder
blocks.

Before the task list note, the hook adds the notes a Stop hook recorded on the
previous closing reply through ``reply_findings.py``, and removes them, so a
wording fault reaches the agent on the next prompt and the user reads one
reply::

    Stop on "Local worker: it uploads the 10 files." -> allow, finding recorded
    next prompt, any text                            -> the operator route note
    the prompt after that                            -> no reply note

The note never blocks. The Stop gate ``open_tasks_stop_gate.py`` saves a note
for the next prompt when the agent skipped the task list, and no hook holds a
turn.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Mapping
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)
blocking_directory = str(Path(__file__).resolve().parent.parent / "blocking")
if blocking_directory not in sys.path:
    sys.path.insert(0, blocking_directory)

from hooks_constants.open_tasks_stop_gate_constants import (
    ALLOW_EXIT_CODE,
    FAULT_NOTE,
    FAULT_NOTE_ONCE_MARKER_NAME,
    PROMPT_KEY,
    PROMPT_SUBMIT_EVENT_NAME,
    SMALLEST_CHANGE_NOTE,
    TASK_LIST_NUDGE,
    TASK_LIST_NUDGE_ONCE_MARKER_NAME,
    THREAD_MESSAGE_PATTERN,
    WORD_SEPARATOR,
)
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.session_title_constants import (
    ALL_NO_WAKE_SENDER_NAMES,
    WAKE_EVENT_ENVELOPE_PATTERN,
    WAKE_SENDER_GROUP_NAME,
)
from hooks_constants.once_per_session_constants import SESSION_ID_KEY
from hooks_constants.reply_findings_constants import REPLY_NOTES_LEAD
from once_per_session import claim_first_showings
from reply_findings import take_reply_notes
from open_task_asks import is_ask, is_question_only, prompt_without_reminders


def is_event_wake(prompt_text: str) -> bool:
    """Return True when a harness event sent the whole prompt, with no words from the user.

    ::

        "<task-notification>...</task-notification>"                    -> True
        '<agent-message from="a1">...</agent-message>'                   -> True
        "<task-notification>...</task-notification><system-reminder>...</system-reminder>"
                                                                         -> True
        "<task-notification>...</task-notification> Why did it fail?"   -> False
        '<agent-message from=" Human">...</agent-message>', from=""     -> False
        "<task-notification>It quotes </task-notification>.</task-notification>"
                                                                         -> False
        '<task-notification id="a1">...', "<TASK-NOTIFICATION>..."      -> False
        "", "<system-reminder>...</system-reminder>", '<wake ...>...'    -> False

    The prompt must open, after white space, with one envelope. Its opening tag
    is a bare lower case ``<task-notification>``, or ``<agent-message>`` with
    ``from`` as its only attribute. The sender must not be empty or ``human``.
    The sender check ignores letter case and the white space around the name.
    Only reminder blocks and white space may follow the envelope.

    The first closing tag ends the envelope. A body that quotes its own closing
    tag reads as an envelope with typed text after it, so it is no wake.
    """
    text = prompt_text.lstrip()
    envelope = WAKE_EVENT_ENVELOPE_PATTERN.match(text)
    if envelope is None:
        return False
    sender = envelope.group(WAKE_SENDER_GROUP_NAME)
    if sender is not None and sender.strip().casefold() in ALL_NO_WAKE_SENDER_NAMES:
        return False
    return not prompt_without_reminders(text[envelope.end() :])


def ask_tracking_context(prompt_text: str, all_hook_fields: Mapping[str, object]) -> str | None:
    """Return the notes due for this prompt, or None.

    The task list note is due for a prompt that asks for work, the fault report
    note for that or a question. Each shows once per session and once after each
    compaction. The smallest change note closes every prompt that asks for work,
    also one a person sent inside a ``<wake>`` envelope.
    """
    is_work = is_ask(prompt_text)
    note_by_marker = {}
    if is_work:
        note_by_marker[TASK_LIST_NUDGE_ONCE_MARKER_NAME] = TASK_LIST_NUDGE
    if is_work or is_question_only(prompt_without_reminders(prompt_text)):
        note_by_marker[FAULT_NOTE_ONCE_MARKER_NAME] = FAULT_NOTE
    all_due_markers = claim_first_showings(list(note_by_marker), all_hook_fields)
    all_notes = [note_by_marker[each_marker] for each_marker in all_due_markers]
    thread_message = re.match(THREAD_MESSAGE_PATTERN, prompt_without_reminders(prompt_text), re.DOTALL)
    if is_work or (thread_message and is_ask(thread_message.group(1))):
        all_notes.append(SMALLEST_CHANGE_NOTE)
    return WORD_SEPARATOR.join(all_notes) or None


def main() -> int:
    hook_input = read_hook_input_dictionary_from_stdin()
    if hook_input is None:
        return ALLOW_EXIT_CODE
    all_reply_notes = take_reply_notes(hook_input.get(SESSION_ID_KEY))
    prompt_value = hook_input.get(PROMPT_KEY)
    tracking_text = (
        ask_tracking_context(prompt_value, hook_input)
        if isinstance(prompt_value, str)
        else None
    )
    all_notes = [REPLY_NOTES_LEAD, *all_reply_notes] if all_reply_notes else []
    context_text = WORD_SEPARATOR.join([*all_notes, *([tracking_text] if tracking_text else [])])
    if context_text:
        hook_output = {
            "hookSpecificOutput": {
                "hookEventName": PROMPT_SUBMIT_EVENT_NAME,
                "additionalContext": context_text,
            }
        }
        sys.stdout.write(json.dumps(hook_output))
    return ALLOW_EXIT_CODE


if __name__ == "__main__":
    sys.exit(main())
