"""Paths, session settings, schema keys, platform values and failure labels for the trial runner."""

import errno
import re
import subprocess
from pathlib import Path

EVAL_ROOT = Path(__file__).resolve().parents[2]
HILLCLIMB_ROOT = EVAL_ROOT.parent
SESSION_SUPPORT_ROOT = HILLCLIMB_ROOT / "features-start-with-an-eval"
LAUNCH_SUPPORT_ROOT = HILLCLIMB_ROOT / "rules-index"
SESSION_MODULE_NAME = "session_eval_support.session"
LAUNCH_MODULE_NAME = "rules_eval_support.launch"
LAUNCH_CONSTANTS_MODULE_NAME = "rules_eval_support.config.constants"
ARMS_FILE_NAME = "arms.json"
TASKS_FILE_NAME = "tasks.json"
FIXTURE_DIRECTORY_NAME = "fixture"
GRADER_MODULE_NAME = "grade"
FIXTURE_HASH_DIRECTORY_NAME = "fixture_hashes"
FIXTURE_HASH_SUFFIX = ".sha256"
ALL_FIXTURE_IGNORED_NAMES = ("__pycache__", "*.pyc", ".pytest_cache")
LENGTH_PREFIX_SIZE = 8

ALL_ARM_KEYS = frozenset(
    {
        "harness",
        "arm",
        "model",
        "reasoning_effort",
        "extra_cli_arguments",
        "prompt_prefix",
        "setting_sources",
        "max_turns",
    }
)
BUILT_IN_TOOLS_KEY = "built_in_tools"
MCP_SERVERS_KEY = "mcp_servers"
ALL_OPTIONAL_ARM_KEYS = frozenset({BUILT_IN_TOOLS_KEY, MCP_SERVERS_KEY})
ALL_KNOWN_BUILT_IN_TOOLS = frozenset(
    {
        "Artifact",
        "Bash",
        "CronCreate",
        "CronDelete",
        "CronList",
        "DesignSync",
        "Edit",
        "EnterWorktree",
        "ExitWorktree",
        "Glob",
        "Grep",
        "ListAgents",
        "ListConnectors",
        "ListPlugins",
        "ListSkills",
        "Monitor",
        "NotebookEdit",
        "PowerShell",
        "Read",
        "ReadNotifications",
        "ReportFindings",
        "ScheduleWakeup",
        "SearchMcpRegistry",
        "SearchPlugins",
        "SearchSkills",
        "SendMessage",
        "SendUserFile",
        "ShowOnboardingRolePicker",
        "Skill",
        "SuggestConnectors",
        "SuggestPluginInstall",
        "SuggestSkills",
        "Task",
        "TaskStop",
        "ToolSearch",
        "WebFetch",
        "WebSearch",
        "Workflow",
        "Write",
    }
)
DEFAULT_MCP_SERVERS = "default"
NO_MCP_SERVERS = "none"
ALL_MCP_SERVER_CHOICES = frozenset({DEFAULT_MCP_SERVERS, NO_MCP_SERVERS})
TOOLS_FLAG = "--tools"
TOOL_LIST_SEPARATOR = ","
MCP_CONFIG_FLAG = "--mcp-config"
STRICT_MCP_CONFIG_FLAG = "--strict-mcp-config"
EMPTY_MCP_CONFIG_BYTES = b'{"mcpServers": {}}\n'
RUN_FILE_SEPARATOR = "+"
MCP_CONFIG_TEMPLATE = "{arm}+{task_id}+{trial_id}.mcp-config.json"
ARM_DIGEST_LENGTH = 12
ALL_CANONICAL_JSON_SEPARATORS = (",", ":")
ALL_TASK_KINDS = frozenset({"answer", "edit"})
TASKS_LIST_KEY = "tasks"
PRODUCTION_PATHS_KEY = "production_paths"
ALL_TASKS_FILE_KEYS = frozenset({TASKS_LIST_KEY, PRODUCTION_PATHS_KEY})
TRIAL_ID_PREFIX = "t"
ALL_RESERVED_ARM_FLAGS = (
    "--allowedTools",
    "--permission-mode",
    "--tools",
    "--model",
    "--effort",
    "--max-turns",
    "--setting-sources",
    "--output-format",
    "--allowed-tools",
    "--disallowed-tools",
    "--disallowedTools",
    "--dangerously-skip-permissions",
    "--fallback-model",
    "--settings",
    "--system-prompt",
    "--append-system-prompt",
    "--resume",
    "--continue",
    MCP_CONFIG_FLAG,
    STRICT_MCP_CONFIG_FLAG,
    "--bare",
    "--restricted",
    "--safe-mode",
)
FLAG_VALUE_SEPARATOR = "="
DEFAULT_ORDER_SEED = 20261205
MINIMUM_INTERLEAVED_ARMS = 2
RECOLLECT_SEPARATOR = ":"

