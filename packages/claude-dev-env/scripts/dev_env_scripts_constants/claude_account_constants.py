"""Named constants for the second Claude account: its profile, launcher, and picker.

The profile sync links the main Claude home into a second account's profile
directory. The launcher points Claude at that profile. The picker reads both
accounts' usage meters and names the account a job runs on, protecting the
main account so its owner never runs out.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PureWindowsPath

from dev_env_scripts_constants.shared_tree_constants import CLAUDE_CONFIG_DIR_ENV_VAR

MAIN_CLAUDE_HOME_DIRECTORY_NAME: str = ".claude"
"""Directory under the user home that holds the main account's Claude home."""

PROFILES_ROOT_DIRECTORY_NAME: str = ".claude-profiles"
"""Directory under the user home that holds named Claude profiles."""

PROFILES_ROOT_ENVIRONMENT_VARIABLE: str = "LLM_SETTINGS_PROFILES_ROOT"
"""Environment variable that relocates the profiles root."""

SECOND_ACCOUNT_PROFILE_NAME: str = "ev"
"""Profile directory name the second account signs in under."""

EXTRA_PROFILES_FILE_NAME: str = "extra-profiles.json"
"""Local main-home file listing extra profile names in selection order."""

CLAUDE_ACCOUNT_ORDER_FILE_NAME: str = "claude-account-order.json"
"""Optional main-home file listing Claude accounts in pick priority, first choice first."""

PROFILE_NAME_PATTERN: str = r"[A-Za-z0-9][A-Za-z0-9_-]*"
"""Allowed profile names for directories and command launchers."""

ALL_WINDOWS_RESERVED_PROFILE_NAMES: frozenset[str] = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"com{number}" for number in range(1, 10)}
    | {f"lpt{number}" for number in range(1, 10)}
)
"""Windows device names that cannot be used as profile directories."""

ALL_LAUNCHER_DIRECTORY_RELATIVE_PARTS: tuple[str, ...] = (".local", "bin")
"""Path parts under the user home of the directory on PATH that holds the launcher."""

CLAUDE_BINARY_NAME: str = "claude"
"""Claude command name looked up on PATH."""

LAUNCHER_BODY_TEMPLATE: str = (
    "@echo off\r\n"
    "setlocal\r\n"
    'set "{environment_variable}={profile_home}"\r\n'
    "call {program} %*\r\n"
    "exit /b %ERRORLEVEL%\r\n"
)
"""Launcher body: point a program at the profile home and pass every argument through.

The program resolves to npm's ``<program>.cmd``, whose last line runs ``endLocal``
and a ``goto`` to a missing label. Chained into without ``call``, that line ends
this launcher's ``setlocal`` too, and the program starts without the variable.
"""


@dataclass(frozen=True)
class LauncherProgram:
    """The program a profile launcher runs and the variable naming its home."""

    program: str
    environment_variable: str
    file_name_template: str


CLAUDE_LAUNCHER_PROGRAM: LauncherProgram = LauncherProgram(
    program=CLAUDE_BINARY_NAME,
    environment_variable=CLAUDE_CONFIG_DIR_ENV_VAR,
    file_name_template="claude-{profile_name}.cmd",
)
"""Launcher that runs Claude with ``CLAUDE_CONFIG_DIR`` set to the profile home."""

ALL_DEACTIVATED_PROFILE_NAMES: tuple[str, ...] = ("org-jon", "org-mel")
"""Lowercase profile names of deactivated Claude accounts the broker never picks.

The package owner's retired accounts. The list ships in the package, so every
install drops them from the roster even where a local ``extra-profiles.json``
or ``claude-chain.json`` still names them.
"""

ALL_DEACTIVATED_ACCOUNT_NAMES: frozenset[str] = frozenset(
    each_name.casefold()
    for each_profile_name in ALL_DEACTIVATED_PROFILE_NAMES
    for each_name in (
        each_profile_name,
        PureWindowsPath(CLAUDE_LAUNCHER_PROGRAM.file_name_template.format(profile_name=each_profile_name)).stem,
    )
)
"""Every name a deactivated account answers to: its profile name and its launcher name."""

LAUNCHER_REPLACED_SUFFIX: str = ".replaced-"
"""Suffix, before the run time, of an older launcher the sync moved aside."""

ALL_WINDOWS_JUNCTION_COMMAND_PREFIX: tuple[str, ...] = ("cmd", "/c", "mklink", "/J")
"""Command that links a directory as a junction on Windows, before link and target."""

CREDENTIALS_FILE_NAME: str = ".credentials.json"
"""File in a Claude home that holds that account's sign-in."""

