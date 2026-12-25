"""Constants for the UserPromptSubmit hook that names the child sessions to read."""

from __future__ import annotations

import re

CREATE_SESSION_TOOL_SUFFIX = "__create_session"
ARCHIVE_SESSION_TOOL_SUFFIX = "__archive_session"
UNARCHIVE_SESSION_TOOL_SUFFIX = "__unarchive_session"
ALL_SESSION_TOOL_SUFFIXES = (
    CREATE_SESSION_TOOL_SUFFIX,
    ARCHIVE_SESSION_TOOL_SUFFIX,
    UNARCHIVE_SESSION_TOOL_SUFFIX,
)
CREATED_SESSION_ID_PATTERN = re.compile(r'"id"\s*:\s*"(session_[A-Za-z0-9]+)"')
SESSION_ID_INPUT_KEY = "session_id"
SESSION_TOOL_MARKER = "_session"
ADDITIONAL_CONTEXT_KEY = "additionalContext"
SESSION_ID_SEPARATOR = ", "
CHILD_SESSION_LOGS_NOTE = (
    "This session started these sessions and has not archived them: {session_ids}. "
    "A started session may have no way to message you, so its reports and questions "
    "sit in its own log. Before you answer, read each one with list_events, "
    'kinds ["user", "assistant", "result"].'
)
