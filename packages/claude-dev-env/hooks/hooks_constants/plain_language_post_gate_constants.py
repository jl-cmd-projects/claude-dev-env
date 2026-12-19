"""Constants for the plain language post gate: the posting routes it reads and its denial text."""

from __future__ import annotations

GATE_SCRIPT_RELATIVE_PATH = "blocking/plain_language_post_gate.py"
HOOK_EVENT_NAME = "PreToolUse"
DENY_DECISION = "deny"
TOOL_NAME_KEY = "tool_name"
TOOL_INPUT_KEY = "tool_input"
POSTED_TEXT_KEY = "text"

ALL_CHAT_POST_TOOL_NAMES: frozenset[str] = frozenset(
    {
        "mcp__hearthbot__reply",
        "mcp__hearthbot__post_message",
        "mcp__hearthbot__update_message",
        "mcp__hearthbot__update_status",
    }
)

SCRIPTS_DIRECTORY_NAME = "scripts"
INSTALL_ROOT_PARENT_DEPTH = 2
CHECKER_MODULE_NAME = "reply_prose_check"
CHECKER_FUNCTION_NAME = "find_reply_prose_findings"
QUOTED_LINE_LIMIT = 80

DENY_REASON_HEADER = (
    "This post breaks the plain language rules, so it was not sent. Reword each line"
    " below and send it again. Spell out every short form and unit, drop the banned"
    " words, and say the point with no contrast against something it is not."
)
DENY_REASON_LINE_SEPARATOR = "\n"
FINDING_LINE_TEMPLATE = '- Line {line}, column {column}: {rule}, in "{quoted_line}"'
