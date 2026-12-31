"""Names for the per-session file that carries reply findings from a Stop hook to the next prompt.

Groups: the file name parts, the record keys, the rule names, and the note text
the next prompt shows.
"""

from __future__ import annotations

import os

APPEND_TO_EXISTING_FLAGS = os.O_WRONLY | os.O_APPEND
APPEND_FLAGS = APPEND_TO_EXISTING_FLAGS | os.O_CREAT
NO_FOLLOW_FLAG = getattr(os, "O_NOFOLLOW", 0)
OWNER_ONLY_MODE = 0o600
FINDINGS_FILE_TEMPLATE = "claude-reply-findings-{session}.jsonl"
CLAIMED_FILE_SUFFIX = ".claimed-{process_id}"
APPEND_MODE = "a"
UTF8_ENCODING = "utf-8"
REPLACE_ERRORS_POLICY = "replace"
REPLY_ID_LENGTH = 16

RULE_KEY = "rule"
PHRASE_KEY = "phrase"
REPLY_ID_KEY = "reply_id"
NOTE_KEY = "note"
CHECKED_RULES_KEY = "checked_rules"

OPERATOR_ROUTE_RULE = "operator-route"
USER_STEP_RULE = "user-step"
INABILITY_CLAIM_RULE = "inability-claim"
CLOSING_REPLY_LENGTH_RULE = "closing-reply-length"
RECAP_REPEAT_RULE = "recap-repeat"

REPLY_NOTES_LEAD = (
    "Notes on your last reply. The user already read it, so never send, restate or summarize it again, and do not apologize for it."
    " Apply each note from this reply on:"
)
