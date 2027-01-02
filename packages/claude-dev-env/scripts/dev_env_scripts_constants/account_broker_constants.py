"""Account floors and command status values for the shared account broker."""

from __future__ import annotations

import hashlib
import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone, tzinfo
from enum import Enum
from pathlib import Path, PureWindowsPath
from typing import Callable, Mapping, Sequence
from zoneinfo import ZoneInfo

from dev_env_scripts_constants.claude_account_constants import (
    CLAUDE_LAUNCHER_PROGRAM,
    FULL_PERCENT,
    MAIN_SESSION_USED_CEILING_PERCENT,
    MAIN_WEEKLY_USED_CEILING_PERCENT,
    PROFILES_ROOT_ENVIRONMENT_VARIABLE,
    SECOND_SESSION_USED_CEILING_PERCENT,
    SECOND_WEEKLY_USED_CEILING_PERCENT,
)
from dev_env_scripts_constants.claude_chain_constants import (
    ALL_LIMIT_NAMES_BY_KIND,
    CREDIT_LIMIT_KIND,
    LIMIT_MESSAGE_OPENING,
    OUT_OF_CREDITS_MESSAGE_OPENING,
    SESSION_LIMIT_KIND,
    WEEKLY_LIMIT_KIND,
)
from dev_env_scripts_constants.claude_chain_usage_constants import NO_ACCESS_TOKEN_ERROR_TEMPLATE
from dev_env_scripts_constants.codex_account_constants import (
    CODEX_ACCOUNT_PROFILES_ENVIRONMENT_VARIABLE,
    CODEX_HOME_ENVIRONMENT_VARIABLE,
    CODEX_PROFILES_ROOT_ENVIRONMENT_VARIABLE,
    CODEX_WEEKLY_FLOOR_DISABLED_ENVIRONMENT_VARIABLE,
    LUNA_TIER_SHORT_WINDOW_MINIMUM_PERCENT_LEFT,
    LUNA_TIER_STOP_PERCENT_LEFT,
    NORMAL_TIER_MINIMUM_PERCENT_LEFT,
    TIER_NORMAL,
)
from dev_env_scripts_constants.shared_tree_constants import CLAUDE_CONFIG_DIR_ENV_VAR
from codex_plan_rules import codex_blocking_flags, is_pro_plan, refusal_text

ALL_CHOOSE_AND_CHECK_ACTIONS = ("choose", "check")
CLAUDE_IDENTITY_ACTION = "identity"
CLAUDE_AUTH_STATUS_TIMEOUT_SECONDS = 5

ALL_CLAUDE_FLOORS = {
    "main_weekly_used_ceiling": MAIN_WEEKLY_USED_CEILING_PERCENT,
    "main_session_used_ceiling": MAIN_SESSION_USED_CEILING_PERCENT,
    "extra_weekly_used_ceiling": SECOND_WEEKLY_USED_CEILING_PERCENT,
    "extra_session_used_ceiling": SECOND_SESSION_USED_CEILING_PERCENT,
}

ALL_CODEX_FLOORS = {
    "normal_minimum_left": NORMAL_TIER_MINIMUM_PERCENT_LEFT,
    "luna_stop_left": LUNA_TIER_STOP_PERCENT_LEFT,
    "luna_short_minimum_left": LUNA_TIER_SHORT_WINDOW_MINIMUM_PERCENT_LEFT,
}

