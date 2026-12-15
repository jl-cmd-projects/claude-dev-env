"""Named constants for the broker's pooled Codex selection.

The ``pool`` verbs choose among every eligible Codex account, included
allowance first, and hold a reservation per job so concurrent jobs never take
the same room. Their files live in one pool state directory.
"""

from __future__ import annotations

POOL_ACTION: str = "pool"
"""First command-line token that routes ``account_broker.py`` to the pool verbs."""

POOL_JOB_VERB: str = "job"
"""Pool verb handed whole to ``codex_pool_jobs.py``."""

POOL_JOBS_MODULE_NAME: str = "codex_pool_jobs"
"""Module that owns the pooled job states and their ``main``."""

POOL_JOBS_MISSING_MESSAGE: str = (
    "pool job needs codex_pool_jobs.py beside account_broker.py"
)
"""Configuration error when the job-state module is not installed."""

PRODUCT_ARGUMENT: str = "--product"
"""The product option every broker verb takes."""

CODEX_PRODUCT: str = "codex"
"""The only product the pool verbs serve."""

POOL_STATE_DIRECTORY_ENVIRONMENT_VARIABLE: str = "CODEX_POOL_STATE_DIR"
"""Environment variable naming the pool state directory over the broker's state directory."""

RESERVATIONS_FILE_NAME: str = "codex-reservations.json"
"""Ledger of live reservations and per-account pool marks, in the pool state directory."""

SELECTIONS_FILE_NAME: str = "codex-pool-selections.jsonl"
"""Append-only record of every selection and release, one JSON object per line."""

LEDGER_LOCK_SUFFIX: str = ".lock"
"""Suffix of the sibling lock file that guards the ledger and the selection record."""

LEDGER_TEMP_PREFIX: str = "codex-reservations-"
"""Prefix of the staged ledger file that ``os.replace`` moves over the ledger."""

LEDGER_TEMP_SUFFIX: str = ".tmp"
"""Suffix of the staged ledger file."""

LEDGER_SWAP_ATTEMPTS: int = 400
"""Compare-and-swap attempts one pool verb makes before it gives up with a configuration error."""

LEDGER_BUSY_MESSAGE: str = "the Codex reservation ledger kept changing; try again"
"""Configuration error when every compare-and-swap attempt lost to another writer."""

TEXT_ENCODING: str = "utf-8"
"""Encoding of the ledger and the selection record."""

JSON_READ_ENCODING: str = "utf-8-sig"
"""Encoding the ledger is read with, so a byte order mark from an editor is accepted."""

RESERVATION_TTL_SECONDS: int = 900
"""Seconds a reservation lives after its start or its latest heartbeat."""

RESERVATION_ID_PREFIX: str = "res-"
"""Prefix of every reservation id."""

METER_MAX_AGE_SECONDS: int = 900
"""Oldest meter reading a selection still trusts; an older one leaves its account out."""

METER_UNREAD_RETRY_SECONDS: int = 60
"""Seconds until a selection that read no meter is worth repeating."""

COST_SAMPLE_LIMIT: int = 20
"""Cost samples kept per account and workload; the oldest drops first."""

COST_SAMPLE_MINIMUM: int = 5
"""Cost samples an account needs for a workload before the broker estimates that workload's cost from them."""

SIGNED_OUT_HOLD_SECONDS: int = 3600
"""Seconds an ``auth_expired`` release keeps its account out of selection."""

CAPABILITY_HOLD_SECONDS: int = 86400
"""Seconds a ``missing_capability`` release keeps its account out of jobs that need the capability."""

DEFAULT_SPENT_HOLD_SECONDS: int = 3600
"""Seconds an ``exhausted`` release with no reset and no meter reset holds its account."""

MAX_SPENT_HOLD_SECONDS: int = 7 * 86400
"""Longest hold an ``exhausted`` release may set."""

DEFAULT_THROTTLE_SECONDS: int = 300
"""Seconds a ``throttled`` release with no retry time holds its account."""

MAX_THROTTLE_HOLD_SECONDS: int = 86400
"""Longest hold a ``throttled`` release may set."""

OWNER_GRACE_SECONDS: int = 3600
"""Longest time past its expiry a reservation stays live while its owner process still runs."""

WINDOWS_FILETIME_TICKS_PER_SECOND: int = 10_000_000
"""Windows process times count 100-nanosecond ticks."""

PROC_STAT_PATH_TEMPLATE: str = "/proc/{process_id}/stat"
"""Linux file that holds a process's start time."""

