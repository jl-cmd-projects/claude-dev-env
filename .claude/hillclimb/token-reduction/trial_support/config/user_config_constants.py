"""Files a Codex or Antigravity session loads from its user home, and the CLI version probe.

The grader's imports never load this module, so its values stay outside ``grader_digest``. It
imports no harness package; the CLI names match ``harness_suites.config.constants``.
"""

import re

CODEX_CLI_NAME = "codex"
ANTIGRAVITY_CLI_NAME = "agy"
USER_CONFIG_DIGEST_LENGTH = 12
SKILL_FILE_NAME = "SKILL.md"
SKILL_AGENT_FOLDER_NAME = "agents"
SKILL_AGENT_FILE_NAME = "openai.yaml"
HIDDEN_NAME_PREFIX = "."
ALL_LOADED_HIDDEN_FOLDER_NAMES = (".system",)
CODEX_CONFIG_FILE_NAME = "config.toml"
CODEX_PLUGINS_TABLE_KEY = "plugins"
CODEX_PLUGIN_ENABLED_KEY = "enabled"
CODEX_PLUGIN_NAME_SEPARATOR = "@"
CODEX_PLUGIN_CACHE_PATH = "plugins/cache"
ALL_CODEX_PLUGIN_MANIFEST_FILES = (".codex-plugin/plugin.json", ".mcp.json", ".app.json")
CODEX_PLUGIN_SKILL_TREE = "skills"
ALL_CODEX_USER_CONFIG_FILES = (
    "config.toml",
    "AGENTS.md",
    "AGENTS.override.md",
    "hooks.json",
)
ALL_CODEX_USER_CONFIG_TREES = ("hooks", "rules", "agents", "memories", "memories_v2/memories")
ALL_CODEX_CONFIG_FILE_KEYS = ("model_instructions_file", "experimental_compact_prompt_file")
CODEX_CONFIG_NAMED_FILE_PREFIX = "config-named/"
CODEX_HOOKS_FILE_NAME = "hooks.json"
HOOKS_NAMED_FILE_PREFIX = "hooks-named/"
ALL_HOOK_SCRIPT_SUFFIXES = (".py", ".mjs", ".js", ".cjs", ".ts", ".sh", ".ps1", ".cmd", ".bat", ".exe")
ALL_PLUGIN_ROOT_PLACEHOLDERS = ("${CLAUDE_PLUGIN_ROOT}", "${PLUGIN_ROOT}")
CODEX_PLUGIN_MANIFEST_PATH = ".codex-plugin/plugin.json"
CODEX_PLUGIN_HOOKS_KEY = "hooks"
CODEX_PLUGIN_HOOK_TREE = "hooks"
PLUGIN_NAMED_FILE_SEGMENT = "named/"
HOOK_COMMAND_PATH_PATTERN = re.compile(r"(?:[A-Za-z]:[\\/]|~/|/)[^\s\"']+")
QUOTED_HOOK_PATH_PATTERN = re.compile(r"[\"']((?:[A-Za-z]:[\\/]|~/|/)[^\"']+)[\"']")
USER_HOME_PATH_PREFIX = "~/"
ALL_CODEX_USER_SKILL_TREES = ("skills",)
ALL_ANTIGRAVITY_USER_CONFIG_FILES = (
    "GEMINI.md",
    "settings.json",
    "config/hooks.json",
    "antigravity-cli/settings.json",
    "antigravity-cli/GEMINI.md",
    "antigravity-cli/AGENTS.md",
    "config/config.json",
    "mcp_config.json",
)
ALL_ANTIGRAVITY_USER_CONFIG_TREES = (
    "antigravity-cli/agents",
    "antigravity-cli/rules",
    "antigravity-cli/mcp",
    "config/plugins",
)
ALL_ANTIGRAVITY_USER_SKILL_TREES = ("antigravity-cli/skills", "skills")
ANTIGRAVITY_USER_HOME_NAME = ".gemini"
ANTIGRAVITY_HOOKS_FILE_NAME = "config/hooks.json"
CLAUDE_HOME_FLAG_PATTERN = re.compile(r"--claude-home[=\s]+(?:[\"']([^\"']+)[\"']|([^\s\"']+))")
CLAUDE_HOME_FILE_PREFIX = "claude-home/"
CLAUDE_HOME_NAMED_FILE_PREFIX = "claude-home-named/"
CLAUDE_SETTINGS_FILE_NAME = "settings.json"
ALL_CODEX_SHARED_SKILL_TREES = (".agents/skills",)
USER_HOME_FILE_PREFIX = "user-home/"
CLI_VERSION_FLAG = "--version"
CLI_VERSION_TIMEOUT_SECONDS = 60
PYCACHE_DIRECTORY_NAME = "__pycache__"
ALL_USER_CONFIG_LAYOUT_BY_CLI = {
    CODEX_CLI_NAME: (
        ALL_CODEX_USER_CONFIG_FILES,
        ALL_CODEX_USER_CONFIG_TREES,
        ALL_CODEX_USER_SKILL_TREES,
    ),
    ANTIGRAVITY_CLI_NAME: (
        ALL_ANTIGRAVITY_USER_CONFIG_FILES,
        ALL_ANTIGRAVITY_USER_CONFIG_TREES,
        ALL_ANTIGRAVITY_USER_SKILL_TREES,
    ),
}
