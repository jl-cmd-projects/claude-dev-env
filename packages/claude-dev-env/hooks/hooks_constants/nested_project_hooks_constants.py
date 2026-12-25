"""Configuration constants for the ``nested_project_hooks`` forwarder."""

from __future__ import annotations

PROJECT_DIRECTORY_ENVIRONMENT_VARIABLE: str = "CLAUDE_PROJECT_DIR"
CHECKOUT_MARKER_NAME: str = ".git"
SETTINGS_DIRECTORY_NAME: str = ".claude"
SETTINGS_FILE_NAME: str = "settings.json"
SETTINGS_ENCODING: str = "utf-8"

HOOKS_KEY: str = "hooks"
MATCHER_KEY: str = "matcher"
HOOK_TYPE_KEY: str = "type"
COMMAND_HOOK_TYPE: str = "command"
COMMAND_KEY: str = "command"
TIMEOUT_KEY: str = "timeout"
DEFAULT_HOOK_TIMEOUT_SECONDS: float = 600.0
ALL_MATCH_EVERYTHING_MATCHERS: frozenset[str] = frozenset({"", "*"})

HOOK_EVENT_NAME_KEY: str = "hook_event_name"
PRE_TOOL_USE_EVENT: str = "PreToolUse"
SESSION_START_EVENT: str = "SessionStart"
USER_PROMPT_SUBMIT_EVENT: str = "UserPromptSubmit"
ALL_MATCH_TARGET_KEYS_BY_EVENT: dict[str, str] = {
    PRE_TOOL_USE_EVENT: "tool_name",
    SESSION_START_EVENT: "source",
    USER_PROMPT_SUBMIT_EVENT: "prompt",
}
ALL_RUN_BUDGET_SECONDS_BY_EVENT: dict[str, float] = {
    PRE_TOOL_USE_EVENT: 118,
    SESSION_START_EVENT: 1798,
    USER_PROMPT_SUBMIT_EVENT: 118,
}
CUT_OFF_CHILD_LINE_TEMPLATE: str = "nested_project_hooks: {checkout}: {command!r} {outcome}\n"
NOT_STARTED_OUTCOME: str = "did not start, no run time left"
STOPPED_OUTCOME_TEMPLATE: str = "stopped after {seconds:.1f} s, its output is dropped"

ALL_SHELL_PROGRAM_NAMES: tuple[str, ...] = ("bash", "sh")
SHELL_COMMAND_FLAG: str = "-c"

BLOCKING_EXIT_CODE: int = 2
DENY_PERMISSION_DECISION: str = "deny"
ASK_PERMISSION_DECISION: str = "ask"
ALL_FORWARDED_PERMISSION_DECISIONS: tuple[str, ...] = (DENY_PERMISSION_DECISION, ASK_PERMISSION_DECISION)
ADDITIONAL_CONTEXT_KEY: str = "additionalContext"
CONTEXT_SECTION_SEPARATOR: str = "\n\n"

SESSION_ID_KEY: str = "session_id"
SOURCE_KEY: str = "source"
CWD_KEY: str = "cwd"
CATCH_UP_SESSION_START_SOURCE: str = "startup"
ALL_STARTED_STATE_PATH_PARTS: tuple[str, ...] = (".claude", "state", "nested-project-hooks")
CLAIMED_MARKER_SUFFIX: str = ".claimed"
STARTUP_CLAIM_TEXT: str = "startup"
DONE_MARKER_SUFFIX: str = ".done"
LOG_FILE_SUFFIX: str = ".log"
REPORTED_MARKER_SUFFIX: str = ".reported"
TAKEOVER_MARKER_TEMPLATE: str = "{claim}.takeover-{generation}"
CATCH_UP_FLAG: str = "--catch-up"
CATCH_UP_ARGUMENT_COUNT: int = 4
CATCH_UP_WAIT_SECONDS: float = 60.0
CATCH_UP_POLL_SECONDS: float = 0.25
CATCH_UP_STALE_SLACK_SECONDS: float = 60.0
STARTUP_RUNNING_NOTE_TEMPLATE: str = "nested_project_hooks: {checkout}: its start hooks are still running."
RUNNING_NOTE_TEMPLATE: str = (
    "nested_project_hooks: {checkout} was attached after SessionStart; its start hooks are still running. Log: {log}"
)
FINISHED_NOTE_TEMPLATE: str = (
    "nested_project_hooks: {checkout} was attached after SessionStart; its start hooks ran. Log: {log}\n{output}"
)
CHECKOUT_NAME_SEPARATOR: str = ", "
LATE_GATE_BUDGET_SHARE: float = 0.5
GATE_START_HEADROOM_SECONDS: float = 1.0
DEFERRED_CALL_TEMPLATE: str = (
    "nested_project_hooks: {checkouts}: start hooks still running, so this call's gates from that checkout have not run. Retry the call once they finish."
)
GATE_CUT_OFF_CALL_TEMPLATE: str = (
    "nested_project_hooks: {checkouts}: a gate from a checkout whose setup just finished ran out of time, so this call is held. Retry the call."
)
SESSION_ENV_FILE_VARIABLE: str = "CLAUDE_ENV_FILE"
ALL_SESSION_ENV_PATH_PARTS: tuple[str, ...] = (".claude", "session-env")
CATCH_UP_ENV_FILE_TEMPLATE: str = "sessionstart-nested-{checkout}.sh"
