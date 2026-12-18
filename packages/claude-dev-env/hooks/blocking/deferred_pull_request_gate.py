#!/usr/bin/env python3
"""Refuse a message that holds a pull request back until another pull request merges.

Each slice branches from ``main`` and is useful there alone, so a ready slice
opens now, alongside the others. A message to the user that promises a pull
request for after another one merges is refused, on a hearthbot message tool
call before it posts and on the reply a turn ends with::

    "Once #12639 merges, I'll open two more small PRs."           -> refused
    "Two more small PRs come after #12639 merges."                -> refused
    "Both PRs are open: #12639 and #12641."                       -> allowed
    "PR C waits until #12639 merges, since it calls `run_proof`." -> allowed, the code it needs is named
    "Your listener picks this up once #12616 merges."             -> allowed, nothing is held

Fenced blocks and quoted lines are skipped. Another tool, unreadable stdin and
a payload with no message text all pass, so the hook never fails closed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)

from hooks_constants.deferred_pull_request_gate_constants import (
    ALL_MESSAGE_TOOL_NAMES,
    CODE_SPAN_PATTERN,
    DEFERRED_PULL_REQUEST_REASON_TEMPLATE,
    DENY_DECISION,
    FENCED_BLOCK_PATTERN,
    HOOK_EVENT_NAME_KEY_IN_PAYLOAD,
    LAST_ASSISTANT_MESSAGE_KEY,
    LATER_ACTION_PATTERN,
    MERGE_CONDITION_PATTERN,
    MESSAGE_TEXT_KEY,
    PRE_TOOL_USE_EVENT_NAME,
    PULL_REQUEST_MENTION_PATTERN,
    QUOTED_LINE_PATTERN,
    SENTENCE_BREAK_PATTERN,
    STOP_EVENT_NAME,
    TOOL_INPUT_KEY,
    TOOL_NAME_KEY,
)
from hooks_constants.hook_block_logger import log_hook_block
from hooks_constants.hook_specific_output_keys import (
    HOOK_EVENT_NAME_KEY,
    HOOK_SPECIFIC_OUTPUT_KEY,
    PERMISSION_DECISION_KEY,
    PERMISSION_DECISION_REASON_KEY,
)
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.stop_hook_hold import hold_stop

HOOK_NAME = Path(__file__).stem


def deferring_sentence(message_text: str) -> str | None:
    """Return the first sentence that holds a pull request until another merges, else None.

    A sentence holds one when it names a pull request, a slice or a ``#N``
    number, puts an action on it such as open, come or wait, and ties that to
    a merge with after, once, when or until. A sentence with a code span names
    the code the held slice needs, so it passes.

    Args:
        message_text: The message the agent is about to post or end its turn with.
    """
    readable_text = QUOTED_LINE_PATTERN.sub("", FENCED_BLOCK_PATTERN.sub("", message_text))
    for each_sentence in SENTENCE_BREAK_PATTERN.split(readable_text):
        if CODE_SPAN_PATTERN.search(each_sentence):
            continue
        is_merge_condition = MERGE_CONDITION_PATTERN.search(each_sentence) is not None
        is_pull_request_named = PULL_REQUEST_MENTION_PATTERN.search(each_sentence) is not None
        is_later_action = LATER_ACTION_PATTERN.search(each_sentence) is not None
        if is_merge_condition and is_pull_request_named and is_later_action:
            return each_sentence.strip()
    return None


def _message_text(all_hook_payload: dict[str, object]) -> str | None:
    if all_hook_payload.get(HOOK_EVENT_NAME_KEY_IN_PAYLOAD) == STOP_EVENT_NAME:
        last_message = all_hook_payload.get(LAST_ASSISTANT_MESSAGE_KEY)
        return last_message if isinstance(last_message, str) else None
    if all_hook_payload.get(TOOL_NAME_KEY) not in ALL_MESSAGE_TOOL_NAMES:
        return None
    all_tool_input = all_hook_payload.get(TOOL_INPUT_KEY)
    if not isinstance(all_tool_input, dict):
        return None
    tool_text = all_tool_input.get(MESSAGE_TEXT_KEY)
    return tool_text if isinstance(tool_text, str) else None


def deferral_reason(all_hook_payload: dict[str, object]) -> str | None:
    """Return the refusal reason for a message that holds a pull request back, else None.

    Args:
        all_hook_payload: The PreToolUse or Stop payload the hook read from stdin.
    """
    message_text = _message_text(all_hook_payload)
    if message_text is None:
        return None
    sentence = deferring_sentence(message_text)
    if sentence is None:
        return None
    return DEFERRED_PULL_REQUEST_REASON_TEMPLATE.format(sentence=sentence)


def main() -> int:
    """Refuse a message that holds a pull request back, or stay quiet.

    Returns:
        Zero for a pass or a PreToolUse deny, and the hold exit code for a Stop hold.
    """
    all_hook_payload = read_hook_input_dictionary_from_stdin()
    if all_hook_payload is None:
        return 0
    refusal_reason = deferral_reason(all_hook_payload)
    if refusal_reason is None:
        return 0
    hook_event = str(all_hook_payload.get(HOOK_EVENT_NAME_KEY_IN_PAYLOAD, PRE_TOOL_USE_EVENT_NAME))
    tool_name = all_hook_payload.get(TOOL_NAME_KEY)
    log_hook_block(HOOK_NAME, hook_event, refusal_reason, tool_name if isinstance(tool_name, str) else None)
    if hook_event == STOP_EVENT_NAME:
        return hold_stop(all_hook_payload, refusal_reason)
    print(
        json.dumps(
            {
                HOOK_SPECIFIC_OUTPUT_KEY: {
                    HOOK_EVENT_NAME_KEY: PRE_TOOL_USE_EVENT_NAME,
                    PERMISSION_DECISION_KEY: DENY_DECISION,
                    PERMISSION_DECISION_REASON_KEY: refusal_reason,
                }
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
