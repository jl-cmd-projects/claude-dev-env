"""Flags, per-trial file names and stream field names for the ``claude-daytoday`` launcher."""

from pathlib import Path

BROKER_SCRIPT_RELATIVE_PATH = (
    Path("packages") / "claude-dev-env" / "scripts" / "account_broker.py"
)
CLAUDE_BROKER_PRODUCT = "claude"

AGENT_FLAG = "--agent"
SETTINGS_FLAG = "--settings"
AGENTS_FLAG = "--agents"
APPEND_SUBAGENT_PROMPT_FILE_FLAG = "--append-subagent-system-prompt-file"

SETTINGS_FILE_NAME = "settings.json"
AGENTS_FILE_NAME = "agents.json"
SUBAGENT_PROMPT_FILE_NAME = "append-subagent-system-prompt.txt"
UNATTENDED_OPT_IN_FILE_NAME = "unattended-adapter-off.json"
UNATTENDED_OPT_IN_OFF_TEXT = '{"enabled": false}\n'
STREAM_FILE_NAME = "stream.jsonl"
STDERR_FILE_NAME = "stderr.txt"
BROKER_REPORT_FILE_NAME = "broker-report.json"
WORKSPACE_CLAUDE_DIRECTORY = Path(".claude")
WORKSPACE_AGENTS_DIRECTORY = WORKSPACE_CLAUDE_DIRECTORY / "agents"
USER_SETTINGS_FILE_NAME = "settings.json"
USER_SETTINGS_INDENT = 2
BROKER_WORD_COUNT = 2
HOOK_GROUP_HANDLERS_KEY = "hooks"
HOOK_COMMAND_KEY = "command"
WINDOWS_PATH_SEPARATOR = "\\"
COMMAND_PATH_SEPARATOR = "/"

PROJECT_DIR_NAME_TEMPLATE = "daytoday-{arm}-{nonce}"
PROJECT_DIR_NAME_SAFE_CHARACTERS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-"
)
PROJECT_DIR_NAME_REPLACEMENT = "-"

STREAM_TYPE_KEY = "type"
STREAM_SUBTYPE_KEY = "subtype"
STREAM_SESSION_ID_KEY = "session_id"
STREAM_RESULT_KEY = "result"
SYSTEM_EVENT_TYPE = "system"
INIT_EVENT_SUBTYPE = "init"
RESULT_EVENT_TYPE = "result"
BROKER_FINAL_DECISION_KEY = "final_decision"
BROKER_HOME_KEY = "home"

LABEL_TIMEOUT = "timeout"
DRY_RUN_LINE_SEPARATOR = "\n"
DRY_RUN_ENVIRONMENT_SEPARATOR = ", "
DRY_RUN_LIST_SEPARATOR = ", "
CLAUDE_MD_EXCLUDES_KEY = "claudeMdExcludes"
HOME_PATTERN_PREFIX = "~/"
HOME_GLOB_LEAD = "**/"
GLOB_PATH_SEPARATOR = "/"
