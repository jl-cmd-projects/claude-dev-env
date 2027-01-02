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
ALL_EVENTS_A_REFUSAL_ENDS = ("PreToolUse", "UserPromptSubmit", "Stop")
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
MCP_LAZY_TOOL_NAME = "call_mcp_tool"
MCP_EAGER_GITHUB_SERVER_PATTERN = r"mcp_(?:[^_].*?)?github.*?_"
MCP_GITHUB_GATED_TOOL_PATTERN = (
    r"actions_run_trigger|add_issue_comment|add_reply_to_pull_request_comment|create_or_update_file|create_pull_request|create_pull_request_with_copilot"
    r"|delete_file|enable_pr_auto_merge|enable_pull_request_auto_merge|issue_write|merge_pull_request|pull_request_review_write"
    r"|push_files|resolve_review_thread|sub_issue_write|subscribe_pr_activity|update_issue_comment|update_pull_request"
)
MCP_GITHUB_ANY_TOOL_PATTERN = (
    r"(?:actions|add|assign|create|custom_properties|delete|disable|discussion_comment|dismiss|enable|find|fork|get|github_support|hide|issue|label|list"
    r"|manage|mark|merge|projects|pull_request|push|remove|repository|reprioritize|request|resolve|run|search|set|star|sub_issue|submit|ui|unhide|unresolve|unstar|update)_.+"
)
ALL_MCP_EAGER_GITHUB_PATTERNS = tuple(
    re.compile(
        f"{MCP_EAGER_GITHUB_SERVER_PATTERN}(?P<tool>{each_tool_pattern})",
        re.IGNORECASE,
    )
    for each_tool_pattern in (
        MCP_GITHUB_GATED_TOOL_PATTERN,
        MCP_GITHUB_ANY_TOOL_PATTERN,
    )
)
MCP_GITHUB_SERVER_NAME = "github"
MCP_REVIEW_WRITE_METHOD_KEY = "method"
REVIEW_THREAD_RESOLVE_PATTERN = re.compile(r"resolve_(?:review_)?thread", re.IGNORECASE)
TRANSCRIPT_USER_TYPE = "USER_INPUT"
TRANSCRIPT_USER_SOURCE = "USER_EXPLICIT"
TRANSCRIPT_MODEL_SOURCE = "MODEL"
TRANSCRIPT_PLANNER_TYPE = "PLANNER_RESPONSE"
TRANSCRIPT_SYSTEM_SOURCE = "SYSTEM"
TRANSCRIPT_DONE_STATUS = "DONE"
TRANSCRIPT_COMMAND_EXIT_PATTERN = re.compile(
    r"^Command exited with code (?P<code>-?\d+)", re.MULTILINE
)
TRANSCRIPT_TASK_FINISHED_PATTERN = re.compile(
    r"[^\[]*\[Message\] timestamp=\S+ sender=(?P<task>\S+/task-(?P<step>\d+)) priority=\S+ "
    r'content=Task id "(?P=task)" finished with result:'
)
TRANSCRIPT_COPY_PREFIX = "claude-transcript-"
MCP_CLAUDE_TOOL_NAME_PREFIX = "mcp__"
MCP_CLAUDE_TOOL_NAME_TEMPLATE = "mcp__{server}__{tool}"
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
ALL_WINDOWS_TREE_KILL_WORDS = ("taskkill", "/T", "/F")
WINDOWS_PROCESS_ID_FLAG = "/PID"
WINDOWS_TREE_KILL_SECONDS = 2