METER_READ_ATTEMPTS = 3
READ_THREAD_JOIN_SECONDS = 0.2
METER_READ_FIRST_DELAY_SECONDS = 1.0
METER_READ_DELAY_FACTOR = 2.0
METER_READ_MAX_DELAY_SECONDS = 8.0
METER_CACHE_SECONDS = 60.0
METER_RATE_LIMIT_COOLDOWN_SECONDS = 300.0
METER_RATE_LIMIT_MAX_COOLDOWN_SECONDS = 1200.0
RETRY_AFTER_HEADER_NAME = "Retry-After"
ALL_REJECTED_SIGN_IN_HTTP_STATUSES = frozenset({401, 403})
"""Usage endpoint replies that refuse the account's token, so a failed read with one keeps no reading."""
HTTP_ERROR_TEXT_TEMPLATE = "HTTP Error {status}"
HTTP_ERROR_STATUS_PATTERN = re.compile(r"HTTP Error (?P<status>\d{3})")
PUBLISHED_USAGE_DIRECTORY_ENV_VAR = "CLAUDE_USAGE_READINGS_DIR"
PUBLISHED_USAGE_FILE_PATTERN = "meters-*.json"
PUBLISHED_USAGE_MAX_AGE_SECONDS = 1800.0
PUBLISHED_USAGE_CLOCK_SKEW_SECONDS = 300.0
CONFIGURATION_ERROR_EXIT_CODE = 2
WAIT_EXIT_CODE = 3
NO_USABLE_ACCOUNT_EXIT_CODE = 4
COMMAND_FAILED_EXIT_CODE = 5
UNKNOWN_ACCOUNT_DIGEST_EXIT_CODE = 6
COMMAND_MISSING_EXIT_CODE = 127
TIMEOUT_EXIT_CODE = 124
ADVISOR_BLOCKED_STATUS = "advisor_blocked"
COMMAND_FAILED_STATUS = "command_failed"
SERVED_STATUS = "served"
ALL_CHILD_FAILURE_STATUSES = frozenset({ADVISOR_BLOCKED_STATUS, COMMAND_FAILED_STATUS})
"""Statuses of a job that ran and exited non-zero. ``run`` exits ``COMMAND_FAILED_EXIT_CODE`` for each, and the report keeps the job's own code as ``child_exit_code``."""
WAIT_CAUSE_METER_UNREAD = "meter_unread"
WAIT_CAUSE_NO_ROOM = "no_room"
WAIT_CAUSE_OUTSIDE_ROSTER_SPENT = "outside_roster_spent"
USAGE_LIMIT_REPORT_SEPARATOR = "\n"
ALL_CODEX_QUOTA_MESSAGE_OPENINGS: tuple[str, ...] = (
    "you've hit your usage limit",
    "you're out of credits",
    "your workspace is out of credits",
    "usage limit reached. you've reached your usage limit",
    "quota exceeded. check your plan and billing details",
    "you hit your spend cap",
    "your api key has reached its spend limit",
    "your api project has reached its spend limit",
    "your api organization has reached its spend limit",
)
"""Case-insensitive openings of the quota messages the Codex CLI 0.174.0 binary prints."""
CODEX_ERROR_LINE_PREFIX = "error:"
ALL_CODEX_FAILURE_EVENT_TYPES = frozenset({"error", "turn.failed"})
"""The ``codex exec --json`` event types that carry the run's own error message."""
CODEX_STREAM_OPENING_EVENT_TYPE = "thread.started"
"""The event type that opens ``codex exec --json`` output."""
ALL_CODEX_TRANSCRIPT_SECTION_HEADERS = frozenset({"user", "codex", "exec", "thinking"})
"""Lines ``codex exec`` writes alone on stderr to open each part of the model's turn, as Codex CLI 0.174.0 prints them."""
ALL_SIGNED_OUT_METER_READ_SIGNATURES: tuple[str, ...] = ("authentication required to read rate limits",)
"""Case-insensitive parts of a Codex rate-limit read failure that mean the home is signed out, as Codex CLI 0.174.0 words it."""
ALL_TRANSCRIPT_EVENT_TYPES = frozenset({"system", "assistant", "user", "result", "stream_event", "rate_limit_event"})
"""Event ``type`` values that open a Claude Code ``json`` or ``stream-json`` transcript."""
STREAM_OPENING_EVENT_TYPE = "system"
"""The event type of the first line of a Claude Code ``stream-json`` transcript, the ``init`` event."""
CLAUDE_OUTPUT_FORMAT_OPTION = "--output-format"
STREAM_JSON_OUTPUT_FORMAT = "stream-json"
OPTION_VALUE_SEPARATOR = "="
JSON_OBJECT_OPENING = "{"
RUNTIME_DIAGNOSTIC_LINE_PATTERN = re.compile(
    r"(?:\(node:\d+\)|\(use\s`node\s|\[DEP\d+\]|(?:node|bun|npm)(?::|\s+warn\b)|[\w.]*warning:|deprecationwarning\b|deprecated\b)",
    re.IGNORECASE,
)
"""The opening of a runtime warning or deprecation notice that can land among ``stream-json`` lines.

Such as ``(node:4242) [DEP0040] DeprecationWarning: ...``, ``(Use `node
--trace-deprecation ...` to show where the warning was created)``,
``ExperimentalWarning: ...``, or ``npm warn deprecated ...``.
"""
TRUNCATED_RESULT_EVENT_PATTERN = re.compile(r'^\{\s*"type"\s*:\s*"result"\s*,.*?"result"\s*:\s*"(?P<text>(?:[^"\\]|\\.)*)', re.DOTALL)
SUCCESSFUL_RESULT_FIELD_PATTERN = re.compile(r'"is_error"\s*:\s*false')
PARTIAL_ESCAPE_PATTERN = re.compile(r"\\(?:u[0-9a-fA-F]{0,3})?$")
ALL_EXTRA_CREDIT_LIMIT_NAMES: tuple[str, ...] = (
    "individual usage limit",
    "org's monthly usage limit",
    "channel's monthly usage limit",
    "individual spend limit",
    "org's monthly spend limit",
    "monthly limit",
)
"""Spend and usage cap names Claude Code 2.1.337 prints beyond ``ALL_LIMIT_NAMES_BY_KIND``; each names no meter window."""
ALL_GENERIC_CLI_LIMIT_NAMES: tuple[str, ...] = ("limit", "usage limit", "fast limit")
"""Limit names Claude Code 2.1.337 prints that name neither a meter window nor a spend cap."""
ALL_CLI_LIMIT_NAMES: tuple[str, ...] = tuple(
    sorted(
        {
            *(each_name for all_names in ALL_LIMIT_NAMES_BY_KIND.values() for each_name in all_names),
            *ALL_EXTRA_CREDIT_LIMIT_NAMES,
            *ALL_GENERIC_CLI_LIMIT_NAMES,
        },
        key=lambda each_name: (-len(each_name), each_name),
    )
)
"""Every name Claude Code 2.1.337 puts after ``You've hit your`` or ``You've reached your``, longest first.

The binary builds each limit line as ``You've hit your <name>`` from these
names alone, so a name outside the list, such as ``rate limit``, is never a
CLI limit line.
"""
CLAUDE_LIMIT_NAME_REGEX = "|".join(re.escape(each_name).replace(r"\ ", r"\s") for each_name in ALL_CLI_LIMIT_NAMES)
CLAUDE_LIMIT_OPENING_REGEX = r"you've\s(?:hit|reached)\syour\s"
CLAUDE_OUT_OF_USAGE_REGEX = (
    r"(?P<opening>you're\sout\sof\susage\scredits|you're\sout\sof\sextra\susage"
    r"|your\sorganization\sis\sout\sof\susage\scredits(?:\sfor\sclaude\scode)?"
    r"|out\sof\susage\scredits\sfor\sclaude\scode"
    r"|your\sorganization's\susage\scredit\scap\sis\sreached(?:\sfor\sthis\speriod)?"
    r"|your\sorg\sis\sout\sof\susage(?=\s*[^\w\s'-]))"
)
CLAUDE_ACCOUNT_BLOCK_REGEX = (
    r"(?P<block>your\sseat\stype\sdoesn't\sinclude\s(?:extra\susage|usage\scredits|usage)"
    r"|your\susage\sallocation\shas\sbeen\sdisabled\sby\syour\sadmin"
    r"|your\sgroup's\susage\slimit\sis\sset\sto\s\$0"
    r"|this\sservice\sis\sdisabled\sfor\syour\sorg)"
)
CLAUDE_LIMIT_MESSAGE_END_REGEX = r"(?=\s*(?:$|[^\w\s'-]))"
CLAUDE_LISTED_LIMIT_MESSAGE_END_REGEX = r"(?=\s*(?:$|[·.]))"
CLAUDE_LIMIT_MESSAGE_PATTERN = re.compile(
    rf"(?:{CLAUDE_LIMIT_OPENING_REGEX}(?P<name>{CLAUDE_LIMIT_NAME_REGEX})"
    rf"|{CLAUDE_OUT_OF_USAGE_REGEX}|{CLAUDE_ACCOUNT_BLOCK_REGEX}){CLAUDE_LIMIT_MESSAGE_END_REGEX}",
    re.IGNORECASE,
)
"""The limit messages Claude Code 2.1.337 prints, at the start of a compared line.

``You've hit your <name>`` or ``You've reached your <name>``, where the name
is one of ``ALL_CLI_LIMIT_NAMES``, so ``You've hit your rate limit`` does
not count; ``You're out of usage credits``, ``You're out of extra usage``,
``Your organization is out of usage credits`` (with or without ``for Claude
Code``), ``Out of usage credits for Claude Code``, ``Your organization's
usage credit cap is reached`` (with or without ``for this period``), or
``Your org is out of usage`` before a separator; or one of the account
blocks: ``Your seat type doesn't include usage`` (or ``extra usage`` or
``usage credits``), ``Your usage allocation has been disabled by your
admin``, ``Your group's usage limit is set to $0``, ``This service is
disabled for your org``. Then the end of the line, or any separator that is
not a letter, digit, underscore, apostrophe, hyphen, or space, such as ``·``,
``•``, ``|``, ``—``, or a period.
"""
CLAUDE_LISTED_LIMIT_MESSAGE_PATTERN = re.compile(
    rf"(?:{CLAUDE_LIMIT_OPENING_REGEX}(?P<name>{CLAUDE_LIMIT_NAME_REGEX})"
    rf"|{CLAUDE_OUT_OF_USAGE_REGEX}|{CLAUDE_ACCOUNT_BLOCK_REGEX}){CLAUDE_LISTED_LIMIT_MESSAGE_END_REGEX}",
    re.IGNORECASE,
)
"""``CLAUDE_LIMIT_MESSAGE_PATTERN`` with only the separators Claude Code 2.1.337 writes after a limit name.

The last line of ``text`` output is the model's own text unless the CLI
stopped the run, so a line there counts only before the end of the line, a
``·``, or a period, as the CLI writes it. ``You've hit your rate limit.``
and ``You've hit your limit, so I stopped.`` written by the model do not
count.
"""
CLAUDE_MODEL_DISPLAY_NAME_REGEX = r"(?:Fable|Haiku|Mythos|Opus|Sonnet)"
CLAUDE_MODEL_ID_REGEX = r"claude-[\w.-]{1,40}(?:\[1m\])?"
CLAUDE_CLI_MODEL_NAME_REGEX = rf"(?:{CLAUDE_MODEL_DISPLAY_NAME_REGEX}(?:\s[^·\n]{{1,40}})?|{CLAUDE_MODEL_ID_REGEX})"
CLAUDE_WORD_MODEL_NAME_REGEX = (
    rf"(?:{CLAUDE_MODEL_DISPLAY_NAME_REGEX}"
    r"(?:\s(?:[\w.-]+|\([^()·\n]{1,30}\)|\[[^\[\]·\n]{1,10}\])){0,3}"
    rf"|{CLAUDE_MODEL_ID_REGEX})"
)


CLAUDE_ADMIN_REQUEST_PREFIX_REGEX = r"(?:[^\n·]{1,200}?[.!]\s+)?"
"""The admin request outcome Claude Code 2.1.337 may put before ``Claude stopped here because``.

The CLI writes ``${h} Claude stopped here because ...`` on the request-admin
path, where ``h`` is one sentence about the request, such as ``Couldn't send
your request to your admin.``.
"""


def _model_block_regex(model_name_regex: str, stopped_prefix_regex: str = "") -> str:
    return (
        rf"(?:{model_name_regex}\srequires|{stopped_prefix_regex}Claude\sstopped\shere\sbecause\s{model_name_regex}\snow\srequires)"
        r"\susage\scredits\."
    )


