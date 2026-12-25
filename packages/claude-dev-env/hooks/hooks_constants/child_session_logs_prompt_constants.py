"""Constants for the UserPromptSubmit hook that names the child sessions to read."""

from __future__ import annotations

import re

CREATE_SESSION_TOOL_SUFFIX = "__create_session"
ARCHIVE_SESSION_TOOL_SUFFIX = "__archive_session"
UNARCHIVE_SESSION_TOOL_SUFFIX = "__unarchive_session"
CREATED_SESSION_ID_PATTERN = re.compile(r'"id"\s*:\s*"(session_[A-Za-z0-9]+)"')
SESSION_ID_INPUT_KEY = "session_id"
MESSAGE_KEY = "message"
CONTENT_KEY = "content"
TYPE_KEY = "type"
ADDITIONAL_CONTEXT_KEY = "additionalContext"
NAME_KEY = "name"
INPUT_KEY = "input"
ID_KEY = "id"
TEXT_KEY = "text"
TOOL_USE_ID_KEY = "tool_use_id"
IS_ERROR_KEY = "is_error"
TOOL_USE_BLOCK_TYPE = "tool_use"
TOOL_RESULT_BLOCK_TYPE = "tool_result"
SESSION_ID_SEPARATOR = ", "
CHILD_SESSION_LOGS_NOTE = (
    "This session started these sessions and has not archived them: {session_ids}. "
    "A started session may have no way to message you, so its reports and questions "
    "sit in its own log. Before you answer, read each one with list_events, "
    'kinds ["user", "assistant", "result"].'
)
