"""Files a Claude Code, Codex or Antigravity session loads from its user home, and the CLI version probe.

The grader's imports never load this module, so its values stay outside ``grader_digest``. It
imports no harness package, so the Claude Code ``runner_digest`` that reaches it through
``trial_support.claude_user_config`` holds no suite code; the CLI names match
``harness_suites.config.constants``.
"""

import re

CODEX_CLI_NAME = "codex"
ANTIGRAVITY_CLI_NAME = "agy"
USER_CONFIG_DIGEST_LENGTH = 12
SKILL_FILE_NAME = "SKILL.md"
MEMORY_IMPORT_PATTERN = re.compile(r"(?:^|(?<=\s))@(\S+)")
MEMORY_IMPORT_MAX_DEPTH = 5
MEMORY_FILE_SUFFIX = ".md"
MEMORY_IMPORT_NAME_SEPARATOR = "@"
USER_HOME_IMPORT_PREFIX = "~/"
SKILL_TREE_NAME_SEGMENT = "skills/"
SKILL_AGENT_FOLDER_NAME = "agents"
SKILL_AGENT_FILE_NAME = "openai.yaml"
HIDDEN_NAME_PREFIX = "."
ALL_LOADED_HIDDEN_FOLDER_NAMES = (".system",)
CODEX_CONFIG_FILE_NAME = "config.toml"
CODEX_PLUGINS_TABLE_KEY = "plugins"
CODEX_PROJECTS_TABLE_KEY = "projects"
PATH_SEPARATOR = "/"
WINDOWS_PATH_SEPARATOR = "\\"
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
CODEX_PLUGIN_VERSION_FOLDER_PATTERN = re.compile(r"^(plugins/cache/[^/]+/[^/]+/)[^/]+/")
CODEX_PLUGIN_VERSION_FOLDER_LABEL = r"version/"
CODEX_PLUGIN_VERSION_KEY = "version"
VERSION_PART_SEPARATOR = "."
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
CLAUDE_CODE_CLI = "claude"
ALL_CLAUDE_USER_CONFIG_FILES = (
    "settings.json",
    "CLAUDE.md",
    "AGENTS.md",
    "unattended-adapter.json",
)
ALL_CLAUDE_USER_CONFIG_TREES = (
    "hooks",
    "rules",
    "agents",
    "commands",
    "output-styles",
    "_shared/unattended-adapter",
)
CLAUDE_SETTINGS_FILE_NAME = "settings.json"
CLAUDE_SETTINGS_HOOKS_KEY = "hooks"
CLAUDE_ENABLED_PLUGINS_KEY = "enabledPlugins"
CLAUDE_INSTALLED_PLUGINS_PATH = "plugins/installed_plugins.json"
CLAUDE_INSTALLED_PLUGINS_KEY = "plugins"
CLAUDE_PLUGIN_INSTALL_PATH_KEY = "installPath"
CLAUDE_PLUGIN_SCOPE_KEY = "scope"
CLAUDE_USER_PLUGIN_SCOPE = "user"
CLAUDE_PLUGIN_FILE_PREFIX = "plugin/"
ALL_PLUGIN_MANIFEST_FILES = (".claude-plugin/plugin.json", ".mcp.json")
CLAUDE_PLUGIN_MANIFEST_PATH = ".claude-plugin/plugin.json"
ALL_PLUGIN_COMPONENT_KEYS = ("agents", "commands", "hooks", "outputStyles", "skills", "mcpServers", "lspServers")
PLUGIN_SKILL_COMPONENT_KEY = "skills"
ALL_PLUGIN_CONFIG_TREES = ("hooks", "agents", "commands", "output-styles")
PLUGIN_SKILL_TREE = "skills"
ALL_CLAUDE_USER_SKILL_TREES = ("skills",)
CLAUDE_CONFIG_DIR_VARIABLE = "CLAUDE_CONFIG_DIR"
CLAUDE_USER_HOME_NAME = ".claude"
UNATTENDED_OPT_IN_FILE_VARIABLE = "CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE"
UNATTENDED_OPT_IN_FILE_NAME = "unattended-adapter.json"
ALL_REPOSITORY_ADAPTER_SOURCES = (
    "_shared/unattended-adapter/unattended.json",
    "_shared/unattended-adapter/scripts/unattended_adapter.py",
    "_shared/unattended-adapter/scripts/process_command_line.py",
    "_shared/unattended-adapter/scripts/config/unattended_adapter_scripts_constants/unattended_adapter_constants.py",
    "scripts/account_broker_unattended.py",
    "scripts/dev_env_scripts_constants/account_broker_unattended_constants.py",
)
ACCOUNT_FILE_PREFIX = "account/"
REPOSITORY_FILE_PREFIX = "repository/"
OPT_IN_FILE_LABEL = "opt-in/unattended-adapter.json"
CLAUDE_STATE_FILE_NAME = ".claude.json"
CLAUDE_MCP_SERVERS_KEY = "mcpServers"
CLAUDE_MCP_SERVERS_LABEL = "account/.claude.json#mcpServers"
BROKER_ACCOUNTS_ACTION = "accounts"
BROKER_PRODUCT_FLAG = "--product"
BROKER_ACCOUNTS_KEY = "accounts"
BROKER_ACCOUNT_NAME_KEY = "name"
BROKER_ACCOUNT_HOME_KEY = "home"
BROKER_ACCOUNTS_TIMEOUT_SECONDS = 120
ACCOUNT_DIGEST_PREFIX_LENGTH = 12
NO_ROSTER_ACCOUNT_NAME = "default"
ALL_USER_CONFIG_LAYOUT_BY_CLI = {
    CLAUDE_CODE_CLI: (
        ALL_CLAUDE_USER_CONFIG_FILES,
        ALL_CLAUDE_USER_CONFIG_TREES,
        ALL_CLAUDE_USER_SKILL_TREES,
    ),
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
