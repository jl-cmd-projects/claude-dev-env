"""Constants for the subagent effort route.

Groups: where the hand-edited effort levels file lives and the keys it uses,
the built-in levels used when that file is missing or invalid, the tool input
keys, the auto permission mode, and the hook output text.
"""

from __future__ import annotations

from pathlib import Path

EFFORT_LEVELS_PATH = Path(__file__).resolve().parent / "subagent_effort_levels.json"
ALLOWED_EFFORTS_KEY = "allowed"
DEFAULT_EFFORT_KEY = "default"
EFFORT_LEVELS_FALLBACK_DIAGNOSTIC = (
    "subagent effort route: {path} is missing or invalid ({problem}); using the built-in effort levels.\n"
)
ALL_KNOWN_EFFORT_NAMES = ("low", "medium", "high", "xhigh", "max")

ALL_BUILT_IN_EFFORT_LEVELS_BY_FAMILY: dict[str, dict[str, object]] = {
    "opus": {ALLOWED_EFFORTS_KEY: ("low", "medium", "high"), DEFAULT_EFFORT_KEY: "low"},
    "sonnet": {ALLOWED_EFFORTS_KEY: ("low", "medium"), DEFAULT_EFFORT_KEY: "low"},
    "fable": {ALLOWED_EFFORTS_KEY: ("low",), DEFAULT_EFFORT_KEY: "low"},
    "haiku": {
        ALLOWED_EFFORTS_KEY: ("low", "medium"),
        DEFAULT_EFFORT_KEY: "low",
    },
}

MODEL_INPUT_KEY = "model"
EFFORT_INPUT_KEY = "effort"
SUBAGENT_TYPE_INPUT_KEY = "subagent_type"
FORK_SUBAGENT_TYPE = "fork"

TOOL_INPUT_KEY = "tool_input"
TRANSCRIPT_PATH_KEY = "transcript_path"
TRANSCRIPT_ENTRY_TYPE_KEY = "type"
TRANSCRIPT_ASSISTANT_TYPE = "assistant"
TRANSCRIPT_MESSAGE_KEY = "message"
TRANSCRIPT_TAIL_BYTES = 2_000_000
SEEK_FROM_FILE_END = 2

ADDITIONAL_CONTEXT_KEY = "additionalContext"
ROUTED_CONTEXT_TEMPLATE = (
    "Subagent model and effort rule: this {family} spawn now runs at {effort} effort."
)

PERMISSION_MODE_KEY = "permission_mode"
AUTO_PERMISSION_MODE = "auto"
DENY_DECISION = "deny"
EFFORT_NAME_SEPARATOR = ", "
AUTO_MODE_REFUSAL_TEMPLATE = (
    'Subagent model and effort rule: send this same call again with effort "{effort}". '
    "A {family} spawn may run at: {allowed}. "
    "Auto mode has already reviewed this call, so a hook that changes it would lose this call "
    "and the others sent with it."
)