SESSION_TIMEOUT_SECONDS = 1800
VERSION_PROBE_TIMEOUT_SECONDS = 60
ALL_PERMISSION_WORDS = ("--allowedTools", "Bash", "--permission-mode", "acceptEdits")
CLAUDE_EXECUTABLE = "claude"
ALL_WINDOWS_CLAUDE_NAMES = ("claude.cmd", "claude.exe")
SETTING_SOURCES_FLAG = "--setting-sources"
FLAG_WITH_VALUE_LENGTH = 2
PROMPT_ENCODING = "utf-8"
DECODE_ERROR_HANDLER = "replace"
VERSION_FLAG = "--version"
BROKER_WAIT_EXIT_CODE = 3
BROKER_NO_USABLE_ACCOUNT_EXIT_CODE = 4
BROKER_ADVISOR_BLOCKED_EXIT_CODE = 5
BROKER_UNKNOWN_ACCOUNT_DIGEST_EXIT_CODE = 6
ADVISOR_BLOCKED_STATUS = "advisor_blocked"
FINAL_DECISION_KEY = "final_decision"
WAIT_CAUSE_KEY = "wait_cause"
ATTEMPT_STATUS_KEY = "status"
ATTEMPT_EXIT_CODE_KEY = "exit_code"
ALL_BROKER_WAIT_CAUSES = frozenset({"meter_unread", "no_room", "outside_roster_spent"})
WAIT_CAUSE_WORD_SEPARATOR = "_"
LABEL_WORD_SEPARATOR = "-"
EVENTS_KEY = "events"
EVENT_TYPE_KEY = "type"
UNKNOWN_ACCOUNT_DIGEST_EVENT = "unknown_account_digest"
AMBIGUOUS_ACCOUNT_DIGEST_EVENT = "ambiguous_account_digest"
DECISION_RESETS_AT_KEY = "resets_at"
DECISION_REASON_KEY = "reason"
METER_UNREAD_WAIT_CAUSE = "meter_unread"
OUTSIDE_ROSTER_SPENT_WAIT_CAUSE = "outside_roster_spent"
ALL_QUOTA_WAIT_CAUSES = frozenset({"no_room", OUTSIDE_ROSTER_SPENT_WAIT_CAUSE})
METER_RATE_LIMIT_MARKER = "HTTP Error 429"
KNOWN_RESET_MARKER = "next reset at"
ACCOUNT_DIGEST_FLAG = "--account-digest"
ACCOUNT_DIGEST_PATTERN = re.compile(r"[0-9a-f]{12}")
BROKER_COMMAND_SEPARATOR = "--"

WINDOWS_PLATFORM = "win32"
WINDOWS_LOCK_OFFSET = 0x7FFFFFF0
WINDOWS_LOCK_BYTE_COUNT = 1
LOCK_RETRY_SECONDS = 0.05
ALL_LOCK_BUSY_ERRNOS = frozenset({errno.EACCES, errno.EDEADLK})
TEXT_NEWLINE = "\n"
WINDOWS_LOCK_MODE_NAME = "LK_NBLCK"
WINDOWS_UNLOCK_MODE_NAME = "LK_UNLCK"
BINARY_OPEN_FLAG_NAME = "O_BINARY"
ONEXC_PARAMETER_NAME = "onexc"

DRY_RUN_RUN_DIRECTORY = "<run-directory>"
DRY_RUN_WORKSPACE = "<workspace>"
PLANNED_RUN = "run"
PLANNED_SKIP = "skip"
PLANNED_BLOCKED = "blocked"
MODEL_FAMILY_PATTERN = re.compile(r"claude-([a-z]+)(?:-|$)")
UNKNOWN_MODEL_FAMILY = "unknown"
PROMPT_DIGEST_LENGTH = 12

