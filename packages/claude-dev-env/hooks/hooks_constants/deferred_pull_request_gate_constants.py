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
    "LINE_SEPARATOR",
    "WORD_SEPARATOR",
    "FENCE_LINE_PATTERN",
    "QUOTED_LINE_PATTERN",
    "MARKDOWN_LINK_PATTERN",
    "SENTENCE_BREAK_PATTERN",
    "CODE_SPAN_PATTERN",
    "MERGE_CONDITION_PATTERN",
    "HOLD_BEHIND_PATTERN",
    "STILL_TO_COME_PATTERN",
    "OPEN_LATER_PATTERN",
    "NEXT_UP_PATTERN",
    "HELD_SUBJECT_PATTERN",
    "PULL_REQUEST_MENTION_PATTERN",
    "STOP_HOOK_ACTIVE_KEY",
    "ALREADY_OPEN_PATTERN",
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
LINE_SEPARATOR = "\n"
WORD_SEPARATOR = " "
STOP_HOOK_ACTIVE_KEY = "stop_hook_active"

FENCE_LINE_PATTERN = re.compile(r"^ {0,3}(`{3,}|~{3,})")
QUOTED_LINE_PATTERN = re.compile(r"^ {0,3}>")
MARKDOWN_LINK_PATTERN = re.compile(r"\[([^\[\]\n]*)\]\([^()\n]*\)")
SENTENCE_BREAK_PATTERN = re.compile(r"(?<=[.!?])\s+|\n[ \t]*\n|\n(?=[ \t]*(?:[-*+]|\d+[.)])[ \t])")
CODE_SPAN_PATTERN = re.compile(r"`[^`\n]+`")

_PULL_REQUEST_REFERENCE = r"(?<![\w-])(?<!release )(?:#\d+\b|PRs?\b|pull requests?\b|slices?\b)"
_LABELED_REFERENCE = (
    r"(?<![\w-])(?<!release )(?:#\d+\b|(?:PRs?|pull requests?|slices?)\b(?-i:\s+(?:#?\d+[a-z]?|[A-Z])\b)?)"
)
_QUEUE_OR_REVIEW_AHEAD = r"(?!(?:\s+#?\w+)?\s+(?:into|in the merge queue|for merge|for review|reviews?|description|checks?|preview)\b)"
_FOLLOW_UP_REFERENCE = (
    r"(?<![\w-])follow-?ups?\b(?!\s+(?:commits?|comments?|messages?|notes?|questions?|checks?|fix(?:es)?|issues?|tickets?|tasks?|todos?)\b)"
)
_LEADING_WORDS = r"(?:[\w'-]+\s+){0,4}?"

MERGE_CONDITION_PATTERN = re.compile(
    r"\b(?:after|once|when|until|till|as soon as)\s+" + _LEADING_WORDS + _LABELED_REFERENCE
    + r"\s+(?:(?:is|has|gets|has been)\s+(?:merged|landed)|merges|merge|lands|land|goes in|is in)\b",
    re.IGNORECASE,
)
HOLD_BEHIND_PATTERN = re.compile(
    r"\b(?:waiting|waits|wait|blocked|held|parked|queued)\s+(?:on|for)\s+" + _LEADING_WORDS
    + _LABELED_REFERENCE + r"\s+to\s+(?:merge|land)\b"
    r"|\b(?:waiting|waits|blocked|held|parked|queued)\s+behind\s+" + _LEADING_WORDS + _PULL_REQUEST_REFERENCE,
    re.IGNORECASE,
)
STILL_TO_COME_PATTERN = re.compile(r"\b(?:still|yet) to (?:come|open|go up)\b", re.IGNORECASE)
_OBJECT_WORDS = r"(?:\s+(?!(?:to|on|in|for|into|with|from|about|at)\b)[\w'-]+){0,4}?\s+"
_HELD_OBJECT = r"(?:" + _PULL_REQUEST_REFERENCE + r"|" + _FOLLOW_UP_REFERENCE + r")"
OPEN_LATER_PATTERN = re.compile(
    r"\b(?:open|opens|opening|raise|raises|put up|puts up|file|files|create|creates|push|pushes)"
    + _OBJECT_WORDS + _HELD_OBJECT + r"(?!(?:\s+#?\w+)?\s+(?:right\s+)?(?<!for )now\b)" + _QUEUE_OR_REVIEW_AHEAD
    + r"|\b(?:(?:holds?|holding) off on(?!\s+(?:merging|rebasing|approving|reviewing|landing|closing)\b)"
    r"|hold|holds|holding|park|parks|parking)"
    + _OBJECT_WORDS + _HELD_OBJECT + _QUEUE_OR_REVIEW_AHEAD,
    re.IGNORECASE,
)
NEXT_UP_PATTERN = re.compile(
    r"\bnext(?:\s+up)?\b[:,]?\s+" + _LEADING_WORDS
    + r"(?:" + _PULL_REQUEST_REFERENCE + r"|" + _FOLLOW_UP_REFERENCE + r")" + _QUEUE_OR_REVIEW_AHEAD,
    re.IGNORECASE,
)
HELD_SUBJECT_PATTERN = re.compile(
    _LABELED_REFERENCE
    + r"(?:(?:\s+(?:will|would|can|then|still|also|only|be|get|gets|both|all)){0,3}\s+"
    r"(?:opens|open|opened|raised|created|filed|comes|come|to come|follows|follow|goes up|go up|goes next"
    r"|(?:waits|wait|waiting|queued)(?!\s+(?:in|for review|for merge|for merging)\b)|held|parked"
    r"|blocked(?!\s+(?:from merging|by\s+(?:an?\s+|the\s+)?(?:[\w-]+\s+){0,2}(?:checks?|tests?|CI|builds?|jobs?|runs?))\b))"
    r"|\s+(?:is|are)(?:\s+(?:still|also|only|now|both|all)){0,2}\s+(?:opened|raised|created|filed|to come)"
    r"(?=,?(?:\s+(?:only|right|just|later|then|again)){0,2},?\s+(?:once|after|when|until|till|as soon as)\b)"
    r"|\s+(?:is|are|was|were)(?:\s+(?:still|also|only|now|both|all)){0,2}\s+"
    r"(?:(?:waiting|queued)(?!\s+(?:for review|for merge|for merging|in the merge queue|in the queue)\b)"
    r"|next(?!\s+in the merge queue\b)|held|parked|blocked(?!\s+(?:from merging|by\s+(?:an?\s+|the\s+)?(?:[\w-]+\s+){0,2}(?:checks?|tests?|CI|builds?|jobs?|runs?))\b)|on hold))\b",
    re.IGNORECASE,
)
PULL_REQUEST_MENTION_PATTERN = re.compile(_PULL_REQUEST_REFERENCE, re.IGNORECASE)
ALREADY_OPEN_PATTERN = re.compile(r"\b(?:is|are)\s+(?:already\s+|now\s+)?(?:open|up)\b", re.IGNORECASE)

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
