"""Named constants for the Codex accounts a runner job picks between.

Each account signs in under its own Codex home. The picker reads every
account's rate-limit windows through ``codex app-server`` and names the account
a job runs on. Codex accounts carry no priority, so the picker ranks Pro plan
accounts first, then the accounts with the most room, and roster order breaks
only an exact tie.
"""

from __future__ import annotations

import re

from dev_env_scripts_constants.claude_account_constants import LauncherProgram

ALL_CODEX_ACCOUNT_NAMES: tuple[str, ...] = ("codex-1", "codex-2", "codex-3", "codex-4")
"""Fallback Codex accounts for ``sync`` when no list names an account.

``choose`` and ``check`` fall back to them only when ``CODEX_ACCOUNT_PROFILES`` holds
only separators and no saved list names an account.
"""

CODEX_ACCOUNT_PROFILES_ENVIRONMENT_VARIABLE: str = "CODEX_ACCOUNT_PROFILES"
"""Environment variable naming the account list, comma-separated, over the saved file."""

CODEX_ACCOUNT_LAUNCHERS_FILE_NAME: str = "account-launchers.json"
"""File under the profiles root that holds the saved account list as a JSON list."""

CODEX_ACCOUNT_NAME_SEPARATOR: str = ","
"""Separator between account names in the roster environment variable."""

SETUP_PROMPT_TEXT: str = "Name for this Codex account launcher (blank to finish): "
"""Prompt the setup command shows for each account name."""

SETUP_SAVED_NAMES_TEMPLATE: str = "Saved Codex account launchers: {names}"
"""Line the setup command prints first, naming the saved roster."""

SETUP_NO_SAVED_NAMES_TEXT: str = "none"
"""Saved-roster text when no account launcher is saved."""

SETUP_NAMES_SEPARATOR: str = ", "
"""Separator between names on the setup command's saved-roster line."""

INVALID_ACCOUNT_ROSTER_TEMPLATE: str = "{source} names {name!r}: {reason}"
"""Error when the roster environment variable or file names an invalid account."""

ROSTER_NOT_A_LIST_TEMPLATE: str = "{source} must hold a JSON list of account names"
"""Error when the roster JSON is anything other than a list of names."""

SAVE_ENVIRONMENT_ROSTER_FAILED_TEMPLATE: str = (
    "warning: cannot save the CODEX_ACCOUNT_PROFILES roster to {path}: {error}"
)
"""Warning when the environment roster cannot be copied into the saved file."""

ROSTER_REPLACE_ATTEMPTS: int = 5
"""Tries at replacing the saved roster while a Windows reader holds it open."""

ROSTER_REPLACE_RETRY_SECONDS: float = 0.05
"""Pause between tries at replacing the saved roster."""

SETUP_OVERRIDDEN_BY_ENVIRONMENT_TEMPLATE: str = (
    "warning: CODEX_ACCOUNT_PROFILES names {names}; the next broker, sync or install run"
    " saves that list over this setup list"
)
"""Warning when setup saves a list that the environment roster will replace."""

ROSTER_JSON_INDENT: int = 2
"""Indent of the saved roster JSON, one name per line."""

COMMAND_SETUP: str = "setup"
"""Command that asks for the roster, saves it, and installs every launcher."""

COMMAND_INSTALL: str = "install"
"""Command that installs every saved roster account without asking."""

UNKNOWN_ACCOUNT_TEMPLATE: str = "unknown Codex account {name!r}; known: {known}"
"""Error when ``check`` names an account outside the roster."""

JSON_INSTALLED_KEY: str = "installed"
"""Setup JSON key holding the install report for every roster account."""

JSON_RETIRED_KEY: str = "retired"
"""Setup JSON key holding each dropped account and where its launcher moved."""

CODEX_PROFILES_ROOT_DIRECTORY_NAME: str = ".codex-profiles"
"""Directory under the user home that holds one Codex home per account."""

CODEX_PROFILES_ROOT_ENVIRONMENT_VARIABLE: str = "CODEX_PROFILES_ROOT"
"""Environment variable that relocates the Codex profiles root."""

MAIN_CODEX_HOME_DIRECTORY_NAME: str = ".codex"
"""Directory under the user home that holds the shared Codex setup."""