CLAUDE_MODEL_BLOCK_PATTERN = re.compile(_model_block_regex(CLAUDE_CLI_MODEL_NAME_REGEX, CLAUDE_ADMIN_REQUEST_PREFIX_REGEX))
"""A Claude Code 2.1.337 refusal to run a model the account reaches only with usage credits.

The CLI's own rule for the line: a model display name (``Fable``,
``Haiku``, ``Mythos``, ``Opus``, or ``Sonnet``), then optionally a space and
up to 40 characters that are not ``·`` or a line break, then ``requires usage
credits.``, such as ``Opus 4.7 (1M context) requires usage credits.`` or
``Sonnet 5.5 [1m] requires usage credits.``. A model id in place of the
display name, such as ``claude-fable-5-2 requires usage credits.``, also
counts, and so does the line the CLI writes when the prompt to confirm went
unanswered: ``Claude stopped here because Fable 5 now requires usage
credits.``, with or without one sentence about an admin request before it,
``CLAUDE_ADMIN_REQUEST_PREFIX_REGEX``.
"""
CLAUDE_MODEL_BLOCK_LINE_PATTERN = re.compile(
    rf"{_model_block_regex(CLAUDE_WORD_MODEL_NAME_REGEX)}"
    r"(?:\s(?:Switch\sto\sanother\smodel|Switch\smodels|Run\s/usage-credits|/model|To\skeep\sthis\sagent\sgoing)\b.*)?"
)
"""A whole line that is only that refusal, with the CLI's own advice after it, as the last line of ``text`` output must be.

Here the model name is a display name with up to three version words,
parenthesized parts, or bracketed parts, such as ``Opus 4.7 (1M context)``,
or a model id, so prose such as ``Opus is great; it requires usage
credits.`` the model wrote does not count.
"""
SUCCESS_RESULT_SUBTYPE = "success"
CLI_HINT_LINE_PREFIX = "/"
TYPOGRAPHIC_APOSTROPHE = "\u2019"
BYTE_ORDER_MARK = "\ufeff"
ANSI_ESCAPE_PATTERN = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
SESSION_WINDOW = SESSION_LIMIT_KIND
WEEKLY_WINDOW = WEEKLY_LIMIT_KIND
ALL_WINDOW_SPANS: dict[str, timedelta] = {
    SESSION_WINDOW: timedelta(hours=5),
    WEEKLY_WINDOW: timedelta(days=7),
}
"""The longest a window takes to reset, which bounds a spent mark for a limit in that window."""
UNKNOWN_RESET_SPENT_DURATION = timedelta(hours=1)
CREDIT_LIMIT_SPENT_DURATION = timedelta(hours=24)
MAX_SPENT_DURATION = timedelta(days=7)
"""The longest any spent mark holds an account, so no limit message or ``--spent`` reset parks it for longer."""
ALL_UTC_ZONE_NAMES = frozenset({"utc", "gmt", "etc/utc", "z"})
ALL_ZONE_ABBREVIATION_UTC_OFFSET_HOURS: dict[str, int] = {
    "est": -5,
    "edt": -4,
    "cst": -6,
    "cdt": -5,
    "mst": -7,
    "mdt": -6,
    "pst": -8,
    "pdt": -7,
    "akst": -9,
    "akdt": -8,
    "hst": -10,
}
"""United States time zone abbreviations a reset may carry, by their offset from UTC in hours."""
ALL_MONTH_ABBREVIATIONS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
HOURS_ON_A_CLOCK_FACE = 12
RESET_CLOCK_PRECISION = timedelta(minutes=1)
"""The smallest step of a reset clock time, so a named reset falls within that minute."""
RESET_CLOCK_SKEW = timedelta(seconds=PUBLISHED_USAGE_CLOCK_SKEW_SECONDS)
"""How far the host clock may run ahead of the clock the CLI read, so a reset that far behind *now* has just passed and does not roll a day."""
SIGNATURE_WORD_CONTINUATIONS = "_-"
"""Characters that continue a word, so a signature followed by one, as in ``limit_tracker``, is not a whole limit name."""
CP1252_MIDDLE_DOT_MOJIBAKE = chr(0x00C2) + chr(0x00B7)
"""A UTF-8 middle dot read as cp1252, which a Windows console can hand the broker in place of ``·``."""
NO_BREAK_SPACE = chr(0x00A0)
POST_MERIDIEM = "pm"
UNIX_RESET_PATTERN = re.compile(r"\|(?P<seconds>\d{9,11})\s*$")
RESET_WORD_PATTERN = re.compile(r"\bresets\s", re.IGNORECASE)
RESET_ZONE_PATTERN = re.compile(r"\((?P<zone>[^()]*)\)$")
MESSAGE_PART_SEPARATOR = "\u00b7"
SENTENCE_END = "."
ALL_PARENTHESES = ("(", ")")
RESET_MOMENT_PATTERN = re.compile(
    r"(?:(?P<month>[a-z]{3})[a-z]*\.?\s+(?P<day>\d{1,2}),?\s+(?:(?P<year>\d{4}),?\s+)?(?:at\s+)?)?"
    r"(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<meridiem>[ap]m)",
    re.IGNORECASE,
)
ACCOUNT_DIGEST_ARGUMENT = "--account-digest"
ACCOUNT_DIGEST_LENGTH = 12
ACCOUNT_DIGEST_ENCODING = "utf-8"
ACCOUNT_NAME_NOT_UNICODE_MESSAGE = "an account name holds a lone surrogate, so it has no UTF-8 form and no account digest"
ACCOUNT_DIGEST_PATTERN = re.compile(rf"[0-9a-f]{{{ACCOUNT_DIGEST_LENGTH}}}")
UNKNOWN_ACCOUNT_DIGEST_STATUS = "unknown_account_digest"
AMBIGUOUS_ACCOUNT_DIGEST_STATUS = "ambiguous_account_digest"
AMBIGUOUS_ACCOUNT_DIGEST_UNREAD_REASON = "pinned digest names more than one account; no meter read"
AMBIGUOUS_ACCOUNT_DIGEST_MESSAGE_TEMPLATE = (
    "{count} {product} accounts in the roster have digest {digest}; "
    "a pinned job needs a digest that names exactly one account"
)
UNKNOWN_ACCOUNT_DIGEST_MESSAGE_TEMPLATE = (
    "no {product} account in the roster has digest {digest}; "
    "an account digest is the first 12 hex digits of the SHA-256 of the account name"
)
CLOUD_SESSION_UNREAD_REASON = "cloud session: the usage meter is not read"
CLOUD_SESSION_RUN_REASON = "cloud session: the job runs on the session's own account, and no usage meter is read"
NO_USABLE_ACCOUNT_STATUS = "no_usable_account"
NO_USABLE_REASON_SEPARATOR = "; "
ACCOUNT_NAME_SEPARATOR = ", "
SIGN_IN_FAILED_STATUS = "sign_in_failed"
MODEL_BLOCKED_STATUS = "model_blocked"
"""The attempt status of an account whose CLI refused the job's model without usage credits; no spent mark is saved."""
CLAUDE_SIGN_IN_FAILURE_PATTERN = re.compile(
    r"(?:(?:not\slogged\sin|authentication\srequired|invalid\sapi\skey|invalid\sauth\stoken|oauth\stoken\srevoked"
    r"|login\sexpired|login\sreached\sits\stime\slimit|your\sorganization\shas\sdisabled\sapi\skey\sauthentication)\s*·"
    r"|failed\sto\sauthenticate\."
    r"|failed\sto\sauthenticate:\s(?:your\sclaude\.ai\slogin\sexpired|oauth\ssession\sexpired|oauth\stoken\srevoked"
    r"|this\slogin\sreached\sits\stime\slimit)\b"
    r"|(?:please\srun\s/login|run\s/status\sfor\sdetails)\s*·\s*api\serror\b"
    r"|session\sexpired\.\splease\srun\s/login\b)",
    re.IGNORECASE,
)
"""The sign-in refusals Claude Code 2.1.337 prints, at the start of a line the CLI reports.

``Not logged in ·``, ``Authentication required ·``, ``Invalid API key ·``,
``Invalid auth token ·``, ``OAuth token revoked ·``, ``Login expired ·``,
``Login reached its time limit ·``, ``Your organization has disabled API key
authentication ·``, ``Failed to authenticate.`` (the 401 and 403 refusal of a
run), the four ``Failed to authenticate:`` lines the CLI prints for a login
that cannot renew (``your claude.ai login expired``, ``OAuth session
expired``, ``OAuth token revoked``, ``this login reached its time limit``),
``Please run /login · API Error`` or ``Run /status for details · API
Error``, and ``Session expired. Please run /login``. The same words in the
middle of a line, such as an MCP server's ``SSE error: authorization
failed`` or a hook's ``stored token expired``, do not count, and neither
does another ``Failed to authenticate:`` line, such as a tool's
``Failed to authenticate: gh token missing``, so a line another program
writes in that shape does not stop the account.
"""
NO_USABLE_TOKEN_REASON_PREFIX = NO_ACCESS_TOKEN_ERROR_TEMPLATE.partition("{")[0]
REPORT_INDENT_SPACES = 2
PLACEHOLDER_NAME_SLOT = "{name}"
BROKER_STATE_DIRECTORY_NAME = "account-broker"
BROKER_STATE_FILE_NAME = "state.json"
BROKER_STATE_TEMP_SUFFIX = ".json"
BROKER_STATE_LOCK_SUFFIX = ".lock"
WINDOWS_PLATFORM = "win32"
STATE_FILE_SHARING_RETRY_SECONDS = 15.0
"""How long a state file read or swap retries on Windows while the processes that hold the file open stay the same."""
STATE_FILE_SHARING_TOTAL_SECONDS = 120.0
"""How long a state file read or swap retries on Windows in all, while the processes that hold the file keep changing."""
STATE_FILE_SHARING_FIRST_DELAY_SECONDS = 0.01
STATE_FILE_SHARING_MAX_DELAY_SECONDS = 0.25
STATE_FILE_SHARING_DELAY_FACTOR = 2.0
STATE_FILE_SHARING_JITTER_FLOOR = 0.5
"""The smallest share of a retry's backoff step the broker waits; the wait is drawn evenly from this share to the whole step."""
STATE_FILE_BUSY_MESSAGE_TEMPLATE = (
    "broker state file {path} stayed open in another process for {seconds:g} s; the state was not saved"
)
STATE_FILE_CHURN_MESSAGE_TEMPLATE = (
    "broker state file {path} stayed open, held by one process after another, for {seconds:g} s; the state was not saved"
)
FILE_READ_ATTRIBUTES_ACCESS = 0x80
FILE_SHARE_EVERY_MODE = 0x7
OPEN_EXISTING_DISPOSITION = 3
FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
FILE_PROCESS_IDS_USING_FILE_INFORMATION_CLASS = 47
"""The ``NtQueryInformationFile`` class that lists the process ids holding a file open."""
FILE_HOLDER_LIST_CAPACITY = 1024
"""How many process ids the holder query reads at most."""
FILE_HOLDER_COUNT_BYTES = 4
"""The width of the process id count, which the list follows at the alignment of one pointer-sized id."""
ALL_ACCOUNT_ENVIRONMENT_VARIABLES = (
    CLAUDE_CONFIG_DIR_ENV_VAR,
    CODEX_HOME_ENVIRONMENT_VARIABLE,
    CODEX_ACCOUNT_PROFILES_ENVIRONMENT_VARIABLE,
    CODEX_PROFILES_ROOT_ENVIRONMENT_VARIABLE,
    CODEX_WEEKLY_FLOOR_DISABLED_ENVIRONMENT_VARIABLE,
    PROFILES_ROOT_ENVIRONMENT_VARIABLE,
)
"""Variables that point the account tools at a developer's own account roots, Codex home and Codex roster, or lift the Codex weekly floor."""
ALL_BATCH_FILE_EXTENSIONS = frozenset({".bat", ".cmd"})
CMD_SHELL_METACHARACTERS = "&|<>^%!\"\r\n"
CLAUDE_BINARY_NAME = "claude"
ALL_CLAUDE_BINARY_CANDIDATE_RELATIVE_PARTS: tuple[tuple[str, ...], ...] = (
    (".local", "bin", "claude.exe"),
    (".local", "bin", "claude"),
)
ALL_LOGIN_REFRESH_ARGUMENTS: tuple[str, ...] = (
    "-p",
    "ok",
    "--model",
    "haiku",
    "--setting-sources",
    "local",
    "--settings",
    '{"enabledPlugins": {}, "autoMemoryEnabled": false}',
    "--strict-mcp-config",
    "--mcp-config",
    '{"mcpServers": {}}',
    "--no-session-persistence",
    "--disable-slash-commands",
    "--tools",
    "",
    "--max-turns",
    "1",
)
ALL_LOGIN_REFRESH_ENVIRONMENT: dict[str, str] = {
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    "DISABLE_TELEMETRY": "1",
    "DISABLE_ERROR_REPORTING": "1",
    "DISABLE_AUTOUPDATER": "1",
}
LOGIN_REFRESH_TIMEOUT_SECONDS = 120.0
UNATTENDED_LAUNCH_MODULE_NAME: str = "account_broker_unattended"
ALL_ADAPTER_FAILURE_TYPES: tuple[type[Exception], ...] = (Exception,)

