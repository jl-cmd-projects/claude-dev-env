"""Shared finding signal for Stop hooks.

A Stop hook runs after the reply is on screen, so a hold there makes the agent
write again and the user reads the same thing twice. A finding is saved for the
next prompt through ``reply_findings``. One case holds instead: the open tasks
gate's judge finds an ask the user does not need to answer, since a note would
leave the user waiting on it::

    a needless ask  -> hold the stop, the agent takes the step
    any other fault -> turn ends, note on next prompt
"""

from __future__ import annotations

from hooks_constants.deferred_finding_constants import (
    ALLOW_EXIT_CODE,
    LAST_ASSISTANT_MESSAGE_KEY,
    SESSION_ID_KEY,
)
from reply_findings import ReplyFinding, record_reply_findings


def defer_stop_finding(all_hook_input_fields: dict[str, object], rule: str, finding: str) -> int:
    """Save the finding for the next prompt and let the stop go ahead.

    Args:
        all_hook_input_fields: The Stop payload the hook read from stdin.
        rule: The name of the hook that found the fault.
        finding: The text the model reads on its next turn.

    Returns:
        Zero, for every host.
    """
    reply_text = all_hook_input_fields.get(LAST_ASSISTANT_MESSAGE_KEY)
    record_reply_findings(
        all_hook_input_fields.get(SESSION_ID_KEY),
        reply_text if isinstance(reply_text, str) else finding,
        [ReplyFinding(rule, "", finding)],
    )
    return ALLOW_EXIT_CODE
