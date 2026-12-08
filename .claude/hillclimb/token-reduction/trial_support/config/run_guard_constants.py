"""Keys, paths and git arguments of the stale-record supersede, the checkout guard and the pre-registration.

The grader's imports never load this module, so its values stay outside ``grader_digest``.
"""

import re

ACCOUNT_DIGEST_KEY = "account_digest"
ARM_DIGEST_KEY = "arm_digest"
GRADER_DIGEST_KEY = "grader_digest"
SOURCE_COMMIT_KEY = "source_commit"
RUNNER_DIGEST_KEY = "runner_digest"
ALL_SUPERSEDE_DIGEST_KEYS = (ACCOUNT_DIGEST_KEY, ARM_DIGEST_KEY, GRADER_DIGEST_KEY, RUNNER_DIGEST_KEY)
NO_PROVENANCE_LINE_REASON = "no provenance line"
ALL_KEYS_ABSENT_ON_OLDER_LINES = frozenset({RUNNER_DIGEST_KEY})
STALE_REASON_SEPARATOR = "; "
SUPERSEDE_LOG_KIND = "supersede"
FAILURE_LAUNCH_INPUTS_CHANGED = "launch-inputs-changed"

GIT_EXECUTABLE = "git"
GIT_DIRECTORY_FLAG = "-C"
ALL_HEAD_COMMIT_ARGUMENTS = ("rev-parse", "--verify", "--quiet", "HEAD^{commit}")
ALL_STATUS_ARGUMENTS = ("status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignored=matching", "--")
ALL_GUARDED_CHECKOUT_PATHS = (
    "arms.json",
    "comparison_support",
    "extract_usage.py",
    "fixture",
    "grade.py",
    "grade_support",
    "harness_extractors",
    "harness_launchers",
    "harness_suites",
    "ladder.json",
    "preregistration",
    "run_trials.py",
    "shipped_arms.json",
    "tasks.json",
    "token_table_support",
    "trial_support",
)
ALL_GUARDED_REPOSITORY_PATHS = (
    ":(top).claude/hillclimb/features-start-with-an-eval/session_eval_support",
    ":(top).claude/hillclimb/rules-index/rules_eval_support",
)
COMMIT_PATTERN = re.compile(r"[0-9a-f]{40}")
GIT_TIMEOUT_SECONDS = 120
GIT_OUTPUT_ENCODING = "utf-8"
GIT_DECODE_ERROR_HANDLER = "replace"
STATUS_ENTRY_SEPARATOR = "\0"
STATUS_CODE_LENGTH = 3
IGNORED_STATUS_PREFIX = "!!"
ALL_IGNORED_BUILD_PARTS = frozenset({"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"})
ALL_IGNORED_BUILD_SUFFIXES = (".pyc", ".pyo")
PATH_PART_SEPARATOR = "/"
ALL_TWO_PATH_STATUS_LETTERS = frozenset({"R", "C"})
DIRTY_PATHS_SHOWN = 10
DIRTY_PATH_SEPARATOR = ", "
DIFFERENCE_SEPARATOR = "; "

PREREGISTRATION_DIRECTORY_NAME = "preregistration"
PREREGISTRATION_SUFFIX = ".json"
COMPARISON_DIGEST_LENGTH = 8
PRIOR_TRIAL_COUNTS_KEY = "prior_trial_counts"
BASELINE_RUN_ARM_NAME = "baseline"
COMPARISON_STEP_PREFIX_TEMPLATE = "s{ladder_step}-"
COMPARISON_ARM_SEPARATOR = "\n"
COMPARISON_FILE_PATTERN = "*.json"
COMPARISON_DIGEST_PATTERN = re.compile(f"[0-9a-f]{{{COMPARISON_DIGEST_LENGTH}}}")
PREREGISTRATION_JSON_INDENT = 2
DECISION_RULE_ENTRY_PATH = "comparison_support/decision.py"
RUNNER_ENTRY_PATH = "run_trials.py"
SUITE_RUNNER_ENTRY_PATH = "trial_support/suite_cli.py"
SUITE_CLI_MODULE_NAME = "trial_support.suite_cli"
SESSION_ENTRY_PATH = "session_eval_support/session.py"
ALL_RULES_LAUNCH_MODULE_PATHS = ("rules_eval_support/launch.py", "rules_eval_support/config/constants.py")
RUNNER_DIGEST_LENGTH = 12
TOP_PATHSPEC_PREFIX = ":(top)"
RUN_ARMS_KEY = "run_arms"
WRITTEN_FROM_COMMIT_KEY = "written_from_commit"
CLAUDE_VERSION_KEY = "claude_version"
USER_CONFIG_DIGEST_KEY = "user_config_digest"
ALL_PROBED_PIN_KEYS = frozenset({CLAUDE_VERSION_KEY, USER_CONFIG_DIGEST_KEY})
DECISION_DIGEST_LENGTH = 12
DECISION_DIGEST_KEY = "decision_digest"
ARM_DIGESTS_KEY = "arm_digests"
TRIALS_PER_TASK_KEY = "trials_per_task"
ORDER_SEED_KEY = "order_seed"
HARNESS_KEY = "harness"
