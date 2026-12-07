"""Pre-registration and provenance keys of the suite runs, loaded only by suite code.

``run_trials.py`` reaches this module only through the lazily imported suite
command line, so a change here never moves the Claude Code ``runner_digest``.
"""

import re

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