PROC_STAT_START_TIME_FIELD: int = 19
"""Index of the start time in ``/proc/<pid>/stat`` after the closing parenthesis of the command name."""

MINIMUM_HOURS_TO_RESET: float = 0.05
"""Smallest hours-to-reset a score divides by, so a window resetting now does not divide by zero."""

SESSION_WINDOW_HOURS: float = 5.0
"""Length of the short usage window, used when a meter gives no reset time."""

WEEKLY_WINDOW_HOURS: float = 168.0
"""Length of the weekly usage window, used when a meter gives no reset time."""

SECONDS_PER_HOUR: int = 3600
"""Seconds in one hour."""

SECONDS_PER_MINUTE: int = 60
"""Seconds in one minute."""

ACTION_RUN: str = "run"
"""Decision action when the job may start on the named account."""

ACTION_WAIT: str = "wait"
"""Decision action when no account can take the job now."""

FUNDING_INCLUDED: str = "included"
"""Funding when the job runs on a subscription's included allowance."""

FUNDING_CREDITS: str = "credits"
"""Funding when every eligible included allowance is exhausted and the job runs on paid credits."""

WAIT_CAUSE_NO_ROOM: str = "no_room"
"""Wait cause when every readable eligible account is out of included room and credits."""

WAIT_CAUSE_METER_UNREAD: str = "meter_unread"
"""Wait cause when no eligible account has a recent readable meter."""

WAIT_CAUSE_RESERVED: str = "reserved"
"""Wait cause when live reservations hold the room that is left."""

WAIT_CAUSE_THROTTLED: str = "throttled"
"""Wait cause when every account with room is throttled until a retry time."""

WAIT_CAUSE_NO_USABLE_ACCOUNT: str = "no_usable_account"
"""Wait cause when no eligible account can ever run the job: signed out, lacking a capability, or on a refused plan."""

OUTCOME_COMPLETED: str = "completed"
"""Release outcome for a job that finished."""

OUTCOME_FAILED: str = "failed"
"""Release outcome for a job that failed for a reason that says nothing about the account."""

OUTCOME_EXHAUSTED: str = "exhausted"
"""Release outcome for a confirmed usage limit; the only outcome that writes a spent mark."""

OUTCOME_AUTH_EXPIRED: str = "auth_expired"
"""Release outcome for an account whose sign-in expired."""

OUTCOME_THROTTLED: str = "throttled"
"""Release outcome for a temporary rate limit."""

OUTCOME_MISSING_CAPABILITY: str = "missing_capability"
"""Release outcome for an account that lacks a model or tool the job needs."""

ALL_OUTCOMES_THAT_REFRESH_METERS: frozenset[str] = frozenset(
    {OUTCOME_COMPLETED, OUTCOME_FAILED, OUTCOME_EXHAUSTED}
)
"""Release outcomes after which the broker reads the account's meter again."""

ALL_OUTCOMES_WITH_TIME: frozenset[str] = frozenset(
    {OUTCOME_EXHAUSTED, OUTCOME_THROTTLED}
)
"""Release outcomes that may carry a UNIX time after a colon."""

ALL_OUTCOMES_WITHOUT_DETAIL: frozenset[str] = frozenset(
    {OUTCOME_COMPLETED, OUTCOME_FAILED, OUTCOME_AUTH_EXPIRED}
)
"""Release outcomes that take nothing after their name."""

OUTCOME_SEPARATOR: str = ":"
"""Separator between an outcome and its time or capability, and between an excluded name and its reason."""

ELIGIBLE_SEPARATOR: str = ","
"""Separator between names in ``--eligible``."""

CAPABILITY_MISSING: str = "missing"
"""Value the capability map holds for a capability an account lacks."""

SPENT_CAUSE_EXHAUSTED: str = "exhausted"
"""Cause a spent mark records for a confirmed usage limit."""

UNREAD_STALE_TEMPLATE: str = "meter reading is {age_minutes:.0f} minutes old"
"""Unread reason for an account whose newest good reading is older than ``METER_MAX_AGE_SECONDS``."""

EMPTY_ELIGIBLE_MESSAGE: str = "--eligible names no account"
"""Refusal for an ``--eligible`` list with no name in it."""

UNKNOWN_ELIGIBLE_TEMPLATE: str = "eligible account {name} has no home under {root}"
"""Configuration error for an ``--eligible`` name with no Codex home."""

