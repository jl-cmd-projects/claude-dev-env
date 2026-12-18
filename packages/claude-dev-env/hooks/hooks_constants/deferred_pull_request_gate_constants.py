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
    "FENCED_BLOCK_PATTERN",
    "QUOTED_LINE_PATTERN",
    "SENTENCE_BREAK_PATTERN",
    "CODE_SPAN_PATTERN",
    "MERGE_CONDITION_PATTERN",
    "PULL_REQUEST_MENTION_PATTERN",
    "LATER_ACTION_PATTERN",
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

FENCED_BLOCK_PATTERN = re.compile(r"^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?^ {0,3}\1[^\n]*$", re.MULTILINE | re.DOTALL)
QUOTED_LINE_PATTERN = re.compile(r"^ {0,3}>[^\n]*$", re.MULTILINE)
SENTENCE_BREAK_PATTERN = re.compile(r"(?<=[.!?])\s+|\n+")
CODE_SPAN_PATTERN = re.compile(r"`[^`\n]+`")
MERGE_CONDITION_PATTERN = re.compile(
    r"\b(?:after|once|when|until|till)\b[^.!?\n]{0,80}?\b(?:merges|merged|merge|lands|landed|is in)\b",
    re.IGNORECASE,
)
PULL_REQUEST_MENTION_PATTERN = re.compile(r"\bPRs?\b|\bpull requests?\b|\bslices?\b|#\d+", re.IGNORECASE)
LATER_ACTION_PATTERN = re.compile(
    r"\b(?:open|opens|opening|opened|raise|raises|put up|puts up|start|starts|starting"
    r"|build|builds|come|comes|to come|follow|follows|go up|goes up|hold|holds|holding"
    r"|park|parked|queue|queued|wait|waits|waiting)\b",
    re.IGNORECASE,
)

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
