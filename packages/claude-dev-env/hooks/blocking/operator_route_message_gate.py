"""Deny a message to the user that sends work to their computer, a secret, or a new service, before it posts.

The open tasks Stop gate checks the closing reply for such a route. A Claude
Duet session talks to the user through message tools such as
``mcp__hearthbot__reply``, so its words never reach a closing reply. This
PreToolUse hook runs the same phrase check, ``operator_route_phrase``, on the
prose of every tool in ``ALL_USER_FACING_TOOL_NAMES``::

    reply "Local worker: it uploads the files."       -> deny, naming "Local worker"
    the same message sent again                       -> allowed, the agent checked
    reply "You allow two hosts in Network access."    -> allowed

The deny comes once for each message text in a session, so a message the
agent checked and kept goes through on the next send.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

hooks_directory = str(Path(__file__).resolve().parent.parent)
for each_directory in (hooks_directory, str(Path(__file__).resolve().parent)):
    if each_directory not in sys.path:
        sys.path.insert(0, each_directory)

from blocking.pr_lifecycle_skill_gate import deny_decision
from blocking.user_step_wording import operator_route_phrase
from harness.user_messages import user_facing_text
from hooks_constants.operator_route_message_gate_constants import (
    DENY_REASON_TEMPLATE,
    MARKER_NAME,
    MESSAGE_DIGEST_ENCODING,
    MESSAGE_DIGEST_LENGTH,
    TOOL_INPUT_KEY,
)
from hooks_constants.pre_tool_use_stdin import print_decision_from_stdin
from once_per_session import claim_turn_showing


def decision_for(all_payload_fields: dict[str, object]) -> dict[str, object] | None:
    """Return a deny for a message that sends work outside the environment the first time it is sent, else None."""
    message_text = user_facing_text(all_payload_fields.get(TOOL_INPUT_KEY))
    phrase = operator_route_phrase(message_text) if message_text else None
    if phrase is None:
        return None
    message_digest = hashlib.sha256(message_text.encode(MESSAGE_DIGEST_ENCODING)).hexdigest()
    if claim_turn_showing(MARKER_NAME, all_payload_fields, message_digest[:MESSAGE_DIGEST_LENGTH]) is not True:
        return None
    return deny_decision(DENY_REASON_TEMPLATE.format(phrase=phrase))


def main() -> int:
    """Read one PreToolUse payload, print a deny when needed, and exit zero."""
    return print_decision_from_stdin(decision_for)


if __name__ == "__main__":
    sys.exit(main())
