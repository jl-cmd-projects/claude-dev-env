"""Constants for session_title_transcript.py and tracking_nudge.py."""

import re

UTF8_ENCODING = "utf-8"
DECODE_ERRORS_POLICY = "replace"
WAKE_EVENT_ENVELOPE_PATTERN = re.compile(
    r"<task-notification>.*?</task-notification>"
    r'|<agent-message from="(?P<sender>[^"]*)">.*?</agent-message>',
    re.DOTALL,
)
WAKE_SENDER_GROUP_NAME = "sender"
ALL_NO_WAKE_SENDER_NAMES = frozenset({"", "human"})
