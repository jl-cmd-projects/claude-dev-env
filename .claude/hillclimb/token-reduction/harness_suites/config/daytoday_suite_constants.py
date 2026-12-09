"""Paths, schema keys and refusals for the ``claude-daytoday`` suite file."""

import re
from pathlib import Path

EVAL_ROOT = Path(__file__).resolve().parents[2]
SUITE_DIRECTORY = EVAL_ROOT / "harness_suites"
DAYTODAY_SUITE_PATH = SUITE_DIRECTORY / "claude_daytoday.json"
DAYTODAY_AGENTS_ROOT = SUITE_DIRECTORY / "daytoday_agents"
DAYTODAY_ARMS_ROOT = SUITE_DIRECTORY / "daytoday_arms"

DAYTODAY_HARNESS = "claude-daytoday"

ALL_DAYTODAY_SUITE_KEYS = frozenset(
    {
        "harness",
        "ladder",
        "max_turns",
        "timeout_seconds",
        "setting_sources",
        "agent",
        "trials_per_task_per_arm",
        "parity_caveats",
        "arms",
    }
)
ALL_DAYTODAY_ARM_KEYS = frozenset(
    {
        "arm",
        "hypothesis",
        "env",
        "settings",
        "agents_json",
        "agent_files",
        "prompt_prefix",
        "append_subagent_system_prompt",
        "extra_cli_arguments",
    }
)
SETTING_SOURCES_KEY = "setting_sources"
SETTINGS_FROM_USER_DELTA_KEY = "settings_from_user_delta"
OVERLAY_FILES_KEY = "overlay_files"
ALL_OPTIONAL_DAYTODAY_ARM_KEYS = frozenset(
    {SETTING_SOURCES_KEY, SETTINGS_FROM_USER_DELTA_KEY, OVERLAY_FILES_KEY}
)
ALL_CLAUDE_CODE_REASONING_EFFORTS = frozenset({"low", "medium", "high", "xhigh", "max"})
ALL_SETTING_SOURCE_NAMES = frozenset({"user", "project", "local"})
USER_SETTING_SOURCE = "user"
SETTING_SOURCE_SEPARATOR = ","
MINIMUM_MAX_TURNS = 1
MINIMUM_TIMEOUT_SECONDS = 1

CLAUDE_CONFIG_DIR_VARIABLE = "CLAUDE_CONFIG_DIR"
PROJECT_DIR_NAME_VARIABLE = "CLAUDE_CODE_PROJECT_DIR_NAME"
UNATTENDED_OPT_IN_FILE_VARIABLE = "CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE"
AUTO_MEMORY_OFF_VARIABLE = "CLAUDE_CODE_DISABLE_AUTO_MEMORY"
ALL_REFUSED_ENVIRONMENT_KEYS = frozenset(
    {
        CLAUDE_CONFIG_DIR_VARIABLE,
        PROJECT_DIR_NAME_VARIABLE,
        UNATTENDED_OPT_IN_FILE_VARIABLE,
        AUTO_MEMORY_OFF_VARIABLE,
        "CLAUDE_CODE_REMOTE_MEMORY_DIR",
        "CLAUDE_COWORK_MEMORY_PATH_OVERRIDE",
        "HOME",
        "USERPROFILE",
    }
)
ENVIRONMENT_KEY_PATTERN = re.compile(r"[A-Z_][A-Z0-9_]*")
SETTINGS_ENVIRONMENT_KEY = "env"

ALL_LAUNCHER_SET_FLAGS = frozenset(
    {
        "-p",
        "--print",
        "--model",
        "--effort",
        "--agent",
        "--agents",
        "--settings",
        "--setting-sources",
        "--output-format",
        "--max-turns",
        "--verbose",
        "--permission-mode",
        "--allowedTools",
        "--allowed-tools",
        "--append-subagent-system-prompt",
        "--append-subagent-system-prompt-file",
        "--resume",
        "-r",
        "--continue",
        "-c",
        "--session-id",
        "--add-dir",
        "--mcp-config",
        "--plugin-dir",
    }
)
FLAG_PREFIX = "-"
FLAG_VALUE_SEPARATOR = "="

ALL_AGENT_DEFINITION_TEXT_KEYS = ("description", "prompt")
AGENT_MARKDOWN_SUFFIX = ".md"
AGENT_FILE_NAME_SEPARATOR = "/"
ALL_CANONICAL_JSON_SEPARATORS = (",", ":")
DAYTODAY_DIGEST_LENGTH = 12
TEXT_ENCODING = "utf-8"

ARM_FILE_PATH_SEPARATOR = "/"
MINIMUM_ARM_PATH_SEGMENTS = 2
ARM_FILE_SEGMENT_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
SETTINGS_DELTA_FILE_SUFFIX = ".json"
OVERLAY_MARKDOWN_SUFFIX = ".md"
OVERLAY_AGENTS_DIRECTORY = "agents"

DELTA_REMOVE_HOOKS_KEY = "remove_hooks"
DELTA_REMOVE_KEYS_KEY = "remove_keys"
DELTA_SET_KEYS_KEY = "set_keys"
ALL_SETTINGS_DELTA_KEYS = frozenset(
    {DELTA_REMOVE_HOOKS_KEY, DELTA_REMOVE_KEYS_KEY, DELTA_SET_KEYS_KEY}
)
HOOK_EVENT_KEY = "event"
HOOK_SCRIPT_KEY = "script"
ALL_HOOK_REMOVAL_KEYS = frozenset({HOOK_EVENT_KEY, HOOK_SCRIPT_KEY})
HOOK_EVENT_PATTERN = re.compile(r"[A-Z][A-Za-z]*")
SETTINGS_HOOKS_KEY = "hooks"
SETTINGS_KEY_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
