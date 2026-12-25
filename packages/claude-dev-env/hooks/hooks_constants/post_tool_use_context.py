"""Shared stdout emitter and reader for PostToolUse hooks that add context."""

from __future__ import annotations

import json
import sys

from hooks_constants.bash_post_call_dispatcher_constants import (
    ADDITIONAL_CONTEXT_KEY,
    POST_TOOL_USE_HOOK_EVENT_NAME,
)
from hooks_constants.hook_specific_output_keys import (
    HOOK_EVENT_NAME_KEY,
    HOOK_SPECIFIC_OUTPUT_KEY,
)


def write_post_tool_use_context_to_stdout(context_text: str) -> None:
    """Write one PostToolUse additionalContext payload to stdout.

    A hosted hook writes its note here and the Bash PostToolUse dispatcher
    reads it back, joins it with the other hooks' notes, and writes the joined
    text here in turn. Both ends of that hop share this one payload shape
    rather than each carrying a copy of it.

    Args:
        context_text: The advisory text the dispatcher forwards.
    """
    payload = {
        HOOK_SPECIFIC_OUTPUT_KEY: {
            HOOK_EVENT_NAME_KEY: POST_TOOL_USE_HOOK_EVENT_NAME,
            ADDITIONAL_CONTEXT_KEY: context_text,
        }
    }
    sys.stdout.write(json.dumps(payload))
    sys.stdout.flush()


def hook_output_object(captured_stdout: str) -> dict[str, object] | None:
    """Return the JSON object a hosted hook printed, or None for anything else."""
    if not captured_stdout.strip():
        return None
    try:
        hook_output = json.loads(captured_stdout)
    except json.JSONDecodeError:
        return None
    return hook_output if isinstance(hook_output, dict) else None


def additional_context_from_hook_output(captured_stdout: str) -> str | None:
    """Return the additionalContext string a hosted hook printed, or None.

    Empty output, non-JSON output, and JSON without a non-empty
    ``hookSpecificOutput.additionalContext`` string all return None.
    """
    hook_output = hook_output_object(captured_stdout)
    if hook_output is None:
        return None
    hook_specific_output = hook_output.get(HOOK_SPECIFIC_OUTPUT_KEY)
    if not isinstance(hook_specific_output, dict):
        return None
    additional_context = hook_specific_output.get(ADDITIONAL_CONTEXT_KEY)
    if not isinstance(additional_context, str) or not additional_context.strip():
        return None
    return additional_context