ALL_ACCOUNT_LOCAL_NAMES: frozenset[str] = frozenset(
    {
        ".credentials.json",
        "projects",
        "sessions",
        "session-env",
        "shell-snapshots",
        "todos",
        "statsig",
        "file-history",
        "history.jsonl",
        "ide",
        "debug",
        "telemetry",
        "logs",
        "tasks",
        "plans",
        "backups",
        "cache",
        "paste-cache",
        "stats-cache.json",
        EXTRA_PROFILES_FILE_NAME,
    }
)
"""Top-level Claude home entries that belong to one account and are never linked."""

ALL_ACCOUNT_LOCAL_NAME_PREFIXES: tuple[str, ...] = (".claude.json", ".credentials.json")
"""Name prefixes of per-account state files, covering the global config and its backups."""

REPLACED_DIRECTORY_NAME: str = ".replaced"
"""Profile subdirectory that holds entries the sync moved aside, one folder per run."""

REPLACED_STAMP_FORMAT: str = "%Y%m%dT%H%M%SZ"
"""UTC time format naming each run's folder under the replaced directory."""

WINDOWS_EXTENDED_PATH_PREFIX: str = "\\\\?\\"
"""Prefix Windows puts on a junction target that the link comparison strips."""

WINDOWS_OS_NAME: str = "nt"
"""Value of ``os.name`` on Windows, where directories link as junctions."""

TEXT_ENCODING: str = "utf-8"
"""Encoding for the launcher file and the JSON reports."""

MAIN_WEEKLY_USED_CEILING_PERCENT: float = 99.0
"""Main takes jobs only while its weekly use is under this percent."""

MAIN_SESSION_USED_CEILING_PERCENT: float = 95.0
"""Main takes jobs only while its 5-hour use is under this percent."""

SECOND_WEEKLY_USED_CEILING_PERCENT: float = 99.0
"""The second account takes jobs while its weekly use is under this percent."""

SECOND_SESSION_USED_CEILING_PERCENT: float = 95.0
"""The second account takes jobs while its 5-hour use is under this percent."""

FULL_PERCENT: float = 100.0
"""Percent scale ceiling, so remaining is this minus used."""

CHOICE_MAIN: str = "main"
"""Picker answer: run the job on the main account."""

CHOICE_SECOND: str = "second"
"""Picker answer: run the job on the second account."""

CHOICE_WAIT: str = "wait"
"""Picker answer: neither account has room, so the job waits."""

REASON_SECOND_HAS_ROOM_TEMPLATE: str = (
    "second account has {weekly_remaining_percent:.0f}% of its week"
    " and {session_remaining_percent:.0f}% of its 5-hour window left"
)
"""Reason when the second account takes the job."""

REASON_SECOND_UNREAD: str = (
    "second account meter unreadable; its own run refreshes the sign-in"
)
"""Reason when the second account's meter cannot be read and it takes the job anyway."""

REASON_EXTRA_HAS_ROOM_TEMPLATE: str = (
    "{account} has {weekly_remaining_percent:.0f}% of its week"
    " and {session_remaining_percent:.0f}% of its 5-hour window left"
)
"""Reason when a later extra profile takes the job."""

REASON_EXTRA_UNREAD_TEMPLATE: str = (
    "{account} meter unreadable; its own run refreshes the sign-in"
)
"""Reason when a later extra profile's meter cannot be read."""

REASON_ALL_EXTRAS_WAIT_TEMPLATE: str = (
    "all extra accounts are full; next known reset {next_reset}"
)
"""Reason when every configured extra profile is blocked."""

JSON_ACCOUNT_KEY: str = "account"
"""Picker JSON key naming the chosen account."""

JSON_CONFIG_DIRECTORY_KEY: str = "config_dir"
"""Picker JSON key naming the Claude home the chosen account runs under."""

JSON_REASON_KEY: str = "reason"
"""Picker JSON key carrying the plain-words reason for the choice."""

JSON_METERS_KEY: str = "meters"
"""Picker JSON key carrying both accounts' meters, each None when unread."""

JSON_SESSION_USED_PERCENT_KEY: str = "session_used_percent"
"""Meters JSON key for the percent of the 5-hour window used."""

JSON_SESSION_RESETS_AT_KEY: str = "session_resets_at"
"""Meters JSON key for when the 5-hour window resets."""

JSON_WEEKLY_USED_PERCENT_KEY: str = "weekly_used_percent"
"""Meters JSON key for the percent of the week used."""

JSON_WEEKLY_RESETS_AT_KEY: str = "weekly_resets_at"
"""Meters JSON key for when the week resets."""

JSON_LINKED_KEY: str = "linked"
"""Sync JSON key listing entries the run linked."""

JSON_MOVED_ASIDE_KEY: str = "moved_aside"
"""Sync JSON key listing entries the run moved into the replaced directory."""

JSON_UNLINKED_KEY: str = "unlinked"
"""Sync JSON key listing links the run removed because main no longer has the entry."""

JSON_LAUNCHER_KEY: str = "launcher"
"""Sync JSON key naming the launcher file the run wrote or confirmed."""