UNKNOWN_RESERVATION_TEMPLATE: str = "no live reservation {reservation_id}"
"""Configuration error for a heartbeat or release of a reservation the ledger does not hold."""

INVALID_OUTCOME_TEMPLATE: str = "release outcome {outcome!r} is not one the pool knows"
"""Configuration error for an unknown or malformed release outcome."""

INVALID_EXCLUDE_TEMPLATE: str = "exclusion {exclude!r} needs NAME:REASON"
"""Configuration error for a malformed ``--exclude``."""

INVALID_ESTIMATE_TEMPLATE: str = "--estimate {estimate} must be a finite percent of 0 or more"
"""Configuration error for a negative, NaN or infinite ``--estimate``."""

RELEASE_COUNT_KEY: str = "releases"
"""Pool mark that counts an account's releases, so a selection can tell its meter read went stale."""

RUN_REASON_TEMPLATE: str = (
    "{name} has {room:g}% left, {rate:.1f}% per hour until its window resets"
)
"""Reason for a run on included allowance."""

CREDITS_REASON_TEMPLATE: str = (
    "every eligible included allowance is exhausted; {name} holds paid credits"
)
"""Reason for a run on paid credits."""

NO_ROOM_REASON_TEMPLATE: str = "no eligible account has room; next reset at {reset}"
"""Reason for a wait on exhausted allowances."""

RESERVED_REASON_TEMPLATE: str = (
    "live reservations hold the room that is left; next release due by {retry}"
)
"""Reason for a wait on reserved room."""

THROTTLED_REASON_TEMPLATE: str = (
    "every account with room is throttled; retry at {retry}"
)
"""Reason for a wait on throttled accounts."""

METER_UNREAD_REASON: str = "no eligible account has a recent readable meter"
"""Reason for a wait on unread meters."""

NO_USABLE_REASON: str = "no eligible account can run this job: signed out, missing a required capability, or on a refused plan"
"""Reason for a decision with no usable account."""

UNKNOWN_TIME_TEXT: str = "unknown"
"""Time text in a reason when no time is known."""

STATUS_INCLUDED: str = "included"
"""Assessment status: the account has included room for this job now."""

STATUS_NO_ROOM: str = "no_room"
"""Assessment status: the account is spent or out of included room until a reset."""

STATUS_RESERVED: str = "reserved"
"""Assessment status: live reservations hold the account's room."""

STATUS_THROTTLED: str = "throttled"
"""Assessment status: the account is throttled until a retry time."""

STATUS_UNREAD: str = "unread"
"""Assessment status: the account has no recent readable meter."""

STATUS_UNUSABLE: str = "unusable"
"""Assessment status: the account cannot run this job: signed out, lacking a capability, or on a refused plan."""

SESSION_PERCENT_KEY: str = "session_percent_left"
"""Key of the short-window percent left in a reservation's starting meter and in a selection record."""

WEEKLY_PERCENT_KEY: str = "weekly_percent_left"
"""Key of the weekly percent left in a reservation's starting meter and in a selection record."""

RESERVATION_ID_BYTES: int = 8
"""Random bytes in a reservation id, written as hexadecimal after the prefix."""

LEDGER_JSON_INDENT: int = 2
"""Indent of the saved ledger document."""

PRODUCT_OPTION_TOKEN_COUNT: int = 2
"""Tokens in the ``--product codex`` pair a ``pool job`` call may carry."""

VERB_SELECT: str = "select"
"""Pool verb that chooses an account and holds a reservation."""

VERB_HEARTBEAT: str = "heartbeat"
"""Pool verb that extends a live reservation."""

VERB_RELEASE: str = "release"
"""Pool verb that ends a reservation with the job's outcome."""

VERB_STATUS: str = "status"
"""Pool verb that prints accounts, live reservations and pool marks."""

WINDOWS_QUERY_LIMITED_INFORMATION: int = 0x1000
"""Windows process access right that reads a process's exit code."""

WINDOWS_STILL_ACTIVE: int = 259
"""Exit code Windows reports for a process that still runs."""

WINDOWS_SNAPSHOT_PROCESSES: int = 0x2
"""``CreateToolhelp32Snapshot`` flag that lists every process."""

WINDOWS_PATH_CHARACTERS: int = 32768
"""Longest path, in characters, that a Windows process image name can have."""

WINDOWS_EXECUTABLE_NAME_CHARACTERS: int = 260
"""Length of the image name field in a Windows process snapshot entry."""

