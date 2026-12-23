#!/usr/bin/env python3
"""PreToolUse hook that denies a chat message or question holding a text-art diagram."""

from __future__ import annotations

import json
import sys
from pathlib import Path

hooks_directory = str(Path(__file__).resolve().parent.parent)
if hooks_directory not in sys.path:
    sys.path.insert(0, hooks_directory)

from blocking.text_art_detector import text_art_line
from harness.user_messages import user_facing_text
from hooks_constants.final_reply_gate_constants import TRANSCRIPT_PATH_KEY
from hooks_constants.hook_block_logger import log_hook_block
from hooks_constants.plain_language_post_gate_constants import DENY_DECISION
from hooks_constants.pre_tool_use_stdin import print_decision_from_stdin
from hooks_constants.text_art_gate_constants import (
    DENY_REASON,
    HOOK_EVENT_NAME,
    SYMBOL_CELL_PATTERN,
    TOOL_INPUT_KEY,
    TOOL_NAME_KEY,
)


def decision_for(all_payload_fields: dict[str, object]) -> dict[str, object] | None:
    """Return a deny for a message that draws a diagram in text, else None."""
    fields_text = json.dumps(all_payload_fields.get(TOOL_INPUT_KEY), ensure_ascii=False)
    message_text = user_facing_text(json.loads(SYMBOL_CELL_PATTERN.sub('""', fields_text)))
    matched_line = text_art_line(message_text, all_payload_fields.get(TRANSCRIPT_PATH_KEY))
    if matched_line is None:
        return None
    log_hook_block(
        Path(__file__).name,
        HOOK_EVENT_NAME,
        DENY_REASON,
        tool_name=str(all_payload_fields.get(TOOL_NAME_KEY)),
        offending_input_preview=matched_line,
    )
    return {
        "hookSpecificOutput": {
            "hookEventName": HOOK_EVENT_NAME,
            "permissionDecision": DENY_DECISION,
            "permissionDecisionReason": DENY_REASON,
        }
    }


def main() -> int:
    """Read one PreToolUse payload, print a deny when needed, and exit zero."""
    return print_decision_from_stdin(decision_for)


if __name__ == "__main__":
    sys.exit(main())
