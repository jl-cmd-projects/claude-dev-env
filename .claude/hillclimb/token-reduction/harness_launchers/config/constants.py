"""Command words, file names, stream field names and exit labels for the Codex and Antigravity launchers."""

import re
from pathlib import Path

EVAL_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DIRECTORY = EVAL_ROOT / "fixture"
TASKS_PATH = EVAL_ROOT / "tasks.json"
REPOSITORY_ROOT = EVAL_ROOT.parents[2]
REPOSITORY_BROKER_SCRIPT = (
    REPOSITORY_ROOT / "packages" / "claude-dev-env" / "scripts" / "account_broker.py"
)
PROCESS_TREE_SUPPORT_ROOT = (
    REPOSITORY_ROOT
    / "packages"
    / "claude-dev-env"
    / "_shared"
    / "process-tree"
    / "scripts"
)
PROCESS_TREE_MODULE_NAME = "process_tree_kill"

CODEX_EXECUTABLE_NAME = "codex"
ANTIGRAVITY_EXECUTABLE_NAME = "agy"

ALL_CODEX_EXEC_WORDS = ("exec", "--json", "--skip-git-repo-check")
CODEX_WORKSPACE_FLAG = "--cd"
CODEX_MODEL_FLAG = "--model"
CODEX_CONFIG_FLAG = "--config"
CODEX_EFFORT_OVERRIDE_TEMPLATE = "model_reasoning_effort={effort}"
CODEX_APPROVAL_OVERRIDE = "approval_policy=never"
ALL_CODEX_SANDBOX_WORDS = ("--sandbox", "danger-full-access")
CODEX_LAST_MESSAGE_FLAG = "--output-last-message"
CODEX_STDIN_PROMPT_WORD = "-"
CODEX_IGNORE_USER_CONFIG_FLAG = "--ignore-user-config"
CODEX_CONFIG_FILE_NAME = "config.toml"
CODEX_MARKETPLACES_TABLE_KEY = "marketplaces"
CODEX_MARKETPLACE_SOURCE_TYPE_KEY = "source_type"
CODEX_GIT_MARKETPLACE_SOURCE_TYPE = "git"
CODEX_INSTALLED_MARKETPLACES_PATH = ".tmp/marketplaces"
CODEX_MARKETPLACE_LOCAL_OVERRIDE_TEMPLATE = "marketplaces.{name}.source_type=local"
CODEX_MARKETPLACE_ROOT_OVERRIDE_TEMPLATE = "marketplaces.{name}.source={root}"
CODEX_BARE_TOML_KEY_PATTERN = r"[A-Za-z0-9_-]+"
CODEX_CONFIG_ENCODING = "utf-8-sig"

ANTIGRAVITY_MODEL_FLAG = "--model"
ANTIGRAVITY_EFFORT_FLAG = "--effort"
ALL_ANTIGRAVITY_OUTPUT_WORDS = ("--output-format", "stream-json")
ANTIGRAVITY_PERMISSION_FLAG = "--dangerously-skip-permissions"
ANTIGRAVITY_PROMPT_FLAG = "--print"
ANTIGRAVITY_LOG_FILE_FLAG = "--log-file"
ANTIGRAVITY_SIGNED_IN_ACCOUNT_PATTERN = re.compile(r"applyAuthResult: email=([^,\s]+),")
ACCOUNT_DIGEST_HEX_LENGTH = 12

ALL_CODEX_BROKER_RUN_WORDS = ("run", "--product", "codex", "--report")
BROKER_ACCOUNT_DIGEST_FLAG = "--account-digest"
BROKER_COMMAND_SEPARATOR = "--"

