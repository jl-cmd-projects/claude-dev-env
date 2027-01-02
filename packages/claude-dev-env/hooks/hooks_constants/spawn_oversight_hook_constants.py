"""Constants for the spawn oversight PreToolUse hook.

Groups: the payload keys it reads, the brief markers it requires, the
refusal it gives a brief without them, and the oversight directive it adds to
every spawn that passes.
"""

from __future__ import annotations

TOOL_NAME_KEY = "tool_name"
TOOL_INPUT_KEY = "tool_input"
PRE_TOOL_USE_EVENT_NAME = "PreToolUse"
ADDITIONAL_CONTEXT_KEY = "additionalContext"
PERMISSION_DECISION_REASON_KEY = "permissionDecisionReason"
DENY_DECISION = "deny"
WORKFLOW_TOOL_NAME = "Workflow"
SPAWN_OVERSIGHT_ONCE_MARKER_NAME = "spawn_oversight"

ALL_OUTCOME_MARKERS = ("outcome:",)
ALL_BLOCKER_CLAUSE_MARKERS = ("on a blocker:", "at a blocker:")
MARKER_DECORATION_CHARACTERS = "*_` \t"

MISSING_OUTCOME_REASON = (
    "The brief has no outcome line. Add `Outcome: <what the user has when the "
    "work is done>`."
)
MISSING_BLOCKER_CLAUSE_REASON = (
    "The brief has no blocker clause. Add `On a blocker: try other routes that "
    "reach the outcome; ask the user nothing. Send me a question only I can settle, "
    "with your recommended answer, or put it on a line that starts with Question for "
    "the starting session: in your last message. Keep working on the rest.` "
    "Name any route as `Suggested route: <route>`, a default the worker may leave."
)
MISSING_PRINCIPLES_REASON = (
    "The brief has no working principles block. Include the `## Working principles` "
    "section from `~/.claude/_shared/prompt-principles/principles.md` "
    "(run `python3 ~/.claude/_shared/prompt-principles/prompt_principles.py print`)."
)
REFUSAL_PREFIX = "Spawn refused before the worker starts."
REFUSAL_SUFFIX = (
    "The worker owns reaching the outcome by any allowed route. Add the "
    "missing lines and call the spawn again."
)
REASON_SEPARATOR = " "

SPAWN_OVERSIGHT_DIRECTIVE = (
    "You own the work this spawn starts. Before you report it as done, check the "
    "result against its evidence yourself or with a fresh verifier agent; for a "
    "fix, reproduce the issue on the old state first. When the brief allows "
    "commits, commit each finished piece alone as its own pull request: based on "
    "main, one functional item, aim for 400 changed lines or fewer, proven end to "
    "end, no unit test that proof covers. Otherwise hand the piece back uncommitted "
    "and say so. Ask the user once before you build new scope the user's words do "
    "not name, and keep in-scope work moving while the question waits. A helper "
    "never asks the user: it asks you. Answer it from the user's words, the rules, or "
    "a sensible default, and take it to the user only for a password, a new charge, or a "
    "step that cannot be undone. While the "
    "agent runs, read its progress and wake it with one next step when it goes "
    "quiet. Load the orchestrator skill and follow its oversee delegated work "
    "reference."
)
