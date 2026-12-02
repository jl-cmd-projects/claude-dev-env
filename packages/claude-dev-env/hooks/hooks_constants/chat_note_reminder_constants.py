"""Constants for the chat note reminder PostToolUse hook."""

import re

ALLOW_EXIT_CODE = 0
TOOL_NAME_KEY = "tool_name"
TOOL_USE_ID_KEY = "tool_use_id"
TRANSCRIPT_PATH_KEY = "transcript_path"
SUBAGENT_ID_KEY = "agent_id"
MESSAGE_KEY = "message"
MESSAGE_ID_KEY = "id"
CONTENT_KEY = "content"
BLOCK_TYPE_KEY = "type"
BLOCK_ID_KEY = "id"
TEXT_BLOCK_TYPE = "text"
TEXT_KEY = "text"
TOOL_USE_BLOCK_TYPE = "tool_use"
TOOL_NAME_BLOCK_KEY = "name"
TRANSCRIPT_ENCODING = "utf-8"
TRANSCRIPT_DECODE_ERRORS = "replace"
TRANSCRIPT_POLL_INTERVAL_SECONDS = 0.05
TRANSCRIPT_POLL_LIMIT_SECONDS = 2.0
TRANSCRIPT_TAIL_WINDOW_BYTES = 1_000_000
LINE_END_LOOKBACK_BYTES = 1
TRANSCRIPT_READ_MODE = "rb"
TRANSCRIPT_LINE_END = b"\n"
NOTE_JOINER = "\n"
WORD_SEPARATOR = " "
MAXIMUM_QUOTE_LENGTH = 160
TRIM_MARKER = "..."

ALL_ALLOWED_LABELS = ("Blocked", "Question", "Changed course", "Assumption", "Milestone")
ALLOWED_LABEL_PATTERN = re.compile(
    r"^[\W_]{0,4}(?:"
    + "|".join(re.escape(each_label) for each_label in ALL_ALLOWED_LABELS)
    + r")(?: \d+)?[*_]{0,2}:",
    re.IGNORECASE,
)
ALL_BRIEF_TOOL_NAMES = frozenset({"ExitPlanMode"})
ALL_BRIEF_TOOL_PREFIXES = ("mcp__ccd_session__",)

REMINDER_TEMPLATE = (
    'Your message before this tool call went to the user\'s screen: "{quote}". '
    "It was a working note. The user reads every chat line to see whether they must act, "
    "so keep notes like this in your thinking. Between tool calls, write chat only for one of "
    "five things, and open the message with its label: {labels}. "
    "Findings and numbers wait for the end-of-turn report. Do not answer this note in chat."
)
LABEL_FORMAT = "`{label}:`"
LABEL_LIST_SEPARATOR = ", "
LABEL_LIST_LAST_SEPARATOR = ", or "
