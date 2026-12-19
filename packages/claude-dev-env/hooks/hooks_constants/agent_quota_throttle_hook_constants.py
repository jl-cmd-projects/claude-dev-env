"""Constants for the agent quota throttle PreToolUse hook.

Groups: the cap table and its pace and weekly rules, the fail-open bound, the
transcript markers that show a background agent start and end, the reading
cache, and the deny wording.
"""

from __future__ import annotations

import re

AGENT_TOOL_NAME = "Agent"
SEND_MESSAGE_TOOL_NAME = "SendMessage"
PRE_TOOL_USE_EVENT_NAME = "PreToolUse"
PERMISSION_DENY = "deny"
PERMISSION_DECISION_REASON_KEY = "permissionDecisionReason"
TOOL_NAME_KEY = "tool_name"
TRANSCRIPT_PATH_KEY = "transcript_path"

FIVE_HOUR_WINDOW_NAME = "five_hour"
SEVEN_DAY_WINDOW_NAME = "seven_day"
WINDOWS_KEY = "windows"
WINDOW_NAME_KEY = "window"
USED_PERCENT_KEY = "used_percent"
ELAPSED_PERCENT_KEY = "elapsed_percent"
RESETS_AT_KEY = "resets_at"
OVER_PACE_KEY = "over_pace"
PERCENT_SCALE = 100.0

ALL_CAP_TIERS_BY_MINIMUM_REMAINING_PERCENT = (
    (70.0, 4),
    (50.0, 3),
    (30.0, 2),
    (15.0, 1),
    (0.0, 0),
)
OVER_PACE_CAP_DIVISOR = 2
OVER_PACE_CAP_FLOOR = 1
OVER_PACE_FLOOR_MINIMUM_REMAINING_PERCENT = 15.0
EARLY_OVER_PACE_MINIMUM_USED_PERCENT = 10.0
EARLY_OVER_PACE_ELAPSED_MULTIPLE = 2.0
WEEKLY_NEAR_CAP_USED_PERCENT = 90.0
UNREADABLE_USAGE_AGENT_CAP = 2
CLOUD_SESSION_UNREADABLE_USAGE_AGENT_CAP = 4
CLOUD_SESSION_ENV_VAR = "CLAUDE_CODE_REMOTE"
CLOUD_SESSION_ACTIVE_VALUE = "true"
CLOUD_FALLBACK_ENABLED_ENV_VAR = "CLAUDE_AGENT_QUOTA_CLOUD_FALLBACK_ENABLED"
ALL_CLOUD_FALLBACK_ENABLED_VALUES = frozenset({"1", "true", "yes", "on"})

ASYNC_LAUNCH_STATUS = "async_launched"
TOOL_USE_RESULT_KEY = "toolUseResult"
AGENT_ID_KEY = "agentId"
STATUS_KEY = "status"
IS_SIDECHAIN_KEY = "isSidechain"
MESSAGE_KEY = "message"
CONTENT_KEY = "content"
RECORD_TYPE_KEY = "type"
USER_RECORD_TYPE = "user"
ASSISTANT_RECORD_TYPE = "assistant"
ATTACHMENT_RECORD_TYPE = "attachment"
ATTACHMENT_KEY = "attachment"
QUEUED_COMMAND_ATTACHMENT_TYPE = "queued_command"
PROMPT_KEY = "prompt"
TOOL_USE_BLOCK_TYPE = "tool_use"
BLOCK_TYPE_KEY = "type"
NAME_KEY = "name"
INPUT_KEY = "input"
SEND_MESSAGE_TARGET_KEY = "to"
ALL_TRANSCRIPT_LINE_PREFILTER_MARKERS = (
    b"async_launched",
    b"<task-notification>",
    b'"SendMessage"',
)
TASK_NOTIFICATION_BLOCK_PATTERN = re.compile(r"<task-notification>.*?</task-notification>", re.DOTALL)
TASK_ID_PATTERN = re.compile(r"<task-id>\s*([^<\s]+)\s*</task-id>")
TRANSCRIPT_ENCODING = "utf-8"
TRANSCRIPT_DECODE_ERRORS = "replace"

READING_CACHE_FILE_TEMPLATE = "claude_agent_quota_throttle_reading_{account_key}.json"
READING_CACHE_ACCOUNT_KEY_LENGTH = 12
CONFIG_DIR_ENV_VAR = "CLAUDE_CONFIG_DIR"
SESSION_ACCOUNT_UUID_ENV_VAR = "CLAUDE_CODE_ACCOUNT_UUID"
READING_CACHE_ACCOUNT_KEY_SEPARATOR = "\n"
ANTIGRAVITY_HOOK_BRIDGE_ENV_VAR = "ANTIGRAVITY_HOOK_BRIDGE"
ANTIGRAVITY_HOOK_BRIDGE_ACTIVE_VALUE = "1"
READING_CACHE_MAXIMUM_AGE_SECONDS = 60.0
CACHE_FETCHED_AT_KEY = "fetched_at"
CACHE_EXIT_CODE_KEY = "exit_code"
CACHE_STDOUT_KEY = "stdout"
CACHE_ENCODING = "utf-8"

DENY_REASON_TEMPLATE = (
    "Agent spawn refused: {live_count} live background agents meet the cap of {cap} "
    "at {used_percent:g}% of the 5-hour window used{pace_note}; the window resets "
    "{resets_at}. Wait for a running agent to finish, or start the chat with --ignore-usage."
)
DENY_REASON_UNREADABLE_TEMPLATE = (
    "Agent spawn refused: the usage reading failed, so the cap is {cap}, and "
    "{live_count} live background agents already meet it. Wait for a running agent "
    "to finish, or start the chat with --ignore-usage."
)
DENY_REASON_CLOUD_UNREADABLE_TEMPLATE = (
    "Agent spawn refused: usage cannot be read in this cloud session, so the cap is "
    "{cap}, and {live_count} live background agents already meet it. Wait for a "
    "running agent to finish, or start the chat with --ignore-usage."
)
WEEKLY_DENY_REASON_TEMPLATE = (
    "Agent spawn refused: the weekly usage window is at {used_percent:g}% used, so no "
    "new agents start ({live_count} live); it resets {resets_at}. Start the chat "
    "with --ignore-usage to override."
)
OVER_PACE_NOTE = ", over pace, cap halved"
NO_RESET_TIME_TEXT = "at an unknown time"
