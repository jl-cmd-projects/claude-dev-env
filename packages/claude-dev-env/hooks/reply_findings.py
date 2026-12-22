"""Carry a finding about a reply the user already read into the agent's next turn.

A Stop hook runs after the closing reply is on screen. A hold there makes the
agent send a second reply, so the user reads two. A Stop hook that finds a
fault in the reply's wording records it here and lets the stop go ahead. The
UserPromptSubmit hook ``session/tracking_nudge.py`` takes the notes before the
next reply and adds them as context::

    Stop "Local worker: it uploads the 10 files."  -> allow, one operator-route line in the session file
    next prompt                                     -> the note as additionalContext, the file removed
    the prompt after that                           -> no note

Each line holds the rule, the phrase, the reply id, and the note. The reply id
is a hash of the reply text, so a stop that runs twice on one reply gives one
note, and two different notes on one reply text both arrive. A payload with no session id records nothing. The file is created for
the owner only, and a symbolic link at its path is neither written nor read.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import NamedTuple

from hooks_constants.reply_findings_constants import (
    APPEND_FLAGS,
    APPEND_MODE,
    NO_FOLLOW_FLAG,
    OWNER_ONLY_MODE,
    CLAIMED_FILE_SUFFIX,
    FINDINGS_FILE_TEMPLATE,
    NOTE_KEY,
    PHRASE_KEY,
    REPLACE_ERRORS_POLICY,
    REPLY_ID_KEY,
    REPLY_ID_LENGTH,
    RULE_KEY,
    UTF8_ENCODING,
)
from hooks_constants.session_file_id import session_file_id

__all__ = ["ReplyFinding", "record_reply_findings", "take_reply_notes"]


class ReplyFinding(NamedTuple):
    """One fault a Stop hook found in a closing reply: the rule, the phrase that matched, and the note for the next turn."""

    rule: str
    phrase: str
    note: str


def _findings_path(session_id: str) -> Path:
    return Path(tempfile.gettempdir()) / FINDINGS_FILE_TEMPLATE.format(
        session=session_file_id(session_id)
    )


def _reply_id(reply_text: str) -> str:
    return hashlib.sha256(
        reply_text.encode(UTF8_ENCODING, errors=REPLACE_ERRORS_POLICY)
    ).hexdigest()[:REPLY_ID_LENGTH]


def record_reply_findings(
    session_id: object, reply_text: str, all_findings: list[ReplyFinding]
) -> None:
    """Append each finding to the session's file; a missing session id or a file that cannot be written records nothing."""
    if not all_findings or not isinstance(session_id, str) or not session_id:
        return
    reply_id = _reply_id(reply_text)
    all_lines = "".join(
        json.dumps(
            {
                RULE_KEY: each.rule,
                PHRASE_KEY: each.phrase,
                REPLY_ID_KEY: reply_id,
                NOTE_KEY: each.note,
            }
        )
        + "\n"
        for each in all_findings
    )
    try:
        file_descriptor = os.open(_findings_path(session_id), APPEND_FLAGS | NO_FOLLOW_FLAG, OWNER_ONLY_MODE)
        with os.fdopen(file_descriptor, APPEND_MODE, encoding=UTF8_ENCODING) as findings_file:
            findings_file.write(all_lines)
    except OSError:
        return


def _claimed_text(session_id: str) -> str:
    findings_path = _findings_path(session_id)
    claimed_path = findings_path.with_name(
        findings_path.name + CLAIMED_FILE_SUFFIX.format(process_id=os.getpid())
    )
    try:
        findings_path.replace(claimed_path)
    except OSError:
        return ""
    try:
        file_descriptor = os.open(claimed_path, os.O_RDONLY | NO_FOLLOW_FLAG)
        with os.fdopen(file_descriptor, encoding=UTF8_ENCODING, errors=REPLACE_ERRORS_POLICY) as claimed_file:
            return claimed_file.read()
    except OSError:
        return ""
    finally:
        claimed_path.unlink(missing_ok=True)


def take_reply_notes(session_id: object) -> list[str]:
    """Return each recorded note once per rule, reply and note text, and remove the session's file.

    ::

        two lines: operator-route on reply A, operator-route on reply A  -> one note
        two lines: operator-route on reply A, inability-claim on reply A -> two notes
        two lines: one rule on reply A, with two different notes         -> two notes
        no file                                                          -> []
    """
    if not isinstance(session_id, str) or not session_id:
        return []
    all_seen_keys: set[tuple[object, object, str]] = set()
    all_notes: list[str] = []
    for each_line in _claimed_text(session_id).splitlines():
        try:
            each_record = json.loads(each_line)
        except ValueError:
            continue
        if not isinstance(each_record, dict) or not isinstance(each_record.get(NOTE_KEY), str):
            continue
        record_key = (each_record.get(RULE_KEY), each_record.get(REPLY_ID_KEY), each_record[NOTE_KEY])
        if record_key in all_seen_keys:
            continue
        all_seen_keys.add(record_key)
        all_notes.append(each_record[NOTE_KEY])
    return all_notes
