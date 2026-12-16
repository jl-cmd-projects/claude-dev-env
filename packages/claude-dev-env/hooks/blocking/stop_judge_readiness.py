"""Tell whether the stop judge reads a stop, with no import beyond constants, so any Stop hook can ask."""

from __future__ import annotations

import os
import shutil

from hooks_constants.closing_reply_judge_constants import CLAUDE_EXECUTABLE_NAME
from hooks_constants.open_tasks_stop_gate_constants import CURSOR_CONVERSATION_ID_KEY, STOP_HOOK_ACTIVE_KEY
from hooks_constants.spawn_readiness_hook_constants import CODEX_TURN_ID_KEY
from hooks_constants.stop_judge_constants import SESSION_ATTENDED_VARIABLE, UNATTENDED_TEXT
from hooks_constants.turn_review_gate_constants import REVIEW_CHILD_ENVIRONMENT_VARIABLE, REVIEW_CHILD_MARKER


def is_claude_code_stop(all_hook_input_fields: dict[str, object]) -> bool:
    """Return True for a stop with no Cursor or Codex key, outside a review child."""
    if os.environ.get(REVIEW_CHILD_ENVIRONMENT_VARIABLE) == REVIEW_CHILD_MARKER:
        return False
    return not (
        all_hook_input_fields.get(CURSOR_CONVERSATION_ID_KEY) or all_hook_input_fields.get(CODEX_TURN_ID_KEY)
    )


def is_judge_ready(all_hook_input_fields: dict[str, object]) -> bool:
    """Return True when the judge can read this stop: an attended Claude Code stop no Stop hook held yet, with ``claude`` installed.

    The final reply gate leaves a closing question to the judge on such a stop, so one hook speaks.
    """
    if all_hook_input_fields.get(STOP_HOOK_ACTIVE_KEY) is True or not is_claude_code_stop(all_hook_input_fields):
        return False
    is_attended = os.environ.get(SESSION_ATTENDED_VARIABLE) != UNATTENDED_TEXT
    return is_attended and shutil.which(CLAUDE_EXECUTABLE_NAME) is not None
