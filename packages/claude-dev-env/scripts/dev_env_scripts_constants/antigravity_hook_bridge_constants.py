"""Constants for the Antigravity-to-Claude/Codex lifecycle hook bridge."""

from __future__ import annotations

import re

DEFAULT_TIMEOUT_SECONDS = 30
MAX_TIMEOUT_SECONDS = 60
STATE_DIRECTORY_NAME = "antigravity-hook-bridge"
CONTEXT_SEPARATOR = "\n\n"
CLAUDE_DIRECTORY_NAME = ".claude"
SETTINGS_FILE_NAME = "settings.json"
CLAUDE_CONFIG_DIR_ENV = "CLAUDE_CONFIG_DIR"
CLAUDE_CODE_REMOTE_ENV = "CLAUDE_CODE_REMOTE"
CLAUDE_PROJECT_DIR_ENV = "CLAUDE_PROJECT_DIR"
ANTIGRAVITY_HOOK_BRIDGE_ENV = "ANTIGRAVITY_HOOK_BRIDGE"
ANTIGRAVITY_HOOK_BRIDGE_ENV_VALUE = "1"
ALL_ANTIGRAVITY_SKIPPED_PRE_TOOL_USE_HOOKS = ("agent_quota_throttle_hook.py", "blocking/ask_judge.py")
SCOPE_GLOBAL = "global"
SCOPE_WORKSPACE = "workspace"
SCOPE_ALL = "all"
EXIT_CODE_BLOCK = 2
DECISION_ALLOW = "allow"
DECISION_DENY = "deny"
DECISION_ASK = "ask"

ALL_ANTIGRAVITY_TO_CLAUDE_TOOLS: dict[str, str] = {
    "run_command": "Bash",
    "write_file": "Write",
    "write_to_file": "Write",
    "edit_file": "Edit",
    "replace_file_content": "Edit",
    "multi_replace_file_content": "MultiEdit",
    "read_file": "Read",
    "view_file": "Read",
    "read_url_content": "WebFetch",
    "invoke_subagent": "Agent",
    "run_workflow": "Workflow",
    "ask_question": "AskUserQuestion",
    "grep_search": "Grep",
    "find_by_name": "Glob",
    "list_dir": "Glob",
}
MULTI_EDIT_CLAUDE_TOOL_NAME = "MultiEdit"
SWARM_TOOL_NAME = "swarm"
SWARM_ADD_ACTION = "add"
SWARM_ADD_CLAUDE_TOOL_NAME = "Agent"
SUBAGENT_STOP_EVENT = "SubagentStop"
SUBAGENT_SYSTEM_SOURCE = "SYSTEM"
ANTIGRAVITY_GENERIC_TYPE = "GENERIC"
ANTIGRAVITY_SYSTEM_CLOSE_TAG = "</SYSTEM_MESSAGE>"
TRANSCRIPT_COMPACT_NAME = "transcript.jsonl"
TRANSCRIPT_FULL_NAME = "transcript_full.jsonl"
SUBAGENT_CREATED_MARKER = "Created the following subagent:"
MAX_SEEN_SUBAGENT_STOPS = 200
SUBAGENT_CREATED_PATTERN = re.compile(
    r'^(?:(?:Created|Completed) At: [^\n]*\n)*Created the following subagent:\s*\{[^{}]*?"conversationId"\s*:\s*"([^"]+)"',
    re.DOTALL,
)
SUBAGENT_MESSAGE_HEADER_PATTERN = re.compile(
    r"(?:^|\n)\[Message\]\s+timestamp=\S+\s+sender=([^\s/]+)\s+priority=\S+\s+content=",
)

GIT_FOR_WINDOWS_KEY = r"SOFTWARE\GitForWindows"