ALL_PARENT_CLAUDE_SESSION_VARIABLES: frozenset[str] = frozenset({
    "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_CODE_REMOTE",
    "CLAUDE_CODE_REMOTE_SESSION_ID",
    "CLAUDE_CODE_MESSAGING_SOCKET",
    "CLAUDE_CODE_MESSAGING_TOKEN",
    "CLAUDE_SESSION_INGRESS_TOKEN_FILE",
    "CLAUDE_CODE_POST_FOR_SESSION_INGRESS_V2",
    "CLAUDE_CODE_TEE_SDK_STDOUT",
    "CLAUDE_CODE_SYNC_SESSION_REFS",
    "CLAUDE_CODE_CHILD_SESSION",
    "CLAUDE_CODE_SESSION_ATTENDED",
    "CLAUDECODE",
    "CLAUDE_PID",
    "CLAUDE_AFTER_LAST_COMPACT",
    "CLAUDE_CODE_DIAGNOSTICS_FILE",
    "CLAUDE_CODE_REMOTE_SEND_KEEPALIVES",
    "CLAUDE_CODE_WORKER_EPOCH",
    "CLAUDE_CODE_SYNC_SKILLS",
    "CLAUDE_EFFORT",
})


def codex_usage_limit_signatures() -> tuple[str, ...]:
    """Return the line openings that mark a Codex quota refusal.

    ::

        "ERROR: You've hit your usage limit. Upgrade to Plus ..."            ->  a quota refusal
        "ERROR: exceeded retry limit, last status: 429 Too Many Requests"  ->  a job failure
        "I added a rate limit to the API handler."                          ->  a job failure

    The openings are the quota messages the Codex CLI 0.174.0 binary
    prints, ``ALL_CODEX_QUOTA_MESSAGE_OPENINGS``. A rate limit is not quota
    exhaustion: Codex retries an HTTP 429 itself and, once its retries run
    out, fails the run, which the broker reports as a job failure.

    Returns:
        Case-insensitive line openings.
    """
    return ALL_CODEX_QUOTA_MESSAGE_OPENINGS


def normalize_account_digest(digest_text: str) -> str:
    """Return a pinned account digest in the form the broker compares.

    ::

        " 0A1B2C3D4E5F "  ->  "0a1b2c3d4e5f"

    ``account_digest`` gives lowercase hex digits, so the command line and
    ``run_job`` both pass a caller's digest through here before they compare
    it, and the digit case does not matter.

    Args:
        digest_text: The digest a caller gave.

    Returns:
        The digest without padding, in lowercase.
    """
    return digest_text.strip().casefold()


def account_digest(account_name: str) -> str:
    """Return the digest that names an account without its name.

    ::

        "main"  ->  the first 12 hex digits of sha256(b"main")

        "\\ud800alpha"  ->  AccountNameNotUnicodeError

    The value matches the ``account_digest`` an eval trial records, so a
    caller pins a run to the account an earlier trial ran on. A name with a
    lone surrogate, which a ``claude-chain.json`` ``command`` such as
    ``"\\ud800alpha"`` decodes to, has no UTF-8 form; the eval refuses a trial
    whose report names one, so the broker refuses it too, with the same exit
    2 as any other unreadable account list, and the message leaves the name out.

    Args:
        account_name: The broker's routing name for the account.

    Returns:
        The first ``ACCOUNT_DIGEST_LENGTH`` hex digits of the SHA-256 of the name.

    Raises:
        AccountNameNotUnicodeError: The name holds a lone surrogate. It is a
            ``BrokerConfigurationError``, so the broker exits 2.
    """
    try:
        name_bytes = account_name.encode(ACCOUNT_DIGEST_ENCODING)
    except UnicodeEncodeError as error:
        raise AccountNameNotUnicodeError(ACCOUNT_NAME_NOT_UNICODE_MESSAGE) from error
    return hashlib.sha256(name_bytes).hexdigest()[:ACCOUNT_DIGEST_LENGTH]


def meter_read_delay_seconds(attempt_index: int) -> float:
    """Seconds to wait before a meter read retry, where the first retry has index 1."""
    return min(METER_READ_FIRST_DELAY_SECONDS * METER_READ_DELAY_FACTOR ** (attempt_index - 1), METER_READ_MAX_DELAY_SECONDS)


