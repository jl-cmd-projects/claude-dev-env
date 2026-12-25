"""Find out whether another session started this one, and where its questions go.

The desktop app marks the opening message of a session that another session
started, and a subagent's hook payload carries its id::

    opening record: turnOrigin host_synthetic, "Background (from the session ..."  -> the starter's id
    payload: agent_id "a1"                                                         -> the main session
    opening record: turnOrigin human                                               -> None
    newest turn: turnOrigin human, a person typing in a started session            -> None
    opening record copied from another session, as in a fork a person opened       -> None
    payload with no session_id                                                     -> None
"""

from __future__ import annotations

import json
from pathlib import Path

from hooks_constants.once_per_session_constants import AGENT_ID_KEY, SESSION_ID_KEY, TRANSCRIPT_PATH_KEY
from hooks_constants.started_session_constants import (
    LAST_MESSAGE_ROUTE,
    PERSON_TURN_ORIGIN,
    QUESTION_ROUTE_NOTE,
    RECORD_SESSION_ID_KEY,
    RECORD_TYPE_KEY,
    STARTED_BRIEF_OPENING,
    STARTED_TURN_ORIGIN,
    STARTER_ID_PATTERN,
    STARTER_ROUTE_TEMPLATE,
    SUBAGENT_ROUTE,
    TURN_ORIGIN_FIELD_TEXT,
    TURN_ORIGIN_KEY,
    USER_RECORD_TYPE,
)


def _opening_record(transcript_path: object) -> dict[str, object]:
    try:
        with Path(str(transcript_path)).open(encoding="utf-8", errors="replace") as transcript:
            for each_line in transcript:
                record = json.loads(each_line)
                if isinstance(record, dict) and record.get(RECORD_TYPE_KEY) == USER_RECORD_TYPE:
                    return record
    except (OSError, ValueError):
        pass
    return {}


def _newest_turn_origin(transcript_path: object) -> object:
    newest_origin = None
    try:
        with Path(str(transcript_path)).open(encoding="utf-8", errors="replace") as transcript:
            for each_line in transcript:
                if TURN_ORIGIN_FIELD_TEXT in each_line:
                    newest_origin = json.loads(each_line).get(TURN_ORIGIN_KEY) or newest_origin
    except (OSError, ValueError):
        pass
    return newest_origin


def question_route_note(all_hook_fields: dict[str, object]) -> str | None:
    """Return the note that sends a question to the starting session, or None when a person opened this one or typed its turn."""
    if all_hook_fields.get(AGENT_ID_KEY):
        return QUESTION_ROUTE_NOTE.format(route=SUBAGENT_ROUTE)
    record = _opening_record(all_hook_fields.get(TRANSCRIPT_PATH_KEY))
    session_id = all_hook_fields.get(SESSION_ID_KEY)
    if not session_id or record.get(RECORD_SESSION_ID_KEY) != session_id:
        return None
    opening_text = json.dumps(record.get("message"))
    if record.get(TURN_ORIGIN_KEY) != STARTED_TURN_ORIGIN or STARTED_BRIEF_OPENING not in opening_text:
        return None
    if _newest_turn_origin(all_hook_fields.get(TRANSCRIPT_PATH_KEY)) == PERSON_TURN_ORIGIN:
        return None
    all_starters = STARTER_ID_PATTERN.findall(opening_text)
    route = STARTER_ROUTE_TEMPLATE.format(starter=all_starters[-1]) if all_starters else LAST_MESSAGE_ROUTE
    return QUESTION_ROUTE_NOTE.format(route=route)