SUMMARY_LOGGER_NAME = "run_trials.summary"
RUN_DIRECTORY_PREFIX = "token-reduction-run-"
RUN_LOCK_TEMPLATE = "token-reduction-{harness}-{arm}.lock"
MANIFEST_LOCK_TEMPLATE = "token-reduction-manifest-{root_digest}.lock"
MANIFEST_LOCK_ROOT_DIGEST_LENGTH = 16
DIRECT_ACCOUNT_KEY = "direct"
ACCOUNT_KEY_LENGTH = 12
GRADER_DIGEST_LENGTH = 12
GRADER_ENTRY_FILE_NAME = "grade.py"
GRADER_SUPPORT_DIRECTORY_NAME = "grade_support"
GRADER_SOURCE_PATTERN = "*.py"
PYTHON_SOURCE_SUFFIX = ".py"
PACKAGE_INIT_FILE_NAME = "__init__.py"
MODULE_NAME_SEPARATOR = "."
ALL_GRADER_EXCLUDED_PARTS = frozenset({"tests", "__pycache__"})
GRADER_DIGEST_FIELD_SEPARATOR = bytes(1)
GRADER_DIGEST_LENGTH_BYTES = 8
GRADER_DIGEST_BYTE_ORDER = "big"
ATTEMPT_EVENT_TYPE = "attempt"
UTC_SECONDS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
WALL_SECONDS_DIGITS = 3
WORKSPACE_PREFIX = "token-reduction-trial-"
RUN_LOG_FILE_NAME = "run-log.jsonl"
STREAM_FILE_TEMPLATE = "{arm}+{task_id}+{trial_id}.stream.jsonl"
BROKER_REPORT_TEMPLATE = "{arm}+{task_id}+{trial_id}.broker-report.json"
METER_PREFLIGHT_REPORT_TEMPLATE = "meter-preflight+read{read_number}.broker-report.json"
ALL_NO_OP_CHILD_ARGUMENTS = ("-c", "")
METER_PREFLIGHT_READ_ATTEMPTS = 4
METER_PREFLIGHT_FIRST_DELAY_SECONDS = 60.0
METER_PREFLIGHT_DELAY_FACTOR = 2.0
METER_PREFLIGHT_MAX_DELAY_SECONDS = 1230.0
METER_PREFLIGHT_NEXT_CHECK_MARGIN_SECONDS = 5.0
METER_PREFLIGHT_TIMEOUT_SECONDS = 600
METER_PREFLIGHT_LOG_KIND = "meter_preflight"

TERMINAL_EVENT_TYPE = "result"
ASSISTANT_EVENT_TYPE = "assistant"
PLACEHOLDER_MODEL = "<synthetic>"
SUCCESS_SUBTYPE = "success"
MAX_TURNS_SUBTYPE = "error_max_turns"
PARENT_TOOL_USE_KEY = "parent_tool_use_id"
NUM_TURNS_KEY = "num_turns"
FAIL_OUTCOME = "fail"
ALL_INPUT_FIELD_PAIRS = (
    ("input_tokens", "inputTokens"),
    ("cache_creation_input_tokens", "cacheCreationInputTokens"),
    ("cache_read_input_tokens", "cacheReadInputTokens"),
)
ALL_GENERATED_FIELD_NAMES = ("output_tokens", "outputTokens")

FAILURE_LAUNCH = "launch-error"
FAILURE_BROKER_WAIT = "broker-wait"
FAILURE_BROKER_NO_USABLE_ACCOUNT = "broker-no-usable-account"
FAILURE_ADVISOR_BLOCKED = "advisor-blocked"
FAILURE_BROKER_UNKNOWN_ACCOUNT_DIGEST = "broker-unknown-account-digest"
FAILURE_BROKER_AMBIGUOUS_ACCOUNT_DIGEST = "broker-ambiguous-account-digest"
FAILURE_BROKER_ACCOUNT_DIGEST_REFUSED = "broker-account-digest-refused"
FAILURE_PREFLIGHT_CHILD = "preflight-child-failed"
FAILURE_BROKER_ACCOUNT = "broker-account-missing"
FAILURE_BUILDER_REFUSAL = "table-builder-refused"
FAILURE_TIMEOUT = "timeout"
FAILURE_EXIT_CODE = "nonzero-exit"
FAILURE_NO_TERMINAL_EVENT = "no-result-event"
FAILURE_TERMINAL_SUBTYPE = "unscorable-terminal-subtype"
FAILURE_FIXTURE_DRIFT = "fixture-drift"
FAILURE_RUN_LOCK = "run-lock-held"
FAILURE_API_ERROR = "api-error"
FAILURE_NO_REQUESTS = "no-usable-requests"
FAILURE_UNUSABLE_STREAM = "unusable-stream"
FAILURE_MODEL_MISMATCH = "served-model-mismatch"
FAILURE_INPUT_MISMATCH = "input-mismatch"
FAILURE_GRADER = "grader-error"
FAILURE_ORPHAN_ROW = "manifest-row-without-records"
FAILURE_COMMIT = "commit-error"
FAILURE_ACCOUNT_MISMATCH = "account-mismatch"

SUCCESS_EXIT_CODE = 0
MISSING_TRIALS_EXIT_CODE = 1
INVALID_INPUT_EXIT_CODE = 2
FILESYSTEM_FATAL_EXIT_CODE = 3
ACCOUNT_MISMATCH_EXIT_CODE = 4
METER_PREFLIGHT_FAILED_EXIT_CODE = 5
QUOTA_SPENT_EXIT_CODE = 6
REBUILD_REMINDER = (
    "Records changed: run `python build_table.py --write`, then `python build_table.py --check`."
)
ALL_GRADER_ERRORS = (
    OSError,
    ValueError,
    TypeError,
    LookupError,
    AttributeError,
    RuntimeError,
    ArithmeticError,
    subprocess.SubprocessError,
)
ALL_LAUNCH_ERRORS = (OSError, ValueError, subprocess.SubprocessError)
WRITTEN_STATUS = "written"
SKIPPED_STATUS = "skipped"
FAILED_STATUS = "failed"
