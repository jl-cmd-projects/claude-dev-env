"""Constants for the agent status refresh Stop gate."""

from __future__ import annotations

import re

__all__ = [
    "STOP_EVENT_NAME",
    "ALLOW_EXIT_CODE",
    "HOOK_EVENT_NAME_KEY",
    "STOP_HOOK_ACTIVE_KEY",
    "TRANSCRIPT_PATH_KEY",
    "ALL_SHELL_TOOL_NAMES",
    "COMMAND_INPUT_KEY",
    "STATUS_UPDATE_SCRIPT_NAME",
    "INIT_COMMAND_NAME",
    "ALL_SHELL_SEPARATOR_TOKENS",
    "PATH_SEPARATOR_BACKSLASH",
    "PATH_SEPARATOR_SLASH",
    "ARTIFACT_DATA_TOOL_NAME",
    "ALL_WRITE_ACTIONS",
    "BATCH_ACTION",
    "BATCH_WRITES_KEY",
    "BATCH_OPERATION_KEY",
    "ALL_STATE_OPTIONS",
    "ALL_ONE_SHOT_TOOL_NAMES",
    "SCHEDULED_TASK_TOOL_NAME",
    "CRON_EXPRESSION_KEY",
    "FIRE_AT_KEY",
    "ALL_NODE_PROGRAM_NAMES",
    "OPTION_PREFIX",
    "SHELL_OPTION_PREFIX",
    "CHANGE_DIRECTORY_COMMAND",
    "ALL_NETWORK_PATH_PREFIXES",
    "EXECUTABLE_SUFFIX",
    "RECURRING_INPUT_KEY",
    "WORKING_DIRECTORY_KEY",
    "EMBEDDED_STATUS_PATTERN",
    "ACTION_INPUT_KEY",
    "COLLECTION_INPUT_KEY",
    "DOCUMENT_ID_INPUT_KEY",
    "FILE_PATH_INPUT_KEY",
    "INLINE_STATUS_INPUT_KEY",
    "STATUS_COLLECTION",
    "STATUS_DOCUMENT_ID",
    "ALL_SCHEDULING_TOOL_NAMES",
    "TASKS_KEY",
    "TASK_STATE_KEY",
    "ALL_CLOSED_TASK_STATES",
    "HEARTBEAT_SECONDS_KEY",
    "SECONDS_PER_MINUTE",
    "HALF_DIVISOR",
    "MINIMUM_REFRESH_MINUTES",
    "STATUS_FILE_ENCODING",
    "REFRESH_INTERVAL_WITH_HEARTBEAT_TEMPLATE",
    "REFRESH_INTERVAL_WITHOUT_HEARTBEAT",
    "HOLD_REASON_TEMPLATE",
]

STOP_EVENT_NAME = "Stop"
ALLOW_EXIT_CODE = 0
HOOK_EVENT_NAME_KEY = "hook_event_name"
STOP_HOOK_ACTIVE_KEY = "stop_hook_active"
TRANSCRIPT_PATH_KEY = "transcript_path"

ALL_SHELL_TOOL_NAMES = frozenset({"Bash", "PowerShell"})
COMMAND_INPUT_KEY = "command"
STATUS_UPDATE_SCRIPT_NAME = "status_update.mjs"
INIT_COMMAND_NAME = "init"
ALL_SHELL_SEPARATOR_TOKENS = frozenset({"&&", "||", ";", "|", "&", "(", ")"})
PATH_SEPARATOR_BACKSLASH = "\\"
PATH_SEPARATOR_SLASH = "/"

ARTIFACT_DATA_TOOL_NAME = "ArtifactData"
ALL_WRITE_ACTIONS = frozenset({"set", "update"})
BATCH_ACTION = "batch"
BATCH_WRITES_KEY = "writes"
BATCH_OPERATION_KEY = "op"
ALL_STATE_OPTIONS = frozenset({"--state", "--html"})
ACTION_INPUT_KEY = "action"
COLLECTION_INPUT_KEY = "collection"
DOCUMENT_ID_INPUT_KEY = "doc_id"
FILE_PATH_INPUT_KEY = "file_path"
INLINE_STATUS_INPUT_KEY = "data"
STATUS_COLLECTION = "status"
STATUS_DOCUMENT_ID = "current"

ALL_SCHEDULING_TOOL_NAMES = frozenset(
    {"CronCreate", "ScheduleWakeup", "mcp__scheduled-tasks__create_scheduled_task"}
)

ALL_ONE_SHOT_TOOL_NAMES = frozenset({"ScheduleWakeup"})
SCHEDULED_TASK_TOOL_NAME = "mcp__scheduled-tasks__create_scheduled_task"
CRON_EXPRESSION_KEY = "cronExpression"
FIRE_AT_KEY = "fireAt"
ALL_NODE_PROGRAM_NAMES = frozenset({"node", "nodejs"})
OPTION_PREFIX = "--"
SHELL_OPTION_PREFIX = "-"
CHANGE_DIRECTORY_COMMAND = "cd"
ALL_NETWORK_PATH_PREFIXES = ("//", "\\\\")
EXECUTABLE_SUFFIX = ".exe"
RECURRING_INPUT_KEY = "recurring"
WORKING_DIRECTORY_KEY = "cwd"
EMBEDDED_STATUS_PATTERN = re.compile(
    r'<script type="application/json" id="agent-status-state">(.*?)</script>', re.DOTALL
)

TASKS_KEY = "tasks"
TASK_STATE_KEY = "state"
ALL_CLOSED_TASK_STATES = frozenset({"done", "skipped"})
HEARTBEAT_SECONDS_KEY = "heartbeat_seconds"
SECONDS_PER_MINUTE = 60
HALF_DIVISOR = 2
MINIMUM_REFRESH_MINUTES = 1
STATUS_FILE_ENCODING = "utf-8-sig"

REFRESH_INTERVAL_WITH_HEARTBEAT_TEMPLATE = (
    "every {minutes} minutes, which is half of heartbeat_seconds ({heartbeat_seconds})"
)
REFRESH_INTERVAL_WITHOUT_HEARTBEAT = "at an interval no longer than half of heartbeat_seconds"
HOLD_REASON_TEMPLATE = (
    "This session started an agent-status page and has no timed refresh for it. "
    "The page shows \"No update for ...\" once heartbeat_seconds pass with no write, "
    "and a status written only when another session reports goes stale. "
    "Schedule a timed refresh {interval}, with CronCreate, ScheduleWakeup or a scheduled task. "
    "Each run writes the whole status object to status/current. "
    "Or finish the run: mark every task done or skipped and write that final status."
)
