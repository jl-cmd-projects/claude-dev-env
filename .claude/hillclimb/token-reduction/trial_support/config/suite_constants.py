"""Names, labels, keys and file names of the CLI suite runs and the Claude web capture runs.

The grader's imports never load this module, so its values stay outside ``grader_digest``.
"""

import re

from harness_suites.config.constants import ANTIGRAVITY_CLI, CODEX_CLI

CLAUDE_BROKER_PRODUCT = "claude"
CODEX_BROKER_PRODUCT = "codex"
BROKER_CHILD_EXIT_CODE_KEY = "child_exit_code"
CHILD_NOT_STARTED_EXIT_CODE = 127
FAILURE_CODEX_COMMAND_FAILED = "codex-command-failed"
FAILURE_CODEX_NOT_STARTED = "codex-not-started"

USER_CONFIG_DIGEST_LENGTH = 12
SKILL_FILE_NAME = "SKILL.md"
ALL_CODEX_USER_CONFIG_FILES = ("config.toml", "AGENTS.md", "AGENTS.override.md", "hooks.json")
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

CLI_VERSION_KEY = "cli_version"
SUITE_DIGEST_KEY = "suite_digest"
SUITE_DIGEST_LENGTH = 12
SUITE_HARNESS_KEY = "suite_harness"
SUITE_PATH_KEY = "suite_path"
USER_CONFIG_DIGEST_KEY = "user_config_digest"
ALL_COUNTED_PROVENANCE_KEYS = (
    "account_digest",
    SUITE_DIGEST_KEY,
    "grader_digest",
    "runner_digest",
    CLI_VERSION_KEY,
    USER_CONFIG_DIGEST_KEY,
)
GPT_MODEL_FAMILY_PATTERN = re.compile(r"gpt-[0-9.]+-([a-z]+)(?:-|$)")
SUITE_FLAG = "--suite"
SUITE_FLAG_VALUE_SEPARATOR = "="
PYCACHE_DIRECTORY_NAME = "__pycache__"
ALL_USER_CONFIG_LAYOUT_BY_CLI = {
    CODEX_CLI: (ALL_CODEX_USER_CONFIG_FILES, ALL_CODEX_USER_CONFIG_TREES, ALL_CODEX_USER_SKILL_TREES),
    ANTIGRAVITY_CLI: (
        ALL_ANTIGRAVITY_USER_CONFIG_FILES,
        ALL_ANTIGRAVITY_USER_CONFIG_TREES,
        ALL_ANTIGRAVITY_USER_SKILL_TREES,
    ),
}