NO_ROSTER_ACCOUNT_NAME: str = "default"
"""Account name the broker gives the shared Codex home when no roster is configured."""

CODEX_HOME_ENVIRONMENT_VARIABLE: str = "CODEX_HOME"
"""Environment variable that points Codex at one account's home."""

CODEX_AUTH_FILE_NAME: str = "auth.json"
"""File in a Codex home that holds that account's sign-in."""

ALL_SHARED_CODEX_HOME_NAMES: frozenset[str] = frozenset(
    {
        "AGENTS.md",
        "agents",
        "config.toml",
        "hooks",
        "hooks.json",
        "plugins",
        "prompts",
        "rules",
        "skills",
    }
)
"""Codex home entries every account shares. Every other entry stays per account."""

NORMAL_TIER_MINIMUM_PERCENT_LEFT: float = 10.0
"""An account runs a job at its normal model only above this percent left."""

LUNA_TIER_STOP_PERCENT_LEFT: float = 1.0
"""A Luna fallback job stops once its account is at or below this percent left."""

CODEX_WEEKLY_FLOOR_DISABLED_ENVIRONMENT_VARIABLE: str = "CODEX_WEEKLY_FLOOR_DISABLED"
"""Environment variable that, when truthy, lifts the Luna stop for the weekly window."""

ALL_CODEX_WEEKLY_FLOOR_DISABLED_TRUTHY_VALUES: frozenset[str] = frozenset({"1", "true", "yes", "on"})
"""Case-insensitive settings of the weekly-floor variable that turn the switch on."""

LUNA_TIER_SHORT_WINDOW_MINIMUM_PERCENT_LEFT: float = 20.0
"""An account with a window shorter than a week runs Luna only with this much of it left."""

ALL_PRO_PLAN_TYPES: frozenset[str] = frozenset({"pro", "prolite", "promax"})
"""Plan types of a personal Codex Pro subscription. The broker tries these accounts first."""

PRO_PLAN_STOP_PERCENT_LEFT: float = 0.0
"""A Pro plan account without credits stops only once one of its windows has no room left."""

ALL_OTHER_PAID_PLAN_TYPES: frozenset[str] = frozenset({"team", "plus", "business", "enterprise", "edu"})
"""Plan types of a paid Codex account that is not on a Pro plan."""

ALL_PAID_PLAN_TYPES: frozenset[str] = ALL_PRO_PLAN_TYPES | ALL_OTHER_PAID_PLAN_TYPES
"""Every plan type the broker may choose, in lowercase. A plan outside this set is never chosen, whatever its room or credits. That covers a free, missing, blank or ``unknown`` plan and any name the broker does not list."""

ALL_FREE_PLAN_TYPES: frozenset[str] = frozenset({"free"})
"""Plan types of a free Codex account. The broker never chooses one, and a wait reason names the free plan apart from an unlisted one."""

CREDITS_KEY: str = "credits"
"""Key under ``rateLimits`` that holds the account's credits."""

HAS_CREDITS_KEY: str = "hasCredits"
"""Key under ``credits`` that is true while the account holds credits."""

UNLIMITED_CREDITS_KEY: str = "unlimited"
"""Key under ``credits`` that is true while the account's credits have no cap."""

CREDIT_BALANCE_KEY: str = "balance"
"""Key under ``credits`` that holds the credit balance, usually as a decimal string."""

FREE_PLAN_REASON_TEMPLATE: str = "{name} is on a free plan and is never chosen"
"""Wait-reason text for an account the broker skips because it is on a free plan."""

UNKNOWN_PLAN_REASON_TEMPLATE: str = "{name} reports no known plan and is never chosen"
"""Wait-reason text for an account the broker skips because its plan is missing, blank, unknown or not a listed paid plan."""

CREDITS_REASON_TEMPLATE: str = "{name} has {percent:g}% left and credits"
"""Run-reason text for an account that runs on credits while its plan windows are at or under the bar."""

NAMED_HOME_REASON_TEMPLATE: str = "{name} is the named home and runs whatever room it has left"
"""Run-reason text for a named home on a paid plan that no tier would otherwise allow, so it runs on the lowest tier."""

WEEKLY_WINDOW_MINUTES: int = 10080
"""Length of the weekly window. Any shorter window is a short window, such as 5 hours."""

