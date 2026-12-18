"""Payload keys, message tool names, sentence patterns and refusal text for the deferred_pull_request_gate hook."""

from __future__ import annotations

import re

__all__ = [
    "TOOL_NAME_KEY",
    "TOOL_INPUT_KEY",
    "HOOK_EVENT_NAME_KEY_IN_PAYLOAD",
    "LAST_ASSISTANT_MESSAGE_KEY",
    "MESSAGE_TEXT_KEY",
    "ALL_MESSAGE_TOOL_NAMES",
    "PRE_TOOL_USE_EVENT_NAME",
    "STOP_EVENT_NAME",
    "DENY_DECISION",
    "FENCE_LINE_PATTERN",
    "QUOTED_LINE_PATTERN",
    "MARKDOWN_LINK_PATTERN",
    "SENTENCE_BREAK_PATTERN",
    "CODE_SPAN_PATTERN",
    "MERGE_CONDITION_PATTERN",
    "PULL_REQUEST_MENTION_PATTERN",
    "LATER_ACTION_PATTERN",
    "FIRST_PERSON_PATTERN",
    "STILL_TO_COME_PATTERN",
    "DEFERRED_PULL_REQUEST_REASON_TEMPLATE",
]

TOOL_NAME_KEY = "tool_name"
TOOL_INPUT_KEY = "tool_input"
HOOK_EVENT_NAME_KEY_IN_PAYLOAD = "hook_event_name"
LAST_ASSISTANT_MESSAGE_KEY = "last_assistant_message"
MESSAGE_TEXT_KEY = "text"
ALL_MESSAGE_TOOL_NAMES = frozenset(
    {
        "mcp__hearthbot__reply",
        "mcp__hearthbot__post_message",
        "mcp__hearthbot__update_message",
    }
)
PRE_TOOL_USE_EVENT_NAME = "PreToolUse"
STOP_EVENT_NAME = "Stop"
DENY_DECISION = "deny"

FENCE_LINE_PATTERN = re.compile(r"^ {0,3}(`{3,}|~{3,})")
QUOTED_LINE_PATTERN = re.compile(r"^ {0,3}>")
MARKDOWN_LINK_PATTERN = re.compile(r"\[([^\]\n]*)\]\([^)\n]*\)")
SENTENCE_BREAK_PATTERN = re.compile(r"(?<=[.!?])\s+|\n[ \t]*\n|\n(?=[ \t]*(?:[-*+]|\d+[.)])[ \t])")
CODE_SPAN_PATTERN = re.compile(r"`[^`\n]+`")
MERGE_CONDITION_PATTERN = re.compile(
    r"\b(?:after|once|when|until|till)\b"
    r"(?:(?!\b(?:after|once|when|until|till)\b)[^.!?\n]){0,80}?"
    r"\b(?:merges|merge|lands|land|is merged|has merged|is in|goes in)\b",
    re.IGNORECASE,
)
PULL_REQUEST_MENTION_PATTERN = re.compile(r"\bPRs?\b|\bpull requests?\b|\bslices?\b|#\d+", re.IGNORECASE)
LATER_ACTION_PATTERN = re.compile(
    r"\b(?:open|opens|opening|raise|raises|put up|puts up|create|creates|file|files"
    r"|ship|ships|send|sends|push|pushes|post|posts|build|builds|come|comes|to come"
    r"|follow|follows|go|goes|to go|go up|goes up|next|hold|holds|holding"
    r"|park|parks|parking|queue|queues|wait|waits|waiting)\b",
    re.IGNORECASE,
)
FIRST_PERSON_PATTERN = re.compile(r"\b(?:I|[Ww]e)\b")
STILL_TO_COME_PATTERN = re.compile(r"\b(?:still|yet) to (?:come|open|go up)\b", re.IGNORECASE)

DEFERRED_PULL_REQUEST_REASON_TEMPLATE = (
    'This message holds a pull request until another one merges: "{sentence}".'
    " Each slice branches from main and is useful there on its own, so open every ready slice now,"
    " alongside the open ones, and say it is open with its link."
    " When a slice calls code that only another open pull request adds, cut it again so it stands alone on main:"
    " put that code in the slice, or fold the two slices into one."
    " Only when that cannot work, say which function or file it needs, in backticks in the same sentence,"
    " and open it the moment that pull request merges, in this session."
    " ~/.claude/docs/rule-guides/direct-to-main.md describes the slices."
)
