"""Constants for the pull request lifecycle skill gate."""

HOOK_EVENT_NAME = "PreToolUse"
PERMISSION_DECISION_REASON_KEY = "permissionDecisionReason"
DENY_DECISION = "deny"
GATE_NAME = "pull request lifecycle"
SHELL_TOOL_NAMES = frozenset({"Bash", "PowerShell"})
ALL_TRANSCRIPT_PATH_FIELDS = ("transcript_path", "agent_transcript_path")
SESSION_TRANSCRIPT_PATH_FIELD = "transcript_path"
AGENT_ID_FIELD = "agent_id"
AGENT_ID_PATTERN = r"[A-Za-z0-9_-]+"
SUBAGENT_TRANSCRIPT_DIRECTORY_NAME = "subagents"
SUBAGENT_TRANSCRIPT_FILE_TEMPLATE = "agent-{agent_id}.jsonl"
PYTHON_OPTIONS_WITH_VALUE = frozenset({"-X", "-W"})
