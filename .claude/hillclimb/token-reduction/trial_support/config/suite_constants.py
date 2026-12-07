"""Broker products, labels, pre-registration keys and the suite flag of the suite runs.

The grader's imports never load this module, so its values stay outside ``grader_digest``. It
imports no harness package, so the Claude Code ``runner_digest`` that reaches it through
``trial_support.broker_refusal`` holds no suite code.
"""

import re

CLAUDE_BROKER_PRODUCT = "claude"
CODEX_BROKER_PRODUCT = "codex"
BROKER_CHILD_EXIT_CODE_KEY = "child_exit_code"
CHILD_NOT_STARTED_EXIT_CODE = 127
FAILURE_CODEX_COMMAND_FAILED = "codex-command-failed"
FAILURE_CODEX_NOT_STARTED = "codex-not-started"

CLI_VERSION_KEY = "cli_version"
SUITE_DIGEST_KEY = "suite_digest"
SUITE_DIGEST_LENGTH = 12
SUITE_HARNESS_KEY = "suite_harness"
SUITE_PATH_KEY = "suite_path"
LADDER_STEP_KEY = "ladder_step"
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
