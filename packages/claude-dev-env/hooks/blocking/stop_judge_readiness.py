"""Tell whether the stop judge reads a stop, with no import beyond constants, so any Stop hook can ask."""

from __future__ import annotations

import os
import shutil

from hooks_constants.closing_reply_judge_constants import CLAUDE_EXECUTABLE_NAME
from hooks_constants.open_tasks_stop_gate_constants import CURSOR_CONVERSATION_ID_KEY
from hooks_constants.spawn_readiness_hook_constants import CODEX_TURN_ID_KEY
from hooks_constants.stop_judge_constants import SESSION_ATTENDED_VARIABLE, UNATTENDED_TEXT
from hooks_constants.turn_review_gate_constants import REVIEW_CHILD_ENVIRONMENT_VARIABLE, REVIEW_CHILD_MARKER
from hooks_constants.unattended_session import is_unattended_adapter_session


def is_claude_code_stop(all_hook_input_fields: dict[str, object]) -> bool:
    """Return True for a stop with no Cursor or Codex key, outside a review child."""
    if os.environ.get(REVIEW_CHILD_ENVIRONMENT_VARIABLE) == REVIEW_CHILD_MARKER:
        return False
    return not (
        all_hook_input_fields.get(CURSOR_CONVERSATION_ID_KEY) or all_hook_input_fields.get(CODEX_TURN_ID_KEY)
    )


def is_judge_ready(all_hook_input_fields: dict[str, object]) -> bool:
    """Return True when the judge owns closing questions on this stop: an attended Claude Code stop outside the unattended adapter, with ``claude`` installed.

    The final reply gate leaves a closing question to the judge on such a stop, held or not, so the judge's one nudge per prompt is the only one.
    """
    if not is_claude_code_stop(all_hook_input_fields) or is_unattended_adapter_session():
        return False
    is_attended = os.environ.get(SESSION_ATTENDED_VARIABLE) != UNATTENDED_TEXT
    return is_attended and shutil.which(CLAUDE_EXECUTABLE_NAME) is not None
