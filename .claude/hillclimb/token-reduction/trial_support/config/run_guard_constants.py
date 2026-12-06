"""Keys, paths and git arguments of the stale-record supersede, the checkout guard and the pre-registration.

The grader's imports never load this module, so its values stay outside ``grader_digest``.
"""

import re

ACCOUNT_DIGEST_KEY = "account_digest"
ARM_DIGEST_KEY = "arm_digest"
GRADER_DIGEST_KEY = "grader_digest"
SOURCE_COMMIT_KEY = "source_commit"
LAUNCH_DIGEST_KEY = "launch_digest"
ALL_SUPERSEDE_DIGEST_KEYS = (ACCOUNT_DIGEST_KEY, ARM_DIGEST_KEY, GRADER_DIGEST_KEY, LAUNCH_DIGEST_KEY)
NO_PROVENANCE_LINE_REASON = "no provenance line"
STALE_REASON_SEPARATOR = "; "
SUPERSEDE_LOG_KIND = "supersede"

GIT_EXECUTABLE = "git"
GIT_DIRECTORY_FLAG = "-C"
ALL_HEAD_COMMIT_ARGUMENTS = ("rev-parse", "--verify", "--quiet", "HEAD^{commit}")
ALL_STATUS_ARGUMENTS = ("status", "--porcelain=v1", "-z", "--untracked-files=all", "--")
ALL_GUARDED_CHECKOUT_PATHS = (
    "arms.json",
    "comparison_support",
    "extract_usage.py",
    "fixture",
    "grade.py",
    "grade_support",
    "preregistration",
    "run_trials.py",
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
ALL_TWO_PATH_STATUS_LETTERS = frozenset({"R", "C"})
DIRTY_PATHS_SHOWN = 10
DIRTY_PATH_SEPARATOR = ", "
DIFFERENCE_SEPARATOR = "; "

PREREGISTRATION_DIRECTORY_NAME = "preregistration"
PREREGISTRATION_SUFFIX = ".json"
PREREGISTRATION_JSON_INDENT = 2
DECISION_RULE_ENTRY_PATH = "comparison_support/decision.py"
LAUNCH_ENTRY_PATH = "trial_support/launcher.py"
SESSION_ENTRY_PATH = "session_eval_support/session.py"
ALL_RULES_LAUNCH_ENTRY_PATHS = ("rules_eval_support/launch.py", "rules_eval_support/config/constants.py")
LAUNCH_DIGEST_LENGTH = 12
TOP_PATHSPEC_PREFIX = ":(top)"
RUN_ARMS_KEY = "run_arms"
WRITTEN_FROM_COMMIT_KEY = "written_from_commit"
CLAUDE_VERSION_KEY = "claude_version"
DECISION_DIGEST_LENGTH = 12
ARM_DIGESTS_KEY = "arm_digests"
TRIALS_PER_TASK_KEY = "trials_per_task"
ORDER_SEED_KEY = "order_seed"
HARNESS_KEY = "harness"
