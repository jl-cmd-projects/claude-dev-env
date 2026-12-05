"""Constants for the reasoning-extraction flag counter."""

import re

FLAG_DETAIL_TEXT = "reasoning_extraction"
DEFAULT_MODEL_SUBSTRING = "fable"
DEFAULT_WINDOW_DAYS = 7
MINIMUM_WINDOW_DAYS = 1
MAXIMUM_WINDOW_DAYS = 3650
API_ERROR_KEY = "isApiErrorMessage"
DEFAULT_PROJECTS_RELATIVE_PATH = ".claude/projects"
TRANSCRIPT_GLOB = "*/*.jsonl"
UTF8_ENCODING = "utf-8"
DECODE_ERROR_POLICY = "replace"
TIMESTAMP_KEY = "timestamp"
MESSAGE_KEY = "message"
MODEL_KEY = "model"
CONTENT_KEY = "content"
TEXT_KEY = "text"
RECORD_ID_KEY = "uuid"
RECORD_TYPE_KEY = "type"
ASSISTANT_RECORD_TYPE = "assistant"
TEXT_BLOCK_TYPE = "text"
SYNTHETIC_MODEL_PREFIX = "<"
ZULU_SUFFIX = "Z"
UTC_OFFSET_SUFFIX = "+00:00"
EXIT_OK = 0
EXIT_BAD_INPUT = 2
LINE_END = "\n"
SESSION_LINE_TEMPLATE = "{before:>6} {after:>6}  {session}"
HEADER_LINE = "before  after  session"
TOTAL_LINE_TEMPLATE = (
    "sessions active in the windows: {flagged} flagged of {sessions} {model} sessions; "
    "flags {before} before, {after} after ({days} days each side of {changed_at})"
)
MISSING_DIRECTORY_TEMPLATE = "no projects directory at {path}"
WINDOW_RANGE_TEMPLATE = "--changed-at {value} with --days {days} runs past the last date Python can hold"
BAD_DATE_TEMPLATE = "--changed-at must read YYYY-MM-DD or an ISO timestamp, got {value}"
WINDOW_DAYS_TEMPLATE = "--days must be a whole number from 1 to 3650, got {value}"
UNREADABLE_TEMPLATE = "skipped unreadable transcript {path}"
SESSION_NAME_STRIP_PATTERN = re.compile(r"\.jsonl$")
