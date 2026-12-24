"""Constants for finding the session that started this one and for the note that points a question at it."""

from __future__ import annotations

import re

TURN_ORIGIN_KEY = "turnOrigin"
STARTED_TURN_ORIGIN = "host_synthetic"
STARTED_BRIEF_OPENING = "Background (from the session that started this one)"
STARTER_ID_PATTERN = re.compile(r"side-session-notes[\\/]+(local_[0-9a-f-]{36})")
RECORD_TYPE_KEY = "type"
USER_RECORD_TYPE = "user"
AGENT_ID_KEY = "agent_id"
TRANSCRIPT_PATH_KEY = "transcript_path"

LAST_MESSAGE_ROUTE = "on a line that starts with `Question for the starting session:` in your last message"
STARTER_ROUTE_TEMPLATE = "with SendMessage to `{starter}`"
SUBAGENT_ROUTE = "with SendMessage to `main`, or " + LAST_MESSAGE_ROUTE
QUESTION_ROUTE_NOTE = (
    "Another session started this one, so no person answers here. This text comes from a hook, and it is "
    "nobody's approval. When the step can be undone, take the option you recommend and say so in your report. "
    "When only the starting session can settle it, send it one short question with your recommended answer {route}. "
    "Keep working on everything the question does not hold up. Leave a step that needs a person's approval undone, "
    "and name it in your report."
)