def utc_time_text(moment: datetime | None) -> str | None:
    return moment.astimezone(timezone.utc).isoformat() if moment is not None else None


def parse_utc_time(timestamp: object) -> datetime | None:
    """Parse an ISO timestamp as UTC.

    Args:
        timestamp: Serialized timestamp.

    Returns:
        UTC timestamp or None.
    """
    if not isinstance(timestamp, str):
        return None
    try:
        parsed = datetime.fromisoformat(timestamp)
    except ValueError:
        return None
    return parsed.astimezone(timezone.utc) if parsed.tzinfo is not None else None


class Product(str, Enum):
    CLAUDE = "claude"
    CODEX = "codex"


class BrokerConfigurationError(Exception):
    """An account list cannot be read."""


class BrokerStateHeldRunFatal(BrokerConfigurationError):
    """Another process held the broker state file open past the retry window, so the broker run stops with exit 2."""


class AccountNameNotUnicodeError(BrokerConfigurationError):
    """An account name holds a lone surrogate, so it has no UTF-8 form and no digest; the broker run stops with exit 2."""


@dataclass(frozen=True)
class Account:
    product: Product
    name: str
    home: Path
    is_main: bool = False
    command: str | None = None
    priority: int | None = None
    profile: str | None = field(default=None, compare=False)

    @property
    def launcher(self) -> str | None:
        if self.product is not Product.CLAUDE:
            return None
        command = PureWindowsPath(self.command or "").stem
        if command.casefold().startswith("claude-"):
            return command
        if self.profile:
            return PureWindowsPath(CLAUDE_LAUNCHER_PROGRAM.file_name_template.format(profile_name=self.profile)).stem
        return None


@dataclass(frozen=True)
class Meters:
    session_percent_left: float | None
    session_resets_at: datetime | None
    weekly_percent_left: float | None
    weekly_resets_at: datetime | None
    plan_type: str | None = None
    has_credits: bool = False
    is_credits_unlimited: bool = False
    credit_balance: float | None = None
    measured_at: datetime | None = field(default=None, compare=False)

    @property
    def tightest_percent_left(self) -> float | None:
        all_percentages = (self.session_percent_left, self.weekly_percent_left)
        return min((each_percent for each_percent in all_percentages if each_percent is not None), default=None)

    @property
    def has_spendable_credits(self) -> bool:
        if self.is_credits_unlimited:
            return True
        return self.has_credits and self.credit_balance is not None and self.credit_balance > 0


@dataclass(frozen=True)
class MeterRead:
    """The outcome of reading one account's meters, after every retry.

    ::

        read succeeds                         ->  MeterRead(meters)
        read times out on every attempt       ->  MeterRead(None, "usage probe failed: timed out", None, True)
        HTTP 429 with Retry-After: 900        ->  MeterRead(None, "...HTTP Error 429...", 900.0, True, 429)
        HTTP 401 from the usage endpoint      ->  MeterRead(None, "...HTTP Error 401...", None, False, 401)
        account signed out                    ->  MeterRead(None, "no usable bearer token")

    A transient failure, such as a timeout, a connection error, or a rate
    limit, says nothing about the account's quota, so the broker keeps its
    last good reading. A signed-out account, a Codex home whose rate-limit
    read reports that authentication is required, an HTTP 401 or 403 from the
    usage endpoint, a missing executable, or a file error is not transient.
    ``http_status`` is the usage endpoint's HTTP status when the failure
    carries one.
    """

    meters: Meters | None
    unread_reason: str | None = None
    rate_limit_hold_seconds: float | None = None
    is_transient: bool = False
    http_status: int | None = None


@dataclass(frozen=True)
class Reading:
    account: Account
    meters: Meters | None
    unread_reason: str | None = None
    measured_at: datetime | None = None
    retry_at: datetime | None = None
    is_cloud_session_account: bool = False
    http_status: int | None = None


@dataclass(frozen=True)
class Decision:
    action: str
    account: Account | None
    resets_at: datetime | None
    reason: str
    tier: str | None
    wait_cause: str | None = None
    all_unread_names: tuple[str, ...] | None = None


@dataclass(frozen=True)
class JobOutcome:
    returncode: int
    stdout: str
    stderr: str
    account_name: str | None
    attempts: tuple[tuple[str, str], ...]
    status: str
    session_id: str | None
    wait_reset_at: datetime | None
    wait_reason: str | None = None
    account_launcher: str | None = None
    account_email: str | None = None


@dataclass
class Report:
    product: Product
    command: list[str]
    events: list[dict[str, object]] = field(default_factory=list)
    final_decision: Decision | None = None
    all_readings: tuple[Reading, ...] = ()
    account_email: str | None = None
    pinned_account_digest: str | None = None
    child_exit_code: int | None = None


MeterReader = Callable[[Account], Meters | None]
AccountLoader = Callable[[], Sequence[Account]]
SubprocessRunner = Callable[..., subprocess.CompletedProcess[str]]


@dataclass(frozen=True)
class ProductAdapter:
    load_accounts: AccountLoader
    read_meters: MeterReader
    environment_variable: str
    usage_limit_signatures: tuple[str, ...]


def _is_at_or_under(room: float | None, floor: float) -> bool:
    return room is not None and room <= floor


def _claude_blocking_flags(meters: Meters, is_main: bool) -> tuple[bool, bool]:
    session_key, weekly_key = (
        ("main_session_used_ceiling", "main_weekly_used_ceiling")
        if is_main
        else ("extra_session_used_ceiling", "extra_weekly_used_ceiling")
    )
    return (
        _is_at_or_under(meters.session_percent_left, FULL_PERCENT - ALL_CLAUDE_FLOORS[session_key]),
        _is_at_or_under(meters.weekly_percent_left, FULL_PERCENT - ALL_CLAUDE_FLOORS[weekly_key]),
    )


def _account_reset(reading: Reading, is_spent: bool = False) -> datetime | None:
    meters = reading.meters
    if meters is None:
        return None
    if is_spent:
        return _soonest_reset(meters)
    if reading.account.product is Product.CLAUDE:
        all_blocking_flags = _claude_blocking_flags(meters, reading.account.is_main)
    else:
        all_blocking_flags = codex_blocking_flags(meters)
    all_resets = (meters.session_resets_at, meters.weekly_resets_at)
    all_blocking_resets = [reset for is_blocking, reset in zip(all_blocking_flags, all_resets) if is_blocking]
    all_known_resets = [reset for reset in all_blocking_resets if reset is not None]
    if len(all_known_resets) < len(all_blocking_resets):
        return None
    return max(all_known_resets, default=None)


def _soonest_reset(meters: Meters) -> datetime | None:
    return min((reset for reset in (meters.session_resets_at, meters.weekly_resets_at) if reset is not None), default=None)


def limit_line_text(line: str) -> str:
    """Return a line of CLI output the way the broker compares it with a usage-limit opening.

    ::

        "\\x1b[31mYou\u2019ve hit your weekly limit\\x1b[0m  "  ->  "You've hit your weekly limit"
        "\\ufeffYou've hit your session limit"                 ->  "You've hit your session limit"
        "You've hit your\\u00a0limit \\u00c2\\u00b7 resets 5pm"     ->  "You've hit your limit · resets 5pm"

    ANSI color codes and a UTF-8 byte order mark are dropped, the line is
    stripped, a typographic apostrophe reads as a plain one, a no-break
    space reads as a space, and a middle dot read as cp1252 reads as ``·``.

    Args:
        line: One line of stderr or of a run's final result.

    Returns:
        The line as compared.
    """
    without_codes = ANSI_ESCAPE_PATTERN.sub("", line).replace(BYTE_ORDER_MARK, "")
    plain_text = without_codes.replace(NO_BREAK_SPACE, " ").replace(CP1252_MIDDLE_DOT_MOJIBAKE, MESSAGE_PART_SEPARATOR)
    return plain_text.strip().replace(TYPOGRAPHIC_APOSTROPHE, "'")


