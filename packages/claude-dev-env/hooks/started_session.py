"""Find out whether another session started this one, and where its questions go.

The desktop app marks the opening message of a session that another session
started, and a subagent's hook payload carries its id::

    opening record: turnOrigin host_synthetic, "Background (from the session ..."  -> the starter's id
    payload: agent_id "a1"                                                         -> the main session
    opening record: turnOrigin human                                               -> None
    opening record copied from another session, as in a fork a person opened       -> None
    payload with no session_id                                                     -> None
"""

from __future__ import annotations

import json
from pathlib import Path

from hooks_constants.started_session_constants import (
    AGENT_ID_KEY,
    LAST_MESSAGE_ROUTE,
    QUESTION_ROUTE_NOTE,
    RECORD_SESSION_ID_KEY,
    RECORD_TYPE_KEY,
    SESSION_ID_KEY,
    STARTED_BRIEF_OPENING,
    STARTED_TURN_ORIGIN,
    STARTER_ID_PATTERN,
    STARTER_ROUTE_TEMPLATE,
    SUBAGENT_ROUTE,
    TRANSCRIPT_PATH_KEY,
    TURN_ORIGIN_KEY,
    USER_RECORD_TYPE,
)


def _opening_record(transcript_path: object) -> dict[str, object]:
    if not isinstance(transcript_path, str):
        return {}
    try:
        with Path(transcript_path).open(encoding="utf-8", errors="replace") as transcript:
            for each_line in transcript:
                record = json.loads(each_line)
                if isinstance(record, dict) and record.get(RECORD_TYPE_KEY) == USER_RECORD_TYPE:
                    return record
    except (OSError, ValueError):
        return {}
    return {}


def question_route_note(all_hook_fields: dict[str, object]) -> str | None:
    """Return the note that sends a question to the starting session, or None when a person opened this one.

    Args:
        all_hook_fields: The hook payload.
    """
    if all_hook_fields.get(AGENT_ID_KEY):
        return QUESTION_ROUTE_NOTE.format(route=SUBAGENT_ROUTE)
    record = _opening_record(all_hook_fields.get(TRANSCRIPT_PATH_KEY))
    opening_text = json.dumps(record.get("message"), ensure_ascii=False)
    session_id = all_hook_fields.get(SESSION_ID_KEY)
    if not session_id or record.get(RECORD_SESSION_ID_KEY) != session_id:
        return None
    if record.get(TURN_ORIGIN_KEY) != STARTED_TURN_ORIGIN or STARTED_BRIEF_OPENING not in opening_text:
        return None
    starter = STARTER_ID_PATTERN.search(opening_text)
    route = STARTER_ROUTE_TEMPLATE.format(starter=starter.group(1)) if starter else LAST_MESSAGE_ROUTE
    return QUESTION_ROUTE_NOTE.format(route=route)
