"""Schema, grammar and rendering constants shared by the extractor and the table builder."""

import re

MANIFEST_FILE_NAME = "trials.jsonl"
MANIFEST_LINE_LABEL_SEPARATOR = "#"
RECORDS_DIGEST_LINE_TEMPLATE = "Records digest: `{records_digest}`"
RESULTS_FILE_NAME = "results.md"
RECORDS_DIRECTORY_NAME = "usage_records"
RECORDS_SUFFIX = ".jsonl"
PROVENANCE_DIRECTORY_NAME = "run_logs"
PROVENANCE_SUFFIX = ".jsonl"
UNRECORDED_ACCOUNT = "unrecorded"
DIRECT_ACCOUNT = "direct"
ALL_LEGACY_PROVENANCE_KEYS = frozenset(
    {
        "task_id",
        "trial_id",
        "started_utc",
        "wall_seconds",
        "terminal_subtype",
        "num_turns",
        "request_count",
        "first_request_context_length",
        "claude_version",
        "platform_system",
        "platform_release",
        "python_version",
        "order_seed",
        "account_digest",
    }
)
ACCOUNT_DIGEST_KEY = "account_digest"
ARM_DIGEST_KEY = "arm_digest"
GRADER_DIGEST_KEY = "grader_digest"
ALL_PROVENANCE_IDENTIFIER_KEYS = ("task_id", "trial_id", ACCOUNT_DIGEST_KEY)
ACCOUNT_COUNT_SEPARATOR = ", "
POSIX_SEPARATOR = "/"
TEXT_ENCODING = "utf-8"
LINE_TERMINATOR = "\n"
CARRIAGE_RETURN = "\r"
STDOUT_ENCODE_ERRORS = "backslashreplace"
NEW_FILE_MODE_BEFORE_UMASK = 0o666

ALL_MANIFEST_KEYS = frozenset(
    {
        "harness",
        "arm",
        "task_id",
        "trial_id",
        "model",
        "reasoning_effort",
        "outcome",
        "output_tokens_final",
        "usage_records",
    }
)
ALL_RECORD_KEYS = frozenset(
    {
        "message_id",
        "model",
        "input_tokens",
        "cache_creation_input_tokens",
        "cache_read_input_tokens",
        "output_tokens",
    }
)
PASS_OUTCOME = "pass"
ALL_GRADED_OUTCOMES = frozenset({PASS_OUTCOME, "fail"})

MAXIMUM_IDENTIFIER_LENGTH = 128
IDENTIFIER_BODY = f"[A-Za-z0-9._-]{{1,{MAXIMUM_IDENTIFIER_LENGTH}}}"
IDENTIFIER_PATTERN = re.compile(r"(?!\.+\Z)" + IDENTIFIER_BODY)
IDENTIFIER_RULE = f"{IDENTIFIER_BODY} and not only dots"
UNSET_EFFORT_CELL = "unset"
MODEL_USAGE_RECORD_PREFIX = "modelusage."
DIGIT_RUN_PATTERN = re.compile("([^0-9]*)([0-9]*)")
NO_DIGIT_RUN = -1
MAXIMUM_TOKEN_COUNT = 10**15

ALL_COLUMN_TITLES = (
    "harness",
    "arm",
    "model",
    "reasoning effort",
    "tasks",
    "trials",
    "requests per trial (mean)",
    "initial context length (mean)",
    "uncached input",
    "cache write",
    "cache read",
    "cumulative input",
    "cumulative input range",
    "output",
    "task success",
    "accounts",
    "graders",
)
TEXT_COLUMN_COUNT = 4
LEFT_ALIGNMENT = "---"
RIGHT_ALIGNMENT = "---:"
CELL_SEPARATOR = " | "
DECIMAL_PRECISION = 60
WHOLE_STEP = "1"
TENTH_STEP = "0.1"
PARTIAL_OUTPUT_SUFFIX = " (partial)"
UNGRADED_CELL = "ungraded"
MODEL_LIST_SEPARATOR = ", "
DIFF_FROM_LABEL = RESULTS_FILE_NAME
DIFF_TO_LABEL = "regenerated"
DRIFT_EXIT_CODE = 1
INVALID_INPUT_EXIT_CODE = 2