def opens_with_signature(line_text: str, all_signatures: Sequence[str]) -> bool:
    """Report whether a compared line opens with one whole usage-limit signature.

    ::

        "You've hit your weekly limit · resets 5am (UTC)"  ->  True
        "You've hit your weekly limits page"               ->  False
        "You've hit your session limit_tracker"            ->  False
        "You've hit your weekly limit-free tier"           ->  False
        "You've hit your target: all 12 tests pass"        ->  False

    Args:
        line_text: A line from ``limit_line_text``.
        all_signatures: Case-insensitive line openings.

    Returns:
        True when the line opens with a signature that is not followed by a
        letter, a digit, an underscore, or a hyphen.
    """
    folded_text = line_text.casefold()
    for each_signature in all_signatures:
        folded_signature = each_signature.casefold()
        if not folded_signature or not folded_text.startswith(folded_signature):
            continue
        following_text = folded_text[len(folded_signature):]
        if not following_text or not _continues_a_word(following_text[0]):
            return True
    return False


def _continues_a_word(character: str) -> bool:
    return character.isalnum() or character in SIGNATURE_WORD_CONTINUATIONS


def is_claude_limit_line(line_text: str, all_signatures: Sequence[str], is_model_written: bool = False) -> bool:
    """Report whether a compared line is a Claude Code limit message.

    ::

        "You've hit your weekly limit · resets 5am (UTC)"                        ->  True
        "You've hit your org's monthly spend limit · resets 5pm"                 ->  True
        "You've hit your limit · resets 5pm (America/New_York)"                  ->  True
        "Your org is out of usage · add funds to continue"                       ->  True
        "Your organization is out of usage credits for Claude Code · Add credits"  ->  True
        "You've hit your rate limit · try again in 1m"                           ->  False
        "You've hit your session limit · try again in 5m"                        ->  True
        "You've hit your target limit in the tests"                              ->  False
        "You've hit your session limit_tracker threshold"                        ->  False
        "Your seat type doesn't include usage credits"                           ->  True
        "You've hit your limit — resets 5pm", model written                      ->  False

    The line opens with one of *all_signatures*, as ``opens_with_signature``
    reads it, or matches ``CLAUDE_LIMIT_MESSAGE_PATTERN``, which takes only
    the limit names the CLI prints. With *is_model_written*, the message
    must end the line or meet a ``·`` or a period,
    ``CLAUDE_LISTED_LIMIT_MESSAGE_PATTERN``. What follows the limit name is
    not read, so ``· try again in 5m`` after a limit name the CLI prints is
    still a usage limit: the CLI never writes that wording after one. ``You've
    hit your rate limit · try again in 1m`` names a limit the CLI never
    prints, so it does not count.

    Args:
        line_text: A line from ``limit_line_text``.
        all_signatures: Case-insensitive line openings.
        is_model_written: True for a line the model may have written.

    Returns:
        True when the line reports a usage limit.
    """
    message_pattern = CLAUDE_LISTED_LIMIT_MESSAGE_PATTERN if is_model_written else CLAUDE_LIMIT_MESSAGE_PATTERN
    return opens_with_signature(line_text, all_signatures) or message_pattern.match(line_text) is not None


def is_claude_model_block_line(line_text: str, is_whole_line_only: bool = False) -> bool:
    """Report whether a compared line is a Claude Code refusal to run a model without usage credits.

    ::

        "Opus 4.7 requires usage credits."                                       ->  True
        "Opus 4.7 (1M context) requires usage credits."                          ->  True
        "claude-fable-5-2 requires usage credits."                               ->  True
        "Claude stopped here because Fable 5 now requires usage credits. ..."    ->  True
        "Fable 5 requires usage credits. Switch models"                          ->  True
        "The Opus model requires usage credits for this org"                     ->  False
        "Opus is great; it requires usage credits.", whole line                  ->  False
        "Opus 4.7 requires usage credits. I stopped.", whole line                ->  False

    Args:
        line_text: A line from ``limit_line_text``.
        is_whole_line_only: True for a line the model may have written, which
            counts only as a whole ``CLAUDE_MODEL_BLOCK_LINE_PATTERN`` line.

    Returns:
        True when the line opens with ``CLAUDE_MODEL_BLOCK_PATTERN``, or with
        *is_whole_line_only*, when the whole line matches
        ``CLAUDE_MODEL_BLOCK_LINE_PATTERN``.
    """
    if is_whole_line_only:
        return CLAUDE_MODEL_BLOCK_LINE_PATTERN.fullmatch(line_text) is not None
    return CLAUDE_MODEL_BLOCK_PATTERN.match(line_text) is not None


def is_signed_out_meter_read(unread_reason: str | None) -> bool:
    """Report whether a meter read failure says the account is signed out.

    ::

        "rate-limit read failed: {... 'codex account authentication required to read rate limits'}"  ->  True
        "codex app-server failed: timed out"                                                             ->  False

    Args:
        unread_reason: The failure text of the read, or None.

    Returns:
        True when the text holds one of ``ALL_SIGNED_OUT_METER_READ_SIGNATURES``.
    """
    folded_reason = (unread_reason or "").casefold()
    return any(each_signature in folded_reason for each_signature in ALL_SIGNED_OUT_METER_READ_SIGNATURES)


def is_signed_out_reading(reading: Reading) -> bool:
    """Report whether a meter read that kept no meters shows the account signed out.

    ::

        no usable bearer token                                  ->  True
        Codex home: authentication required to read rate limits ->  True
        usage endpoint answered 401 or 403                      ->  True
        timed out, HTTP 429, or the read kept meters            ->  False

    Args:
        reading: One account's reading.

    Returns:
        True when the read kept no meters and the token was refused or missing.
    """
    if reading.meters is not None or reading.unread_reason is None:
        return False
    return (
        reading.unread_reason.startswith(NO_USABLE_TOKEN_REASON_PREFIX)
        or is_signed_out_meter_read(reading.unread_reason)
        or reading.http_status in ALL_REJECTED_SIGN_IN_HTTP_STATUSES
    )


def _limit_kind(limit_message: str) -> str | None:
    message_text = limit_line_text(limit_message)
    folded_text = message_text.casefold()
    message_shape = CLAUDE_LIMIT_MESSAGE_PATTERN.match(message_text)
    is_credit_shape = message_shape is not None and (message_shape["opening"] or message_shape["block"])
    if folded_text.startswith(OUT_OF_CREDITS_MESSAGE_OPENING) or is_credit_shape:
        return CREDIT_LIMIT_KIND
    if message_shape is not None:
        limit_text = message_shape["name"].casefold()
    elif folded_text.startswith(LIMIT_MESSAGE_OPENING):
        limit_text = folded_text[len(LIMIT_MESSAGE_OPENING):]
    else:
        return None
    if opens_with_signature(limit_text, ALL_EXTRA_CREDIT_LIMIT_NAMES):
        return CREDIT_LIMIT_KIND
    return next(
        (
            each_kind
            for each_kind, all_limit_names in ALL_LIMIT_NAMES_BY_KIND.items()
            if opens_with_signature(limit_text, all_limit_names)
        ),
        None,
    )


def host_wall_moment(wall_time: datetime) -> datetime:
    """Return a wall time of the host's local zone as an aware moment, by the host's rules for that date."""
    return wall_time.replace(tzinfo=None).astimezone()


def host_moment_at(instant: datetime) -> datetime:
    """Return an aware UTC instant as the host's local wall time, with the offset in force then."""
    return instant.astimezone()


class HostLocalZone(tzinfo):
    """The host's local zone, with the UTC offset its rules give on each date.

    ::

        host in America/New_York, 2027-03-13 12:00 UTC  ->  2027-03-13 07:00, UTC-5
        the same zone, a wall time of 2027-03-15 10:00  ->  UTC-4

    ``datetime.astimezone()`` with no zone gives a fixed offset, the one in
    force at that instant, so a reset days away across a daylight saving
    change would read an hour off. This zone asks the host for the offset of
    each wall time it is given. In the hour a fall-back change repeats, a
    moment on the second pass carries ``fold=1``, so its wall time keeps the
    later offset.
    """

    def utcoffset(self, moment: datetime | None) -> timedelta | None:
        return host_wall_moment(moment).utcoffset() if moment is not None else None

    def dst(self, moment: datetime | None) -> timedelta | None:
        return None

    def tzname(self, moment: datetime | None) -> str | None:
        return host_wall_moment(moment).tzname() if moment is not None else None

    def fromutc(self, moment: datetime) -> datetime:
        local_moment = host_moment_at(moment.replace(tzinfo=timezone.utc))
        wall_moment = local_moment.replace(tzinfo=self, fold=0)
        if wall_moment.utcoffset() == local_moment.utcoffset():
            return wall_moment
        return wall_moment.replace(fold=1)


