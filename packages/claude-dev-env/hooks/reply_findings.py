"""Carry a finding about a reply the user already read into the agent's next turn.

A Stop hook runs after the closing reply is on screen. A hold there makes the
agent send a second reply, so the user reads two. A Stop hook that finds a
fault in the reply's wording records it here and lets the stop go ahead. The
UserPromptSubmit hook ``session/tracking_nudge.py`` takes the notes before the
next reply and adds them as context::

    Stop "Local worker: it uploads the 10 files."  -> allow, one operator-route line in the session file
    next prompt                                     -> the note as additionalContext, the file removed
    the prompt after that                           -> no note
    Stop on a long reply, then a clean Stop         -> no note on the next prompt

Each line holds the rule, the phrase, the reply id, and the note. The reply id
is a hash of the reply text, so a stop that runs twice on one reply gives one
note, and two different notes on one reply text both arrive. A gate that checked
a main reply appends the rules it checked, then what they found, and that line
drops the notes those rules left before it. Every other note arrives, a late one from a
background review included. A payload with no session id records nothing. The
file is created for the owner only, and a symbolic link at its path is neither written nor read.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import NamedTuple

from hooks_constants.chat_note_reminder_constants import SUBAGENT_ID_KEY
from hooks_constants.deferred_finding_constants import LAST_ASSISTANT_MESSAGE_KEY, SESSION_ID_KEY
from hooks_constants.reply_findings_constants import (
    APPEND_FLAGS,
    APPEND_MODE,
    APPEND_TO_EXISTING_FLAGS,
    CHECKED_RULES_KEY,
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

__all__ = ["ReplyFinding", "record_checked_reply", "record_reply_findings", "take_reply_notes"]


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


def _append_records(session_id: str, all_records: list[dict[str, object]], open_flags: int) -> None:
    try:
        file_descriptor = os.open(_findings_path(session_id), open_flags | NO_FOLLOW_FLAG, OWNER_ONLY_MODE)
        with os.fdopen(file_descriptor, APPEND_MODE, encoding=UTF8_ENCODING) as findings_file:
            findings_file.write("".join(json.dumps(each_record) + "\n" for each_record in all_records))
    except OSError:
        return


def record_checked_reply(
    all_hook_input_fields: dict[str, object], all_checked_rules: list[str], all_findings: list[ReplyFinding]
) -> None:
    """Record what these rules found in a stop's reply, and drop the notes they left before it.

    A subagent's stop, a payload with no reply text, and a session with no notes file drop nothing.
    """
    session_id = all_hook_input_fields.get(SESSION_ID_KEY)
    reply_text = all_hook_input_fields.get(LAST_ASSISTANT_MESSAGE_KEY)
    if isinstance(reply_text, str) and isinstance(session_id, str) and not all_hook_input_fields.get(SUBAGENT_ID_KEY):
        _append_records(session_id, [{CHECKED_RULES_KEY: all_checked_rules}], APPEND_TO_EXISTING_FLAGS)
    record_reply_findings(session_id, reply_text if isinstance(reply_text, str) else "", all_findings)


def record_reply_findings(
    session_id: object, reply_text: str, all_findings: list[ReplyFinding]
) -> None:
    """Append each finding to the session's file; a missing session id or a file that cannot be written records nothing."""
    if not all_findings or not isinstance(session_id, str) or not session_id:
        return
    reply_id = _reply_id(reply_text)
    all_records: list[dict[str, object]] = [
        {RULE_KEY: each.rule, PHRASE_KEY: each.phrase, REPLY_ID_KEY: reply_id, NOTE_KEY: each.note}
        for each in all_findings
    ]
    _append_records(session_id, all_records, APPEND_FLAGS)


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
        two lines: operator-route on reply A, then checked on reply B    -> []
        no file                                                          -> []
    """
    if not isinstance(session_id, str) or not session_id:
        return []
    all_kept_keys: list[tuple[object, object, str]] = []
    for each_line in _claimed_text(session_id).splitlines():
        try:
            each_record = json.loads(each_line)
        except ValueError:
            continue
        if not isinstance(each_record, dict):
            continue
        rule, reply_id, note = map(each_record.get, (RULE_KEY, REPLY_ID_KEY, NOTE_KEY))
        if CHECKED_RULES_KEY in each_record:
            all_kept_keys = [each for each in all_kept_keys if each[0] not in each_record[CHECKED_RULES_KEY]]
        elif isinstance(note, str) and (rule, reply_id, note) not in all_kept_keys:
            all_kept_keys.append((rule, reply_id, note))
    return [each_note for _, _, each_note in all_kept_keys]
