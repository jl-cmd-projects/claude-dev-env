"""Constants for the plugin session baseline and the plugin change warning hooks."""

from __future__ import annotations

__all__ = [
    "AGENTS_HOME_DIRECTORY_NAME",
    "AGENTS_HOME_FLAG",
    "BASELINE_PLUGINS_KEY",
    "BASELINE_RECORD_FILE_TEMPLATE",
    "BASELINE_RECORD_TEMPORARY_PREFIX",
    "BASELINE_TEXT_ENCODING",
    "BASELINE_WARNED_KEY",
    "CLAUDE_CONFIG_DIR_ENV_VAR",
    "CLAUDE_HOME_FLAG",
    "DEFAULT_CLAUDE_CONFIG_DIRECTORY_NAME",
    "INSTALLED_PLUGINS_FILE_NAME",
    "INSTALLED_PLUGINS_RECORD_KEY",
    "INSTALL_PATH_FIELD",
    "LINK_PLUGIN_SKILLS_SCRIPT_NAME",
    "LINK_REPAIR_TIMEOUT_SECONDS",
    "PLUGINS_DIRECTORY_NAME",
    "PLUGIN_CHANGE_WARNING_TEMPLATE",
    "PLUGIN_ID_SEPARATOR",
    "SESSION_ID_FIELD",
    "SESSION_SOURCE_FIELD",
    "SKILLS_DIRECTORY_NAME",
    "STARTUP_SOURCE",
    "SYNC_DEV_ENV_SCRIPTS_DIRECTORY_NAME",
    "SYNC_DEV_ENV_SKILL_DIRECTORY_NAME",
    "USER_PROMPT_SUBMIT_EVENT_NAME",
    "VERSION_FIELD",
]

AGENTS_HOME_DIRECTORY_NAME = ".agents"
AGENTS_HOME_FLAG = "--agents-home"
CLAUDE_CONFIG_DIR_ENV_VAR = "CLAUDE_CONFIG_DIR"
CLAUDE_HOME_FLAG = "--claude-home"
DEFAULT_CLAUDE_CONFIG_DIRECTORY_NAME = ".claude"
PLUGINS_DIRECTORY_NAME = "plugins"
SKILLS_DIRECTORY_NAME = "skills"
SYNC_DEV_ENV_SKILL_DIRECTORY_NAME = "sync-dev-env"
SYNC_DEV_ENV_SCRIPTS_DIRECTORY_NAME = "scripts"
LINK_PLUGIN_SKILLS_SCRIPT_NAME = "link_plugin_skills.py"
LINK_REPAIR_TIMEOUT_SECONDS = 15
INSTALLED_PLUGINS_FILE_NAME = "installed_plugins.json"
INSTALLED_PLUGINS_RECORD_KEY = "plugins"
VERSION_FIELD = "version"
INSTALL_PATH_FIELD = "installPath"

SESSION_ID_FIELD = "session_id"
SESSION_SOURCE_FIELD = "source"
STARTUP_SOURCE = "startup"
USER_PROMPT_SUBMIT_EVENT_NAME = "UserPromptSubmit"

BASELINE_RECORD_FILE_TEMPLATE = "plugin-session-baseline-{session_file_id}.json"
BASELINE_RECORD_TEMPORARY_PREFIX = "plugin-session-baseline-"
BASELINE_TEXT_ENCODING = "utf-8"
BASELINE_PLUGINS_KEY = "plugins"
BASELINE_WARNED_KEY = "warned"

PLUGIN_ID_SEPARATOR = ", "
PLUGIN_CHANGE_WARNING_TEMPLATE = (
    "Plugin files changed after this session started: {plugin_ids}."
    " This session keeps the plugin versions it loaded at start, so their new skills,"
    " commands, and hooks stay unavailable here. Restart Claude Code to load them."
)