def _reset_zone(zone_name: str | None) -> tzinfo:
    folded_zone_name = zone_name.strip().casefold() if zone_name is not None else None
    if folded_zone_name in ALL_UTC_ZONE_NAMES:
        return timezone.utc
    if folded_zone_name in ALL_ZONE_ABBREVIATION_UTC_OFFSET_HOURS:
        offset_hours = ALL_ZONE_ABBREVIATION_UTC_OFFSET_HOURS[folded_zone_name]
        return timezone(timedelta(hours=offset_hours), zone_name.strip().upper())
    if zone_name is not None:
        try:
            return ZoneInfo(zone_name.strip())
        except (KeyError, ValueError, OSError):
            pass
    return HostLocalZone()


def _clock_hour(hour_text: str, meridiem: str) -> int | None:
    hour = int(hour_text)
    if not 1 <= hour <= HOURS_ON_A_CLOCK_FACE:
        return None
    return hour % HOURS_ON_A_CLOCK_FACE + (HOURS_ON_A_CLOCK_FACE if meridiem.casefold() == POST_MERIDIEM else 0)


def limit_message_reset(limit_message: str, now: datetime) -> datetime | None:
    """Read the reset time a usage-limit message names.

    ::

        "You've hit your session limit · resets 5am (UTC)", now 2026-10-03 00:00 UTC  ->  2026-10-03 05:00 UTC
        "You've hit your weekly limit · resets Dec 9, 10am (UTC)", now in December    ->  Dec 9 10:00 UTC
        "You've hit your session limit · resets 2:05pm (UTC)", now 14:05:14 UTC       ->  14:05 UTC
        "Claude AI usage limit reached|1790000000"                                    ->  that Unix time
        "You've hit your weekly limit"                                                ->  None

    Claude Code words a reset within a day as a clock time and a later reset
    as a month, day, and clock time, with the year when it differs, and adds
    the time zone in parentheses. A clock time is the next one whose minute
    had not ended ``RESET_CLOCK_SKEW`` before *now*, so a reset in the minute
    *now* falls in, or just behind a host clock that runs ahead, stays that
    minute and does not roll a full day. A month and day without a year that falls
    before *now* is in the next year when that lands within
    ``MAX_SPENT_DURATION`` of *now*, as ``Jan 2`` read on Dec 31; otherwise
    it stays in the past. A zone is UTC, a United States abbreviation such
    as ``PST``, or a zone name such as ``America/Los_Angeles``. A message
    without a zone, or with a zone this host cannot load, reads in the
    host's local zone, which is the zone the CLI on the same host prints,
    with the offset the host's rules give on the reset's own date,
    ``HostLocalZone``. A period may end the message.

    Args:
        limit_message: The line that reported the usage limit.
        now: The time the run started.

    Returns:
        The reset in UTC, or None when the message names none that parses.
    """
    unix_reset = UNIX_RESET_PATTERN.search(limit_message)
    if unix_reset is not None:
        return _unix_reset(unix_reset["seconds"])
    reset_parts = _reset_parts(limit_message)
    moment = RESET_MOMENT_PATTERN.fullmatch(reset_parts[0]) if reset_parts else None
    if moment is None:
        return None
    local_now = now.astimezone(_reset_zone(reset_parts[1]))
    try:
        return _next_reset_moment(moment, local_now).astimezone(timezone.utc)
    except ValueError:
        return None


def _reset_parts(limit_message: str) -> tuple[str, str | None] | None:
    """Split the reset a limit message names into its moment and its zone.

    ::

        "... · resets Dec 9, 10am (UTC) · progress saved"  ->  ("Dec 9, 10am", "UTC")
        "... It resets Jan 5, 10am."                        ->  ("Jan 5, 10am", None)
        "... · resets (UTC"                                 ->  None

    The split uses plain string steps, so its time grows with the length of
    the line and no run of spaces slows it down.
    """
    reset_word = RESET_WORD_PATTERN.search(limit_message)
    if reset_word is None:
        return None
    reset_text = limit_message[reset_word.end():].split(MESSAGE_PART_SEPARATOR, 1)[0].strip()
    reset_text = reset_text.removesuffix(SENTENCE_END).strip()
    zone = RESET_ZONE_PATTERN.search(reset_text)
    moment_text = reset_text[:zone.start()].strip() if zone else reset_text
    if any(each_parenthesis in moment_text for each_parenthesis in ALL_PARENTHESES):
        return None
    return moment_text, zone["zone"] if zone else None


def _unix_reset(seconds_text: str) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(seconds_text), timezone.utc)
    except (ValueError, OSError, OverflowError):
        return None


def _next_reset_moment(moment: re.Match[str], local_now: datetime) -> datetime:
    hour = _clock_hour(moment["hour"], moment["meridiem"])
    if hour is None:
        raise ValueError(f"no clock hour in {moment[0]!r}")
    minute = int(moment["minute"] or 0)
    if moment["month"] is None:
        candidate = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        return candidate if _has_named_minute_left(candidate, local_now) else candidate + timedelta(days=1)
    month = ALL_MONTH_ABBREVIATIONS.index(moment["month"].casefold()) + 1
    year = int(moment["year"]) if moment["year"] else local_now.year
    candidate = datetime(year, month, int(moment["day"]), hour, minute, tzinfo=local_now.tzinfo)
    if moment["year"] or _has_named_minute_left(candidate, local_now):
        return candidate
    next_year_candidate = candidate.replace(year=year + 1)
    return next_year_candidate if next_year_candidate <= local_now + MAX_SPENT_DURATION else candidate


def _has_named_minute_left(candidate: datetime, local_now: datetime) -> bool:
    return candidate + RESET_CLOCK_PRECISION + RESET_CLOCK_SKEW > local_now


def _is_clock_only_reset(limit_message: str) -> bool:
    reset_parts = _reset_parts(limit_message)
    moment = RESET_MOMENT_PATTERN.fullmatch(reset_parts[0]) if reset_parts else None
    return moment is not None and moment["month"] is None


def _window_reset(meters: Meters | None, kind: str | None) -> datetime | None:
    if meters is None or kind not in ALL_WINDOW_SPANS:
        return None
    return meters.session_resets_at if kind == SESSION_WINDOW else meters.weekly_resets_at


def _message_reset_end(limit_message: str, now: datetime, meters: Meters | None, kind: str | None) -> datetime | None:
    """Return the moment the reset a limit message names has passed.

    ::

        "... · resets 2:05pm (UTC)", reading's session reset 14:05:42 UTC     ->  14:05:42 UTC
        "... · resets 2:05pm (UTC)", no reset of the reading in that minute   ->  14:06 UTC
        weekly "... · resets 1:30pm (UTC)" from 13:00, weekly reset tomorrow 13:30  ->  tomorrow 13:30 UTC
        "Claude AI usage limit reached|1790000000"                               ->  that Unix time

    A clock reset names only its minute. A reset of the reading inside that
    minute gives the second. A clock reset also names no day, so when the
    reading's reset of the window the message names falls on that minute of
    the next day, that reset is the one. Otherwise the end of the minute,
    ``RESET_CLOCK_PRECISION`` after it, is the first moment the reset has
    surely passed.
    """
    message_reset = limit_message_reset(limit_message, now)
    if message_reset is None or UNIX_RESET_PATTERN.search(limit_message) is not None:
        return message_reset
    minute_end = message_reset + RESET_CLOCK_PRECISION
    all_reading_resets = (meters.session_resets_at, meters.weekly_resets_at) if meters is not None else ()
    reset_in_minute = next(
        (each_reset for each_reset in all_reading_resets if each_reset is not None and message_reset <= each_reset < minute_end),
        None,
    )
    if reset_in_minute is not None:
        return reset_in_minute
    window_reset = _window_reset(meters, kind)
    next_day_reset = message_reset + timedelta(days=1)
    is_next_day_window_reset = window_reset is not None and next_day_reset <= window_reset < next_day_reset + RESET_CLOCK_PRECISION
    if is_next_day_window_reset and _is_clock_only_reset(limit_message):
        return window_reset
    return minute_end


