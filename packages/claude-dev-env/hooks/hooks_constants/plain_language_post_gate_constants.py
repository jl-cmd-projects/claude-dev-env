"""Constants for the plain language post gate: the posting routes it reads and its denial text."""

from __future__ import annotations

from hooks_constants.tool_names import ALL_CHAT_MESSAGE_TOOL_NAMES, STATUS_CHECKLIST_TOOL_NAME

GATE_SCRIPT_RELATIVE_PATH = "blocking/plain_language_post_gate.py"
HOOK_EVENT_NAME = "PreToolUse"
DENY_DECISION = "deny"
TOOL_NAME_KEY = "tool_name"
TOOL_INPUT_KEY = "tool_input"
ALL_POSTED_TEXT_KEYS: tuple[str, ...] = (
    "text",
    "title",
    "description",
    "question",
    "facts",
    "options",
    "option_descriptions",
    "read_more",
    "done_note",
    "done_label",
    "new_update",
    "outcome",
    "steps",
    "finished_step",
    "blocked_reason",
    "waiting_for",
)
POSTED_FIELD_SEPARATOR = "\n\n"

ALL_CHAT_POST_TOOL_NAMES: frozenset[str] = ALL_CHAT_MESSAGE_TOOL_NAMES | {STATUS_CHECKLIST_TOOL_NAME}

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
LINE_BREAK = "\n"
FINDING_LINE_TEMPLATE = '- Line {line}, column {column}: {rule}, in "{quoted_line}"'
