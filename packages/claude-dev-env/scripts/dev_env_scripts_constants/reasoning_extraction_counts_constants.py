"""Constants for the reasoning-extraction flag counter."""

import re

FLAG_DETAIL_TEXT = "reasoning_extraction"
DEFAULT_MODEL_SUBSTRING = "fable"
DEFAULT_WINDOW_DAYS = 7
DEFAULT_PROJECTS_RELATIVE_PATH = ".claude/projects"
TRANSCRIPT_GLOB = "**/*.jsonl"
UTF8_ENCODING = "utf-8"
DECODE_ERROR_POLICY = "replace"
TIMESTAMP_KEY = "timestamp"
MESSAGE_KEY = "message"
MODEL_KEY = "model"
ZULU_SUFFIX = "Z"
UTC_OFFSET_SUFFIX = "+00:00"
EXIT_OK = 0
EXIT_BAD_INPUT = 2
CHANGED_AT_DATE_FORMAT = "%Y-%m-%d"
SESSION_LINE_TEMPLATE = "{before:>6} {after:>6}  {session}"
HEADER_LINE = "before  after  session"
TOTAL_LINE_TEMPLATE = (
    "sessions with a flag: {flagged} of {sessions} {model} sessions; "
    "flags {before} before, {after} after ({days} days each side of {changed_at})"
)
LINE_END = "\n"
MISSING_DIRECTORY_TEMPLATE = "no projects directory at {path}"
BAD_DATE_TEMPLATE = "--changed-at must read YYYY-MM-DD, got {value}"
SESSION_NAME_STRIP_PATTERN = re.compile(r"\.jsonl$")