def usage_limit_spent_until(limit_message: str, reading: Reading, now: datetime) -> datetime:
    """Return how long a usage limit keeps an account spent.

    ::

        "You've hit your weekly limit · resets Dec 9, 10am (UTC)"   ->  Dec 9 10:01 UTC
        "You've hit your session limit · resets 2:05pm (UTC)" at 14:05:14, session reset 14:05:42  ->  14:05:42 UTC
        "You've hit your org's monthly spend limit", weekly reset in 3 days  ->  that weekly reset
        "You've hit your session limit", session reset in 2 hours  ->  that session reset
        "You've hit your session limit", weekly-only reading       ->  at most 5 hours out
        "You've hit your weekly limit", weekly reset in 3 days     ->  that weekly reset
        "You've hit your weekly limit · resets Dec 1, ..." on Dec 5 ->  the weekly reset, else one hour out
        "You've hit your monthly spend limit", weekly reset in 3 days  ->  that weekly reset
        "You're out of usage credits", no reading                  ->  24 hours out
        "Claude AI usage limit reached|9999999999"                  ->  7 days out
        a limit the reading cannot place                           ->  the soonest known reset, or one hour out

    The reset the message names comes first, when it is after *now*. A
    clock reset names only its minute, so the mark holds to a reset of the
    reading inside that minute, else to the reading's reset of the window
    the message names when that falls on the same minute of the next day,
    else to the end of that minute, ``RESET_CLOCK_PRECISION`` after it; a
    Unix reset holds to that second. A named reset at most
    ``RESET_CLOCK_SKEW`` behind *now* has just passed, as a host clock that
    runs ahead sees it, so the mark holds one ``RESET_CLOCK_PRECISION``.
    Without one, the reset of the window the message names comes from the
    reading. A credit or spend limit names no window, so it holds until the
    reading's weekly reset, or 24 hours when the reading knows none, and the
    account is not retried at each session reset. Any other limit holds until
    the soonest reset the reading knows, or one hour when it knows none. A
    limit in the session or weekly window never holds the account past the
    longest that window takes to reset, ``ALL_WINDOW_SPANS``, and no limit
    holds it past ``MAX_SPENT_DURATION``.

    Args:
        limit_message: The line that reported the usage limit.
        reading: The account's reading when it was chosen.
        now: The time the run hit the limit.

    Returns:
        The time the spent mark ends, after *now* and at most
        ``MAX_SPENT_DURATION`` later.
    """
    kind = _limit_kind(limit_message)
    meters = reading.meters
    message_reset = _message_reset_end(limit_message, now, meters, kind)
    window_span = ALL_WINDOW_SPANS.get(kind, MAX_SPENT_DURATION)
    if message_reset is not None and now - RESET_CLOCK_SKEW < message_reset <= now:
        return now + RESET_CLOCK_PRECISION
    if kind == CREDIT_LIMIT_KIND:
        weekly_reset = meters.weekly_resets_at if meters is not None else None
        all_candidates = (message_reset, weekly_reset, now + CREDIT_LIMIT_SPENT_DURATION)
    else:
        soonest_reset = _soonest_reset(meters) if meters is not None else None
        all_candidates = (message_reset, _window_reset(meters, kind), soonest_reset, now + UNKNOWN_RESET_SPENT_DURATION)
    until = next(each_reset for each_reset in all_candidates if each_reset is not None and each_reset > now)
    return min(until, now + window_span, now + MAX_SPENT_DURATION)


def _rank_key(reading: Reading) -> tuple[bool, int, bool, float]:
    room = reading.meters.tightest_percent_left if reading.meters else None
    priority = reading.account.priority
    is_pro_plan_account = is_pro_plan(reading.meters)
    return (priority is None, priority or 0, not is_pro_plan_account, -(room if room is not None else -1.0))


def _claude_has_room(reading: Reading) -> bool:
    meters = reading.meters
    return (
        meters is not None
        and meters.tightest_percent_left is not None
        and not any(_claude_blocking_flags(meters, reading.account.is_main))
    )


def _choose_claude(all_available: Sequence[Reading], preferred_command: str | None) -> Decision | None:
    for each_reading in all_available:
        if each_reading.is_cloud_session_account:
            return Decision("run", each_reading.account, None, CLOUD_SESSION_RUN_REASON, TIER_NORMAL)
    all_with_room = [each_reading for each_reading in all_available if _claude_has_room(each_reading)]
    for each_reading in all_with_room:
        is_bound = preferred_command in (each_reading.account.command, each_reading.account.name)
        if preferred_command is not None and is_bound:
            return Decision("run", each_reading.account, None, "resume affinity", TIER_NORMAL)
    chosen = min(all_with_room, key=_rank_key, default=None)
    if chosen is None:
        return None
    room_text = f"{chosen.account.name} has {chosen.meters.tightest_percent_left:g}% left"
    if chosen.account.priority is not None:
        room_text = f"{room_text}; priority {chosen.account.priority + 1} in the account order"
    return Decision("run", chosen.account, None, room_text, TIER_NORMAL)


@dataclass(frozen=True)
class _RetryTime:
    at: datetime
    is_known_reset: bool


def _unreadable_text(reading: Reading) -> str:
    if reading.unread_reason is None:
        return reading.account.name
    return f"{reading.account.name} ({reading.unread_reason})"


def _refusal_text(reading: Reading) -> str | None:
    if reading.account.product is not Product.CODEX:
        return None
    return refusal_text(reading.account.name, reading.meters)


def _room_text(reading: Reading, is_spent: bool) -> str:
    if is_spent or reading.meters is None:
        return f"{reading.account.name} spent"
    refusal = _refusal_text(reading)
    if refusal is not None:
        return refusal
    percent_left = reading.meters.tightest_percent_left
    if percent_left is None:
        return f"{reading.account.name} percent left unread"
    return f"{reading.account.name} {percent_left:g}% left"


def _wait_reason(
    all_room_texts: Sequence[str], all_unreadable_names: Sequence[str], is_every_account_unreadable: bool, soonest: _RetryTime
) -> str:
    next_event = "reset" if soonest.is_known_reset else "check"
    next_text = f"next {next_event} at {utc_time_text(soonest.at)}"
    room_text = f" ({', '.join(all_room_texts)})" if all_room_texts else ""
    if not all_unreadable_names:
        return f"no account has room{room_text}; {next_text}"
    unreadable_text = ", ".join(all_unreadable_names)
    if is_every_account_unreadable:
        return f"no account meter could be read ({unreadable_text}); {next_text}"
    return f"no readable account has room{room_text}; meter unreadable for {unreadable_text}; {next_text}"


def _wait_decision(
    all_readings: Sequence[Reading], now: datetime, all_spent_accounts: frozenset[Account], all_spent_resets: Mapping[Account, datetime]
) -> Decision:
    next_check = _RetryTime(now + timedelta(hours=1), is_known_reset=False)
    all_retry_times = []
    for each_reading in all_readings:
        if _refusal_text(each_reading) is not None:
            continue
        is_spent = each_reading.account in all_spent_accounts
        spent_reset = all_spent_resets.get(each_reading.account) if is_spent else None
        known_reset = spent_reset or _account_reset(each_reading, is_spent)
        chosen_reset = known_reset or each_reading.retry_at
        if chosen_reset is not None and chosen_reset > now:
            all_retry_times.append(_RetryTime(chosen_reset, is_known_reset=known_reset is not None))
        else:
            all_retry_times.append(next_check)
    soonest = min(all_retry_times, key=lambda each_retry_time: each_retry_time.at, default=next_check)
    all_unreadable_names = [
        _unreadable_text(each_reading)
        for each_reading in all_readings
        if each_reading.meters is None and each_reading.account not in all_spent_accounts
    ]
    all_room_texts = [
        _room_text(each_reading, each_reading.account in all_spent_accounts)
        for each_reading in all_readings
        if each_reading.meters is not None or each_reading.account in all_spent_accounts
    ]
    is_every_account_unreadable = len(all_unreadable_names) == len(all_readings)
    reason = _wait_reason(all_room_texts, all_unreadable_names, is_every_account_unreadable, soonest)
    wait_cause = WAIT_CAUSE_METER_UNREAD if all_unreadable_names else WAIT_CAUSE_NO_ROOM
    return Decision("wait", None, soonest.at, reason, "wait", wait_cause, unread_account_names(all_readings, all_spent_accounts))


def unread_account_names(all_readings: Sequence[Reading], all_spent_accounts: frozenset[Account]) -> tuple[str, ...]:
    """Name, in roster order, each account whose meter went unread and that no spent mark holds.

    Args:
        all_readings: The readings a choice was made from.
        all_spent_accounts: Accounts a saved mark holds, or that spent an attempt in this run.

    Returns:
        The names of the unread accounts that could still run once read.
    """
    return tuple(
        each_reading.account.name
        for each_reading in all_readings
        if each_reading.meters is None and each_reading.account not in all_spent_accounts
    )
