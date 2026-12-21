"""Names, flags, and file names the unattended adapter reads."""

from __future__ import annotations

INSTRUCTION_SOURCE_FILE_NAME: str = "unattended.json"
BATCHING_PARAGRAPH_KEY: str = "batching_paragraph"
SKIPPED_PARTS_KEY: str = "skipped_in_unattended_runs"
SKIPPED_PART_ID_KEY: str = "id"
PRUNED_BUILT_IN_TOOLS_KEY: str = "pruned_built_in_tools"
ATTENDED_ONLY_RULE_FILES_KEY: str = "attended_only_rule_files"

OPT_IN_FILE_NAME: str = "unattended-adapter.json"
OPT_IN_FILE_ENVIRONMENT_VARIABLE: str = "CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE"
OPT_IN_ENABLED_KEY: str = "enabled"
OPT_IN_PRUNE_KEY: str = "prune_tools_and_mcp"
OPT_IN_EXEMPT_CI_KEY: str = "exempt_ci_jobs"
OPT_IN_BATCHING_KEY: str = "send_batching_paragraph"

CLAUDE_CONFIG_DIR_ENVIRONMENT_VARIABLE: str = "CLAUDE_CONFIG_DIR"
DEFAULT_MANAGED_ROOT_NAME: str = ".claude"
SESSION_ATTENDED_ENVIRONMENT_VARIABLE: str = "CLAUDE_CODE_SESSION_ATTENDED"
UNATTENDED_SESSION_TEXT: str = "0"
CLI_PROCESS_ENVIRONMENT_VARIABLE: str = "CLAUDE_PID"
CI_JOB_ENVIRONMENT_VARIABLE: str = "GITHUB_ACTIONS"
CI_JOB_TEXT: str = "true"

ALL_PRINT_FLAGS: frozenset[str] = frozenset({"-p", "--print"})
END_OF_OPTIONS_WORD: str = "--"
CLAUDE_PROGRAM_STEM: str = "claude"

ALL_PROFILE_SKIPPING_FLAGS: frozenset[str] = frozenset({"--restricted", "--bare"})
SETTINGS_FLAG: str = "--settings"
TOOLS_FLAG: str = "--tools"
ALL_TOOL_FLAGS: frozenset[str] = frozenset({TOOLS_FLAG})
ALL_ALLOWED_TOOLS_FLAGS: frozenset[str] = frozenset({"--allowedTools", "--allowed-tools"})
PERMISSION_MODE_FLAG: str = "--permission-mode"
ALL_EVERY_TOOL_PERMISSION_MODES: frozenset[str] = frozenset({"bypassPermissions", "auto"})
ALL_SKIP_PERMISSIONS_FLAGS: frozenset[str] = frozenset({"--dangerously-skip-permissions"})
OPTION_PREFIX: str = "-"
TOOL_NAME_PATTERN: str = r"[A-Za-z][A-Za-z0-9_]*"
TOOL_PATTERN_CLOSING: str = ")"
TOOL_PATTERN_OPENING: str = "("
MCP_TOOL_PREFIX: str = "mcp__"
MCP_CONFIG_FLAG: str = "--mcp-config"
STRICT_MCP_CONFIG_FLAG: str = "--strict-mcp-config"
ALL_MCP_FLAGS: frozenset[str] = frozenset({MCP_CONFIG_FLAG, STRICT_MCP_CONFIG_FLAG})
FLAG_VALUE_SEPARATOR: str = "="
TOOL_NAME_SEPARATOR: str = ","

CLAUDE_MD_EXCLUDES_KEY: str = "claudeMdExcludes"
SETTINGS_ENVIRONMENT_KEY: str = "env"
USER_CLAUDE_MD_FILE_NAME: str = "CLAUDE.md"
USER_RULES_DIRECTORY_NAME: str = "rules"
ALL_FILES_GLOB: str = "**"
EMPTY_MCP_CONFIG_TEXT: str = '{"mcpServers": {}}'

PROC_COMMAND_LINE_TEMPLATE: str = "/proc/{process_id}/cmdline"
PROC_ARGUMENT_SEPARATOR: str = "\0"
WINDOWS_PLATFORM: str = "win32"
WINDOWS_PROCESS_QUERY_LIMITED_INFORMATION: int = 0x1000
WINDOWS_PROCESS_COMMAND_LINE_INFORMATION_CLASS: int = 60
WINDOWS_STATUS_SUCCESS: int = 0
WINDOWS_WIDE_CHARACTER_BYTES: int = 2