STREAM_FILE_TEMPLATE = "{arm}+{task_id}+{trial_id}.stream.jsonl"
STDERR_FILE_TEMPLATE = "{arm}+{task_id}+{trial_id}.stderr.txt"
LAST_MESSAGE_FILE_TEMPLATE = "{arm}+{task_id}+{trial_id}.last-message.txt"
BROKER_REPORT_FILE_TEMPLATE = "{arm}+{task_id}+{trial_id}.broker-report.json"
LIVE_STREAM_FILE_TEMPLATE = "{arm}+{task_id}+{trial_id}.live.jsonl"
HARNESS_LOG_FILE_TEMPLATE = "{arm}+{task_id}+{trial_id}.harness.log"
RELAY_SCRIPT = EVAL_ROOT / "harness_launchers" / "relay.py"
RELAY_HOME_SUFFIX = ".home"
RELAY_PID_SUFFIX = ".pid"
ALL_BATCH_FILE_SUFFIXES = (".cmd", ".bat")
CMD_METACHARACTERS = '&|<>^%!"\r\n'
RELAY_START_FAILED_EXIT_CODE = 127
RELAY_USAGE_EXIT_CODE = 2
RELAY_MINIMUM_WORD_COUNT = 3
RELAY_FREEZE_MARKETPLACES_FLAG = "--freeze-codex-marketplaces"

CODEX_HOME_VARIABLE = "CODEX_HOME"
DEFAULT_CODEX_HOME_NAME = ".codex"
CODEX_SESSIONS_DIRECTORY_NAME = "sessions"
CODEX_ROLLOUT_GLOB_TEMPLATE = "rollout-*-{thread_id}.jsonl"
CODEX_THREAD_STARTED_TYPE = "thread.started"
CODEX_ITEM_STARTED_TYPE = "item.started"
CODEX_ITEM_COMPLETED_TYPE = "item.completed"
ALL_CODEX_ITEM_EVENT_TYPES = frozenset(
    {CODEX_ITEM_STARTED_TYPE, CODEX_ITEM_COMPLETED_TYPE}
)
ALL_CODEX_NON_TURN_ITEM_TYPES = frozenset(
    {"agent_message", "reasoning", "todo_list", "error"}
)
BROKER_FINAL_DECISION_KEY = "final_decision"
BROKER_HOME_KEY = "home"

ANTIGRAVITY_EVENT_KEY = "event"
ANTIGRAVITY_STEP_EVENT = "step_update"
ANTIGRAVITY_RESULT_EVENT = "result"
ANTIGRAVITY_STEP_INDEX_KEY = "step_index"
ANTIGRAVITY_USAGE_KEY = "usage"
ANTIGRAVITY_RESPONSE_KEY = "response"
ANTIGRAVITY_STATUS_KEY = "status"
ANTIGRAVITY_SUCCESS_STATUS = "SUCCESS"

DIRECT_ACCOUNT_DIGEST = "direct"
TEXT_ENCODING = "utf-8"
DECODE_ERROR_HANDLER = "replace"
EXIT_POLL_SECONDS = 0.5
READER_GRACE_SECONDS = 10.0

LABEL_OK = "ok"
LABEL_TIMEOUT = "timeout"
LABEL_TURN_CAP = "turn-cap"
LABEL_LAUNCH_ERROR = "launch-error"
LABEL_NONZERO_EXIT = "nonzero-exit"
LABEL_NO_TELEMETRY = "no-telemetry"
LABEL_SESSION_ERROR = "session-error"
LABEL_BROKER_RETRIED = "broker-retried"
LABEL_ACCOUNT_MISMATCH = "account-mismatch"
CODEX_MEMORY_OVERRIDE = "features.memories=false"
ALL_GRADABLE_LABELS = frozenset({LABEL_OK, LABEL_TURN_CAP})

GRADER_MODULE_NAME = "grade"
RECORDS_FILE_NAME = "records.jsonl"
SUMMARY_FILE_NAME = "summary.json"
ALL_RECORD_TOTAL_FIELDS = ("uncached_input_tokens", "cache_write_tokens", "cache_read_tokens", "generated_tokens")
ALL_CUMULATIVE_INPUT_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
