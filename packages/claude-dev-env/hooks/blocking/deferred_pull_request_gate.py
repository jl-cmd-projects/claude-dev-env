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
import re
import sys
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)

from hooks_constants.deferred_pull_request_gate_constants import (
    ALL_MESSAGE_TOOL_NAMES,
    ALREADY_OPEN_PATTERN,
    CODE_SPAN_PATTERN,
    DEFERRED_PULL_REQUEST_REASON_TEMPLATE,
    DENY_DECISION,
    FENCE_LINE_PATTERN,
    HELD_SUBJECT_PATTERN,
    HOLD_BEHIND_PATTERN,
    HOOK_EVENT_NAME_KEY_IN_PAYLOAD,
    LAST_ASSISTANT_MESSAGE_KEY,
    LINE_SEPARATOR,
    MARKDOWN_LINK_PATTERN,
    MERGE_CONDITION_PATTERN,
    MESSAGE_TEXT_KEY,
    NEXT_UP_PATTERN,
    OPEN_LATER_PATTERN,
    PRE_TOOL_USE_EVENT_NAME,
    PULL_REQUEST_MENTION_PATTERN,
    QUOTED_LINE_PATTERN,
    SENTENCE_BREAK_PATTERN,
    STILL_TO_COME_PATTERN,
    STOP_EVENT_NAME,
    STOP_HOOK_ACTIVE_KEY,
    TOOL_INPUT_KEY,
    TOOL_NAME_KEY,
    WORD_SEPARATOR,
)
from hooks_constants.hook_block_logger import log_hook_block
from hooks_constants.hook_specific_output_keys import (
    HOOK_EVENT_NAME_KEY,
    HOOK_SPECIFIC_OUTPUT_KEY,
    PERMISSION_DECISION_KEY,
    PERMISSION_DECISION_REASON_KEY,
)
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.deferred_finding import defer_stop_finding

def _readable_lines(message_text: str) -> str:
    all_kept_lines: list[str] = []
    open_fence = ""
    for each_line in message_text.splitlines():
        fence_match = FENCE_LINE_PATTERN.match(each_line)
        if open_fence:
            if fence_match and fence_match.group(1).startswith(open_fence):
                open_fence = ""
            all_kept_lines.append("")
            continue
        if fence_match:
            open_fence = fence_match.group(1)
            all_kept_lines.append("")
            continue
        all_kept_lines.append("" if QUOTED_LINE_PATTERN.match(each_line) else each_line)
    return LINE_SEPARATOR.join(all_kept_lines)


def _is_outside(inner_match: re.Match[str], condition: re.Match[str]) -> bool:
    return inner_match.end() <= condition.start() or inner_match.start() >= condition.end()


def _holds_a_pull_request(joined_sentence: str) -> bool:
    all_merge_conditions = list(MERGE_CONDITION_PATTERN.finditer(joined_sentence))
    all_hold_conditions = list(HOLD_BEHIND_PATTERN.finditer(joined_sentence))
    if not all_merge_conditions and not all_hold_conditions:
        return False
    all_conditions = all_merge_conditions + all_hold_conditions
    for each_pattern in (STILL_TO_COME_PATTERN, OPEN_LATER_PATTERN, NEXT_UP_PATTERN, HELD_SUBJECT_PATTERN):
        for each_match in each_pattern.finditer(joined_sentence):
            if any(_is_outside(each_match, each_condition) for each_condition in all_conditions):
                return True
    if ALREADY_OPEN_PATTERN.search(joined_sentence):
        return False
    for each_mention in PULL_REQUEST_MENTION_PATTERN.finditer(joined_sentence):
        if any(_is_outside(each_mention, each_condition) for each_condition in all_hold_conditions):
            return True
    return False


def deferring_sentence(message_text: str) -> str | None:
    """Return the first sentence that holds a pull request until another merges.

    ::

        "I'll open PR C once #12 merges."                   -> that sentence
        "PR C waits until #12 merges."                      -> that sentence
        "Release Please opens a release PR when #12 merges." -> None, no one holds it
        "PR C waits until #12 merges; it calls `run`."      -> None, the code is named

    Links read as their text, and a wrapped line reads as one sentence.

    Args:
        message_text: The message the agent is about to post or end its turn with.

    Returns:
        The sentence that holds a pull request back, or None when none does.
    """
    readable_text = MARKDOWN_LINK_PATTERN.sub(r"\1", _readable_lines(message_text))
    for each_sentence in SENTENCE_BREAK_PATTERN.split(readable_text):
        joined_sentence = WORD_SEPARATOR.join(each_sentence.split())
        if not joined_sentence or CODE_SPAN_PATTERN.search(joined_sentence):
            continue
        if _holds_a_pull_request(joined_sentence):
            return joined_sentence
    return None


def _message_text(all_hook_payload: dict[str, object]) -> str | None:
    if all_hook_payload.get(HOOK_EVENT_NAME_KEY_IN_PAYLOAD) == STOP_EVENT_NAME:
        if all_hook_payload.get(STOP_HOOK_ACTIVE_KEY) is True:
            return None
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

    Returns:
        The refusal reason, or None when the message holds nothing back.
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
        Zero for a pass, a PreToolUse deny, or a Stop finding saved for the next prompt.
    """
    all_hook_payload = read_hook_input_dictionary_from_stdin()
    if all_hook_payload is None:
        return 0
    refusal_reason = deferral_reason(all_hook_payload)
    if refusal_reason is None:
        return 0
    hook_event = str(all_hook_payload.get(HOOK_EVENT_NAME_KEY_IN_PAYLOAD, PRE_TOOL_USE_EVENT_NAME))
    tool_name = all_hook_payload.get(TOOL_NAME_KEY)
    log_hook_block(Path(__file__).name, hook_event, refusal_reason, tool_name if isinstance(tool_name, str) else None)
    if hook_event == STOP_EVENT_NAME:
        return defer_stop_finding(all_hook_payload, Path(__file__).stem, refusal_reason)
    sys.stdout.write(
        json.dumps(
            {
                HOOK_SPECIFIC_OUTPUT_KEY: {
                    HOOK_EVENT_NAME_KEY: PRE_TOOL_USE_EVENT_NAME,
                    PERMISSION_DECISION_KEY: DENY_DECISION,
                    PERMISSION_DECISION_REASON_KEY: refusal_reason,
                }
            }
        )
        + "\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
