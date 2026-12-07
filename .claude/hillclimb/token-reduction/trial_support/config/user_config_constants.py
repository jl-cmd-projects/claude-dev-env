"""Files a Codex or Antigravity session loads from its user home, and the CLI version probe.

The grader's imports never load this module, so its values stay outside ``grader_digest``.
"""

from harness_suites.config.constants import ANTIGRAVITY_CLI, CODEX_CLI

USER_CONFIG_DIGEST_LENGTH = 12
SKILL_FILE_NAME = "SKILL.md"
ALL_CODEX_USER_CONFIG_FILES = (
    "config.toml",
    "AGENTS.md",
    "AGENTS.override.md",
    "hooks.json",
)
ALL_CODEX_USER_CONFIG_TREES = ("hooks", "rules", "agents")
ALL_CODEX_USER_SKILL_TREES = ("skills",)
ALL_ANTIGRAVITY_USER_CONFIG_FILES = (
    "GEMINI.md",
    "settings.json",
    "antigravity-cli/settings.json",
    "antigravity-cli/GEMINI.md",
    "antigravity-cli/AGENTS.md",
)
ALL_ANTIGRAVITY_USER_CONFIG_TREES = ("antigravity-cli/agents", "antigravity-cli/rules")
ALL_ANTIGRAVITY_USER_SKILL_TREES = ("antigravity-cli/skills",)
ANTIGRAVITY_USER_HOME_NAME = ".gemini"
CLI_VERSION_FLAG = "--version"
CLI_VERSION_TIMEOUT_SECONDS = 60
PYCACHE_DIRECTORY_NAME = "__pycache__"
ALL_USER_CONFIG_LAYOUT_BY_CLI = {
    CODEX_CLI: (
        ALL_CODEX_USER_CONFIG_FILES,
        ALL_CODEX_USER_CONFIG_TREES,
        ALL_CODEX_USER_SKILL_TREES,
    ),
    ANTIGRAVITY_CLI: (
        ALL_ANTIGRAVITY_USER_CONFIG_FILES,
        ALL_ANTIGRAVITY_USER_CONFIG_TREES,
        ALL_ANTIGRAVITY_USER_SKILL_TREES,
    ),
}