FULL_PERCENT: float = 100.0
"""Percent scale ceiling, so percent left is this minus percent used."""

TIER_NORMAL: str = "normal"
"""Picker answer: run the job at its normal model on the named account."""

TIER_LUNA: str = "luna"
"""Picker answer: every account is at or under the bar, so Luna runs the job."""

TIER_WAIT: str = "wait"
"""Picker answer: no account has room, so the job waits."""

ALL_TIERS_BEST_FIRST: tuple[str, ...] = (TIER_NORMAL, TIER_LUNA)
"""Tiers a Codex choice can run on, best first. A caller that requires one tier accepts the ones before it too."""

REQUIRE_TIER_ARGUMENT: str = "--require-tier"
"""Broker argument that names the tier a Codex choice must reach, or the broker waits."""

HOME_CODEX_ONLY_MESSAGE: str = "--home applies to the codex product only"
"""Error text when ``--home`` names a home for the Claude product."""

HOME_WITH_SPENT_MESSAGE: str = "--home cannot be used with --spent"
"""Error text when one command judges a single home and also marks accounts spent."""

ALL_CODEX_BINARY_CANDIDATE_RELATIVE_PARTS: tuple[tuple[str, ...], ...] = (
    ("AppData", "Local", "Programs", "OpenAI", "Codex", "bin", "codex.exe"),
)
"""Install paths under the user home tried when ``codex`` is not on PATH."""

CODEX_BINARY_NAME: str = "codex"
"""Codex command name looked up on PATH."""

CODEX_LAUNCHER_PROGRAM: LauncherProgram = LauncherProgram(
    program=CODEX_BINARY_NAME,
    environment_variable=CODEX_HOME_ENVIRONMENT_VARIABLE,
    file_name_template="codex-{profile_name}.cmd",
)
"""Launcher that runs Codex with ``CODEX_HOME`` set to the account's home."""

ALL_APP_SERVER_ARGUMENTS: tuple[str, ...] = (
    "app-server",
    "--listen",
    "stdio://",
    "--disable",
    "plugins",
)
"""Arguments that start Codex as a JSON-RPC server on standard input and output."""

APP_SERVER_TIMEOUT_SECONDS: float = 30.0
"""Longest wait for the rate-limit reply before the read counts as failed."""

READER_JOIN_TIMEOUT_SECONDS: float = 2.0
"""Longest wait for the output reader to finish after the server stops."""

PROCESS_WAIT_TIMEOUT_SECONDS: float = 5.0
"""Seconds the server gets to exit once its input closes, and again after its process tree is stopped."""

JSONRPC_VERSION: str = "2.0"
"""JSON-RPC protocol version on every message."""

INITIALIZE_REQUEST_ID: int = 1
"""Request id of the initialize handshake."""

RATE_LIMITS_REQUEST_ID: int = 2
"""Request id of the rate-limit read."""

METHOD_INITIALIZE: str = "initialize"
"""JSON-RPC method that opens the session."""

METHOD_INITIALIZED: str = "initialized"
"""JSON-RPC notification that confirms the session opened."""

METHOD_RATE_LIMITS_READ: str = "account/rateLimits/read"
ERROR_MESSAGE_KEY: str = "message"
USAGE_READ_STATUS_PATTERN = re.compile(r"/wham/usage failed: (?P<status>[1-5]\d{2})\b")
"""The usage endpoint's HTTP status in a failed ``account/rateLimits/read`` error message, as codex-cli 0.177 words it."""
"""JSON-RPC method that returns the account's rate-limit windows."""

CLIENT_NAME: str = "codex-account-choice"
"""Client name the handshake reports."""

CLIENT_VERSION: str = "1.0.0"
"""Client version the handshake reports."""

ALL_WINDOW_KEYS: tuple[str, ...] = ("primary", "secondary")
"""Keys under ``rateLimits`` that each hold one usage window."""

EXIT_CODE_ROOM: int = 0
"""Check answer: the account is above the floor."""

EXIT_CODE_NO_ROOM: int = 3
"""Check answer: the account is at or below the floor, or its meter is unread."""

UNREAD_NOT_SIGNED_IN: str = "not signed in"
"""Unread reason when the account's Codex home holds no sign-in."""

TEXT_ENCODING: str = "utf-8"
"""Encoding for the server pipes and the JSON reports."""
