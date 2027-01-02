"""Choose and run Claude or Codex jobs through one account list."""

from __future__ import annotations

import dataclasses
import errno
import importlib
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from http import HTTPStatus
from pathlib import Path, PureWindowsPath
from typing import Callable, Iterator, Mapping, Sequence, TypeVar

if sys.platform == "win32":
    import ctypes
    import msvcrt
    from ctypes import wintypes
else:
    import fcntl

import codex_account_choice
import codex_account_meters
from claude_account_profile import default_profile_home, validate_profile_name
from cloud_session_access import is_cloud_session
from claude_chain_usage import ClaudeSignedOutError, WeeklyUtilizationProbeError, probe_account_meters
from dev_env_scripts_constants.account_broker_constants import (
    ALL_BATCH_FILE_EXTENSIONS,
    ALL_REJECTED_SIGN_IN_HTTP_STATUSES,
    ALL_CODEX_FAILURE_EVENT_TYPES,
    ALL_CODEX_TRANSCRIPT_SECTION_HEADERS,
    ALL_CLAUDE_BINARY_CANDIDATE_RELATIVE_PARTS,
    ALL_LOGIN_REFRESH_ARGUMENTS,
    ALL_TRANSCRIPT_EVENT_TYPES,
    AMBIGUOUS_ACCOUNT_DIGEST_UNREAD_REASON,
    BROKER_STATE_DIRECTORY_NAME,
    CLAUDE_OUTPUT_FORMAT_OPTION,
    CLI_HINT_LINE_PREFIX,
    CODEX_ERROR_LINE_PREFIX,
    CODEX_STREAM_OPENING_EVENT_TYPE,
    BROKER_STATE_FILE_NAME,
    BROKER_STATE_LOCK_SUFFIX,
    BROKER_STATE_TEMP_SUFFIX,
    BrokerStateHeldRunFatal,
    FILE_FLAG_BACKUP_SEMANTICS,
    FILE_HOLDER_COUNT_BYTES,
    FILE_HOLDER_LIST_CAPACITY,
    FILE_PROCESS_IDS_USING_FILE_INFORMATION_CLASS,
    FILE_READ_ATTRIBUTES_ACCESS,
    FILE_SHARE_EVERY_MODE,
    OPEN_EXISTING_DISPOSITION,
    CLAUDE_SIGN_IN_FAILURE_PATTERN,
    Account,
    BrokerConfigurationError,
    CLAUDE_AUTH_STATUS_TIMEOUT_SECONDS,
    CLAUDE_BINARY_NAME,
    CLOUD_SESSION_UNREAD_REASON,
    CMD_SHELL_METACHARACTERS,
    HTTP_ERROR_STATUS_PATTERN,
    HTTP_ERROR_TEXT_TEMPLATE,
    Decision,
    JobOutcome,
    ALL_LOGIN_REFRESH_ENVIRONMENT,
    LOGIN_REFRESH_TIMEOUT_SECONDS,
    MAX_SPENT_DURATION,
    METER_CACHE_SECONDS,
    METER_READ_ATTEMPTS,
    READ_THREAD_JOIN_SECONDS,
    METER_RATE_LIMIT_COOLDOWN_SECONDS,
    METER_RATE_LIMIT_MAX_COOLDOWN_SECONDS,
    MeterRead,
    Meters,
    Product,
    ProductAdapter,
    PUBLISHED_USAGE_DIRECTORY_ENV_VAR,
    PUBLISHED_USAGE_FILE_PATTERN,
    PUBLISHED_USAGE_CLOCK_SKEW_SECONDS,
    PUBLISHED_USAGE_MAX_AGE_SECONDS,
    Reading,
    Report,
    ALL_WINDOW_SPANS,
    SESSION_WINDOW,
    STREAM_OPENING_EVENT_TYPE,
    JSON_OBJECT_OPENING,
    OPTION_VALUE_SEPARATOR,
    STREAM_JSON_OUTPUT_FORMAT,
    WEEKLY_WINDOW,
    account_digest,
    REPORT_INDENT_SPACES,
    RETRY_AFTER_HEADER_NAME,
    RUNTIME_DIAGNOSTIC_LINE_PATTERN,
    STATE_FILE_BUSY_MESSAGE_TEMPLATE,
    STATE_FILE_CHURN_MESSAGE_TEMPLATE,
    STATE_FILE_SHARING_DELAY_FACTOR,
    STATE_FILE_SHARING_FIRST_DELAY_SECONDS,
    STATE_FILE_SHARING_JITTER_FLOOR,
    STATE_FILE_SHARING_MAX_DELAY_SECONDS,
    STATE_FILE_SHARING_RETRY_SECONDS,
    STATE_FILE_SHARING_TOTAL_SECONDS,
    WINDOWS_PLATFORM,
    SubprocessRunner,
    SUCCESS_RESULT_SUBTYPE,
    PARTIAL_ESCAPE_PATTERN,
    SUCCESSFUL_RESULT_FIELD_PATTERN,
    TRUNCATED_RESULT_EVENT_PATTERN,
    USAGE_LIMIT_REPORT_SEPARATOR,
    codex_usage_limit_signatures,
    is_claude_limit_line,
    is_claude_model_block_line,
    is_signed_out_meter_read,
    limit_line_text,
    meter_read_delay_seconds,
    opens_with_signature,
    parse_utc_time,
    utc_time_text,
)
from dev_env_scripts_constants.claude_account_constants import (
    ALL_DEACTIVATED_ACCOUNT_NAMES,
    CLAUDE_ACCOUNT_ORDER_FILE_NAME,
    CLAUDE_LAUNCHER_PROGRAM,
    CREDENTIALS_FILE_NAME,
    EXTRA_PROFILES_FILE_NAME,
    FULL_PERCENT,
    MAIN_CLAUDE_HOME_DIRECTORY_NAME,
)
from dev_env_scripts_constants.claude_chain_constants import ALL_USAGE_LIMIT_SIGNATURES
from dev_env_scripts_constants.codex_account_constants import (
    CODEX_ACCOUNT_LAUNCHERS_FILE_NAME,
    CODEX_ACCOUNT_PROFILES_ENVIRONMENT_VARIABLE,
    CODEX_HOME_ENVIRONMENT_VARIABLE,
    MAIN_CODEX_HOME_DIRECTORY_NAME,
    NO_ROSTER_ACCOUNT_NAME,
)
from dev_env_scripts_constants.shared_tree_constants import CLAUDE_CONFIG_DIR_ENV_VAR
from shared_tree_paths import resolve_shared_process_tree_scripts_directory

_shared_process_tree_scripts_directory = resolve_shared_process_tree_scripts_directory(
    __file__,
    all_environment=os.environ,
)
if str(_shared_process_tree_scripts_directory) not in sys.path:
    sys.path.insert(0, str(_shared_process_tree_scripts_directory))

_process_tree_kill = importlib.import_module("process_tree_kill")
StateFileReturn = TypeVar("StateFileReturn")


def _read_list(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise BrokerConfigurationError(f"cannot read account list {path}: {error}") from error


def _chain_entry(raw_entry: object, main_home: Path, chain_path: Path) -> Account:
    if not isinstance(raw_entry, dict):
        raise BrokerConfigurationError(f"invalid account list {chain_path}")
    command = raw_entry.get("command")
    credential = raw_entry.get("credentials_path")
    extra_args = raw_entry.get("extra_args", [])
    if not isinstance(command, str) or not command:
        raise BrokerConfigurationError(f"invalid account list {chain_path}")
    if credential is not None and (not isinstance(credential, str) or not credential):
        raise BrokerConfigurationError(f"invalid account list {chain_path}")
    if not isinstance(extra_args, list) or any(not isinstance(each_arg, str) for each_arg in extra_args):
        raise BrokerConfigurationError(f"invalid account list {chain_path}")
    home = Path(credential).expanduser().parent.resolve() if credential else main_home
    return Account(Product.CLAUDE, command, home, command=command, profile=_home_profile(home))


def _chain_entries(chain_path: Path, main_home: Path) -> tuple[Account, ...]:
    if not chain_path.exists():
        return ()
    document = _read_list(chain_path)
    all_entries = document.get("chain") if isinstance(document, dict) else None
    if not isinstance(all_entries, list) or not all_entries:
        raise BrokerConfigurationError(f"invalid account list {chain_path}")
    return tuple(_chain_entry(each_entry, main_home, chain_path) for each_entry in all_entries)


def _extra_homes(main_home: Path) -> tuple[Path, ...]:
    extras_path = main_home / EXTRA_PROFILES_FILE_NAME
    if not extras_path.exists():
        return (default_profile_home(),)
    all_names = _read_list(extras_path)
    if not isinstance(all_names, list) or not all_names or any(not isinstance(each_name, str) for each_name in all_names):
        raise BrokerConfigurationError(f"invalid account list {extras_path}")
    if len({each_name.casefold() for each_name in all_names}) != len(all_names):
        raise BrokerConfigurationError(f"duplicate account in {extras_path}")
    try:
        return tuple(default_profile_home(validate_profile_name(each_name)) for each_name in all_names)
    except ValueError as error:
        raise BrokerConfigurationError(f"invalid account list {extras_path}: {error}") from error


def _is_deactivated(account: Account) -> bool:
    all_names = _order_names(account) | {account.home.name.casefold()}
    return not ALL_DEACTIVATED_ACCOUNT_NAMES.isdisjoint(all_names)


def _append_claude_account(
    all_accounts: list[Account], all_seen: set[str], account: Account, main_home: Path
) -> None:
    if _is_deactivated(account):
        return
    key = str(account.home).casefold()
    if key == str(main_home).casefold():
        all_accounts[0] = Account(Product.CLAUDE, "main", main_home, True, account.command)
    elif key not in all_seen:
        all_accounts.append(account)
        all_seen.add(key)


def _account_order(main_home: Path) -> tuple[str, ...]:
    order_path = main_home / CLAUDE_ACCOUNT_ORDER_FILE_NAME
    if not order_path.exists():
        return ()
    all_names = _read_list(order_path)
    if not isinstance(all_names, list) or any(not isinstance(each_name, str) for each_name in all_names):
        raise BrokerConfigurationError(f"invalid account list {order_path}")
    return tuple(each_name.casefold() for each_name in all_names)


def _order_names(account: Account) -> frozenset[str]:
    launcher_name = Path(CLAUDE_LAUNCHER_PROGRAM.file_name_template.format(profile_name=account.name)).stem
    all_candidates = (account.name, account.command, launcher_name)
    all_launcher_stems = tuple(PureWindowsPath(each_name).stem for each_name in all_candidates if each_name)
    return frozenset(each_name.casefold() for each_name in (*all_candidates, *all_launcher_stems) if each_name)


def _with_priorities(all_accounts: Sequence[Account], all_ordered_names: Sequence[str]) -> tuple[Account, ...]:
    def priority_of(account: Account) -> int | None:
        all_names = _order_names(account)
        return next((index for index, each_name in enumerate(all_ordered_names) if each_name in all_names), None)

    return tuple(dataclasses.replace(each_account, priority=priority_of(each_account)) for each_account in all_accounts)


def _home_profile(home: Path) -> str | None:
    try:
        profile_home = default_profile_home(home.name).resolve()
    except ValueError:
        return None
    return home.name if profile_home == home else None


def main_claude_account() -> Account:
    """Return the account for the main Claude home, ``~/.claude``."""
    main_home = (Path.home() / MAIN_CLAUDE_HOME_DIRECTORY_NAME).resolve()
    return Account(Product.CLAUDE, "main", main_home, True, "claude")


def cloud_session_reading(now: datetime) -> Reading:
    """Return the one reading a Claude Code cloud session chooses from.

    ::

        CLAUDE_CODE_REMOTE=true  ->  Reading(main, meters=None,
                                             unread_reason="cloud session: the usage meter is not read",
                                             is_cloud_session_account=True)

    A cloud session runs on one account, the main home, and holds no
    credential the usage endpoint accepts. So no meter is read, and the
    broker runs the job on that account.

    Args:
        now: The time the reading is dated.

    Returns:
        The main account's reading, marked as the cloud session's own account.
    """
    return Reading(main_claude_account(), None, CLOUD_SESSION_UNREAD_REASON, now, is_cloud_session_account=True)


def load_claude_accounts() -> tuple[Account, ...]:
    """Read the Claude account list.

    Returns:
        Main and additional accounts in configured order, each with its place in the account order file
        and, for a home under the profiles root, its profile name. An account named in
        ``ALL_DEACTIVATED_ACCOUNT_NAMES`` is left out.

    Raises:
        BrokerConfigurationError: An account list is unreadable.
    """
    main_account = main_claude_account()
    main_home = main_account.home
    all_accounts = [main_account]
    all_seen = {str(main_home).casefold()}
    for each_entry in _chain_entries(main_home / "claude-chain.json", main_home):
        _append_claude_account(all_accounts, all_seen, each_entry, main_home)
    for each_home in _extra_homes(main_home):
        home = each_home.resolve()
        extra_account = Account(Product.CLAUDE, home.name, home, command=home.name, profile=_home_profile(home))
        _append_claude_account(all_accounts, all_seen, extra_account, main_home)
    return _with_priorities(all_accounts, _account_order(main_home))


def load_codex_accounts() -> tuple[Account, ...]:
    """Read the Codex account list.

    Returns:
        Configured accounts, or an empty tuple when none are configured.

    Raises:
        BrokerConfigurationError: The configured roster is unreadable.
    """
    return _configured_codex_accounts(codex_account_choice.codex_account_names)


def load_codex_accounts_without_saving() -> tuple[Account, ...]:
    """Read the Codex account list as ``load_codex_accounts`` does, and never write the saved roster.

    Returns:
        Configured accounts, or an empty tuple when none are configured.

    Raises:
        BrokerConfigurationError: The configured roster is unreadable.
    """
    return _configured_codex_accounts(codex_account_choice.codex_account_names_without_saving)


def _configured_codex_accounts(name_reader: Callable[[Path], tuple[str, ...]]) -> tuple[Account, ...]:
    profiles_root = codex_account_choice.default_profiles_root().resolve()
    roster_path = profiles_root / CODEX_ACCOUNT_LAUNCHERS_FILE_NAME
    configured = bool(os.environ.get(CODEX_ACCOUNT_PROFILES_ENVIRONMENT_VARIABLE, "").strip())
    if not configured and not roster_path.exists():
        return ()
    if not configured and _read_list(roster_path) == []:
        return ()
    try:
        names = name_reader(profiles_root)
    except (OSError, ValueError) as error:
        raise BrokerConfigurationError(f"cannot read account list {roster_path}: {error}") from error
    return tuple(Account(Product.CODEX, name, (profiles_root / name).resolve()) for name in names)


def resolve_claude_path() -> Path | None:
    """Find the Claude Code CLI.

    Returns:
        ``claude`` on PATH, else a known install path, else None.
    """
    on_path = shutil.which(CLAUDE_BINARY_NAME)
    if on_path is not None:
        return Path(on_path)
    for each_parts in ALL_CLAUDE_BINARY_CANDIDATE_RELATIVE_PARTS:
        candidate = Path.home().joinpath(*each_parts)
        if candidate.is_file():
            return candidate
    return None


def session_claude_account() -> Account:
    """Find the configured launcher for the current Claude session.

    Returns:
        The account for the active config home, with a launcher if known.
    """
    main_account = main_claude_account()
    config_directory = os.environ.get(CLAUDE_CONFIG_DIR_ENV_VAR)
    home = Path(config_directory).expanduser().resolve() if config_directory else main_account.home
    profile = _home_profile(home)
    fallback = Account(Product.CLAUDE, profile or "session", home, profile=profile)
    try:
        roster = load_claude_accounts()
    except BrokerConfigurationError:
        return fallback
    return next((each_account for each_account in roster if each_account.home == home), fallback)


def claude_auth_email(all_environment: Mapping[str, str], cwd: Path | str | None = None) -> str | None:
    """Read the active login email from Claude's status command.

    Args:
        all_environment: Environment used by the session or worker.
        cwd: Working directory used by the worker, if specified.

    Returns:
        The email from a signed-in status, or None if unavailable.
    """
    claude_path = resolve_claude_path()
    if claude_path is None:
        return None
    try:
        status = subprocess.run(
            [str(claude_path), "auth", "status", "--json"],
            env=all_environment,
            cwd=cwd,
            capture_output=True,
            timeout=CLAUDE_AUTH_STATUS_TIMEOUT_SECONDS,
            check=True,
        )
        payload = json.loads(status.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if not isinstance(payload, dict) or payload.get("loggedIn") is not True:
        return None
    email = payload.get("email")
    if isinstance(email, str):
        return email.strip() or None
    return None


def refresh_claude_login(account_home: Path) -> bool:
    """Run one small CLI call so the CLI refreshes an expired login.

    ::

        ev token expired  ->  claude -p ok, CLAUDE_CONFIG_DIR=<ev home>  ->  new token saved

    The CLI saves a new access token before it sends the request.

    Args:
        account_home: The account's Claude config folder.

    Returns:
        True when the call ran, False when no CLI was found or the call could not start.
    """
    claude_path = resolve_claude_path()
    if claude_path is None:
        return False
    refresh_environment = {**os.environ, **ALL_LOGIN_REFRESH_ENVIRONMENT, CLAUDE_CONFIG_DIR_ENV_VAR: str(account_home)}
    try:
        subprocess.run(
            [str(claude_path), *ALL_LOGIN_REFRESH_ARGUMENTS],
            env=refresh_environment,
            capture_output=True,
            timeout=LOGIN_REFRESH_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def read_published_meters(account: Account) -> Meters | None:
    """Read one account's meters from the readings a single usage reader publishes.

    ::

        CLAUDE_USAGE_READINGS_DIR=/readings, account home .../alpha
        /readings/meters-ALPHA.json  {"read_at": "<5 minutes ago>", "accounts": [{"name": "alpha",
                                      "meters": {"weekly_percent_left": 45.0, ...}}]}
            ->  Meters(weekly_percent_left=45.0, ..., measured_at=<5 minutes ago>),
                and the usage endpoint is not called

    A reading matches an account when its ``name`` equals the account home's folder name.
    The main account's home folder is ``.claude``, so a reading for it also matches on the
    account name, ``main``. A reading older than ``PUBLISHED_USAGE_MAX_AGE_SECONDS``, or dated more than
    ``PUBLISHED_USAGE_CLOCK_SKEW_SECONDS`` ahead of now, is ignored. The newest match wins.

    Args:
        account: Account whose meter is read.

    Returns:
        The published meters with the reading's ``read_at`` as their ``measured_at``, or None
        when the folder is unset or holds no fresh reading for the account.
    """
    folder_text = os.environ.get(PUBLISHED_USAGE_DIRECTORY_ENV_VAR)
    if not folder_text:
        return None
    all_row_names = {account.home.name.casefold()}
    if account.is_main:
        all_row_names.add(account.name.casefold())
    all_matches = [
        (each_read_at, each_row)
        for each_read_at, each_row in _fresh_published_rows(Path(folder_text), datetime.now(timezone.utc))
        if str(each_row.get("name", "")).casefold() in all_row_names
    ]
    if not all_matches:
        return None
    newest_read_at, newest_row = max(all_matches, key=lambda each_match: each_match[0])
    meters = _meters_from_payload(newest_row.get("meters"))
    if meters is None:
        return None
    return dataclasses.replace(meters, measured_at=newest_read_at)


def _fresh_published_rows(folder: Path, now: datetime) -> Iterator[tuple[datetime, dict[str, object]]]:
    for each_path in sorted(folder.glob(PUBLISHED_USAGE_FILE_PATTERN)):
        yield from _fresh_rows_of(each_path, now)


def _fresh_rows_of(reading_path: Path, now: datetime) -> list[tuple[datetime, dict[str, object]]]:
    try:
        reading = json.loads(reading_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    if not isinstance(reading, dict) or not isinstance(reading.get("accounts"), list):
        return []
    read_at = parse_utc_time(reading.get("read_at"))
    if read_at is None:
        return []
    age_seconds = (now - read_at).total_seconds()
    if not -PUBLISHED_USAGE_CLOCK_SKEW_SECONDS <= age_seconds <= PUBLISHED_USAGE_MAX_AGE_SECONDS:
        return []
    return [(read_at, each_row) for each_row in reading["accounts"] if isinstance(each_row, dict)]


def read_claude_meters(account: Account) -> Meters | None:
    """Read one Claude account's meters, from a published reading when one is fresh.

    Args:
        account: Account whose meter is read.

    Returns:
        Its meters.

    Raises:
        WeeklyUtilizationProbeError: The usage meters could not be measured.
        OSError: The credentials file could not be read.
    """
    published_meters = read_published_meters(account)
    if published_meters is not None:
        return published_meters
    usage = probe_account_meters(account.home / CREDENTIALS_FILE_NAME, refresh_claude_login)
    return Meters(
        FULL_PERCENT - usage.session_utilization if usage.session_utilization is not None else None,
        usage.session_resets_at,
        FULL_PERCENT - usage.weekly_utilization if usage.weekly_utilization is not None else None,
        usage.weekly_resets_at,
    )


def read_codex_account_meters(account: Account) -> Meters:
    """Probe one Codex account.

    Args:
        account: Account whose meter is read.

    Returns:
        Its meters.

    Raises:
        CodexMeterUnreadError: The meter read failed.
        CodexExecutableNotFoundError: No Codex executable was found, so
            read_meters_with_backoff stops without a retry.
    """
    codex_path = codex_account_meters.resolve_codex_path(None)
    usage = codex_account_meters.read_codex_meters(codex_path, account.home)
    short_window = usage.short_window
    weekly_window = usage.weekly_window
    return Meters(
        usage.short_window_percent_left,
        short_window.resets_at if short_window else None,
        FULL_PERCENT - weekly_window.used_percent if weekly_window else None,
        weekly_window.resets_at if weekly_window else None,
        usage.plan_type,
        usage.has_credits,
        usage.is_credits_unlimited,
        usage.credit_balance,
    )


def _retry_after_seconds(error: BaseException, now: datetime) -> float | None:
    cause = error.__cause__
    if not isinstance(cause, urllib.error.HTTPError) or cause.headers is None:
        return None
    retry_after_text = (cause.headers.get(RETRY_AFTER_HEADER_NAME) or "").strip()
    if retry_after_text.isdigit():
        return float(retry_after_text)
    try:
        retry_at = parsedate_to_datetime(retry_after_text)
    except (TypeError, ValueError, IndexError):
        return None
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=timezone.utc)
    return (retry_at - now).total_seconds()


def _rate_limit_hold_seconds(
    error: BaseException, unread_reason: str, now: datetime
) -> float | None:
    cause = error.__cause__
    is_rate_limited = (
        isinstance(cause, urllib.error.HTTPError)
        and cause.code == HTTPStatus.TOO_MANY_REQUESTS
    ) or "HTTP Error 429" in unread_reason
    if not is_rate_limited:
        return None
    retry_after_seconds = _retry_after_seconds(error, now)
    if retry_after_seconds is None:
        return METER_RATE_LIMIT_COOLDOWN_SECONDS
    return min(
        max(retry_after_seconds, METER_RATE_LIMIT_COOLDOWN_SECONDS),
        METER_RATE_LIMIT_MAX_COOLDOWN_SECONDS,
    )


def _is_rejected_sign_in(error: BaseException, unread_reason: str) -> bool:
    if isinstance(error, codex_account_meters.CodexMeterUnreadError) and error.http_status is not None:
        return error.http_status in ALL_REJECTED_SIGN_IN_HTTP_STATUSES
    cause = error.__cause__
    if isinstance(cause, urllib.error.HTTPError):
        return cause.code in ALL_REJECTED_SIGN_IN_HTTP_STATUSES
    return any(
        HTTP_ERROR_TEXT_TEMPLATE.format(status=each_status) in unread_reason
        for each_status in ALL_REJECTED_SIGN_IN_HTTP_STATUSES
    )


def _http_status(error: BaseException, unread_reason: str) -> int | None:
    if isinstance(error, codex_account_meters.CodexMeterUnreadError) and error.http_status is not None:
        return error.http_status
    cause = error.__cause__
    if isinstance(cause, urllib.error.HTTPError):
        return cause.code
    status_text = HTTP_ERROR_STATUS_PATTERN.search(unread_reason)
    return int(status_text["status"]) if status_text is not None else None


def _read_meter_attempt(
    read_meters: Callable[[Account], Meters | None], account: Account, now: datetime
) -> tuple[bool, MeterRead]:
    try:
        return True, MeterRead(read_meters(account))
    except (
        codex_account_meters.CodexExecutableNotFoundError,
        ClaudeSignedOutError,
    ) as error:
        return True, MeterRead(None, str(error))
    except (
        codex_account_meters.CodexMeterUnreadError,
        WeeklyUtilizationProbeError,
        OSError,
        ValueError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as error:
        unread_reason = str(error) or type(error).__name__
        if is_signed_out_meter_read(unread_reason):
            return True, MeterRead(None, unread_reason)
        rate_limit_hold_seconds = _rate_limit_hold_seconds(error, unread_reason, now)
        is_transient = rate_limit_hold_seconds is not None or (
            isinstance(
                error,
                (codex_account_meters.CodexMeterUnreadError, WeeklyUtilizationProbeError, subprocess.SubprocessError),
            )
            and not _is_rejected_sign_in(error, unread_reason)
        )
        return (
            rate_limit_hold_seconds is not None,
            MeterRead(None, unread_reason, rate_limit_hold_seconds, is_transient, _http_status(error, unread_reason)),
        )


def read_meters_with_backoff(
    read_meters: Callable[[Account], Meters | None],
    account: Account,
    now: datetime | None = None,
) -> MeterRead:
    """Read one account's meters, retrying a failed read with exponential backoff.

    ::

        read fails twice, then succeeds          ->  MeterRead(meters)
        read times out three times               ->  MeterRead(None, "...timed out", None, is_transient=True)
        HTTP 429 with Retry-After: 900           ->  MeterRead(None, "...HTTP Error 429...", 900.0, is_transient=True)
        HTTP 429 with Retry-After: 30, or none   ->  MeterRead(None, "...HTTP Error 429...", 300.0, is_transient=True)
        HTTP 429 with Retry-After: 7200          ->  MeterRead(None, "...HTTP Error 429...", 1200.0, is_transient=True)
        account signed out                       ->  MeterRead(None, "no usable bearer token")
        Codex home signed out                    ->  MeterRead(None, "rate-limit read failed: {... authentication required to read rate limits'}")

    A rate limit stops the retries at once. So does a missing Codex
    executable, a signed-out Claude account, or a Codex home whose
    rate-limit read fails with one of ``ALL_SIGNED_OUT_METER_READ_SIGNATURES``.

    Args:
        read_meters: The product's meter reader.
        account: Account whose meter is read.
        now: The time a Retry-After date is measured from. Defaults to the
            current time.

    Returns:
        The meters from the first read that succeeds, or no meters with the
        last failure text once every attempt failed. A failure is transient
        when a usage probe, a Codex meter read, or a subprocess failed, or the
        usage endpoint rate-limited the read, and not when the usage endpoint
        answered HTTP 401 or 403 or the Codex home is signed out. A rate limit also carries the
        seconds to hold the next probe: the reply's Retry-After, in seconds or
        as a date, bounded to METER_RATE_LIMIT_COOLDOWN_SECONDS through
        METER_RATE_LIMIT_MAX_COOLDOWN_SECONDS, and the lower bound when the
        reply has no usable Retry-After.
    """
    attempt_time = now or datetime.now(timezone.utc)
    meter_read = MeterRead(None)
    for each_attempt in range(METER_READ_ATTEMPTS):
        if each_attempt:
            time.sleep(meter_read_delay_seconds(each_attempt))
        is_final, meter_read = _read_meter_attempt(read_meters, account, attempt_time)
        if is_final:
            return meter_read
    return meter_read


all_product_adapters = {
    Product.CLAUDE: ProductAdapter(load_claude_accounts, read_claude_meters, CLAUDE_CONFIG_DIR_ENV_VAR, ALL_USAGE_LIMIT_SIGNATURES),
    Product.CODEX: ProductAdapter(load_codex_accounts, read_codex_account_meters, CODEX_HOME_ENVIRONMENT_VARIABLE, codex_usage_limit_signatures()),
}


def broker_state_path() -> Path:
    return Path.home() / MAIN_CLAUDE_HOME_DIRECTORY_NAME / BROKER_STATE_DIRECTORY_NAME / BROKER_STATE_FILE_NAME


def _sharing_delay_seconds(attempt_index: int) -> float:
    backoff_step = min(
        STATE_FILE_SHARING_FIRST_DELAY_SECONDS * STATE_FILE_SHARING_DELAY_FACTOR**attempt_index,
        STATE_FILE_SHARING_MAX_DELAY_SECONDS,
    )
    return backoff_step * random.uniform(STATE_FILE_SHARING_JITTER_FLOOR, 1.0)


def is_windows_host() -> bool:
    """Report whether the broker runs on Windows, where an open handle can refuse a state file swap.

    Returns:
        True when ``sys.platform`` is ``win32``.
    """
    return sys.platform == WINDOWS_PLATFORM


if sys.platform == "win32":

    class _IoStatusBlock(ctypes.Structure):
        _fields_ = [("status", ctypes.c_void_p), ("information", ctypes.c_size_t)]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _ntdll = ctypes.WinDLL("ntdll")
    _kernel32.CreateFileW.restype = wintypes.HANDLE
    _kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _ntdll.NtQueryInformationFile.restype = ctypes.c_long
    _ntdll.NtQueryInformationFile.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(_IoStatusBlock), ctypes.c_void_p, wintypes.ULONG, ctypes.c_int,
    ]

    def _query_file_holders(path: Path) -> frozenset[int] | None:
        attributes_handle = _kernel32.CreateFileW(
            str(path), FILE_READ_ATTRIBUTES_ACCESS, FILE_SHARE_EVERY_MODE, None,
            OPEN_EXISTING_DISPOSITION, FILE_FLAG_BACKUP_SEMANTICS, None,
        )
        if attributes_handle in (None, wintypes.HANDLE(-1).value):
            return None
        try:
            pointer_bytes = ctypes.sizeof(ctypes.c_size_t)
            holder_buffer = ctypes.create_string_buffer(pointer_bytes + pointer_bytes * FILE_HOLDER_LIST_CAPACITY)
            status = _ntdll.NtQueryInformationFile(
                attributes_handle, ctypes.byref(_IoStatusBlock()), holder_buffer, len(holder_buffer),
                FILE_PROCESS_IDS_USING_FILE_INFORMATION_CLASS,
            )
        finally:
            _kernel32.CloseHandle(attributes_handle)
        if status < 0:
            return None
        holder_count = min(int.from_bytes(holder_buffer.raw[:FILE_HOLDER_COUNT_BYTES], "little"), FILE_HOLDER_LIST_CAPACITY)
        all_process_ids = (
            int.from_bytes(holder_buffer.raw[each_start : each_start + pointer_bytes], "little")
            for each_start in range(pointer_bytes, pointer_bytes + pointer_bytes * holder_count, pointer_bytes)
        )
        return frozenset(all_process_ids) - {os.getpid()}

else:

    def _query_file_holders(path: Path) -> frozenset[int] | None:
        return None


def state_file_holders(path: Path) -> frozenset[int] | None:
    """Return the ids of the other processes that hold *path* open, or None when the host cannot say.

    ::

        two readers hold state.json open  ->  frozenset({4120, 5032})
        nothing holds it                  ->  frozenset()
        off Windows, or the query fails   ->  None

    On Windows the broker opens the file for its attributes alone, which no
    sharing mode refuses, and asks ``NtQueryInformationFile`` for the
    processes using it; its own process is left out.

    Args:
        path: The state file.

    Returns:
        The holders' process ids, or None.
    """
    return _query_file_holders(path)


def retry_while_shared(path: Path, operation: Callable[[], StateFileReturn]) -> StateFileReturn:
    """Run one state file read or swap, retrying while other processes hold the file open.

    ::

        reader holds state.json open, os.replace raises PermissionError twice    ->  third try swaps it in
        8 readers take turns holding state.json, none for 15 s                    ->  swaps it in once the file is free
        one process holds state.json for STATE_FILE_SHARING_RETRY_SECONDS         ->  BrokerStateHeldRunFatal
        readers keep taking turns for STATE_FILE_SHARING_TOTAL_SECONDS            ->  BrokerStateHeldRunFatal

    Windows refuses to replace or open a file another process holds open
    without delete sharing, and reports it as ``PermissionError``. After each
    refusal the broker reads ``state_file_holders``. The retry stops once the
    set of holders has stayed the same for ``STATE_FILE_SHARING_RETRY_SECONDS``,
    measured from the last refusal at which it changed, or from the first
    refusal, so a single holder that never releases the file stops it there,
    as does a host that cannot list the holders. While the holders keep
    changing, the retry runs for ``STATE_FILE_SHARING_TOTAL_SECONDS`` at most
    in all. Each retry waits a step that starts at
    ``STATE_FILE_SHARING_FIRST_DELAY_SECONDS`` and doubles up to
    ``STATE_FILE_SHARING_MAX_DELAY_SECONDS``, times a share drawn evenly from
    ``STATE_FILE_SHARING_JITTER_FLOOR`` to 1, so brokers that wait together
    do not retry in step with the readers. Off Windows a
    ``PermissionError`` is a refused permission, which a retry cannot fix,
    so it propagates at once, as any other error does.

    Args:
        path: The state file, named in the error.
        operation: The read or swap.

    Returns:
        What *operation* returns.

    Raises:
        BrokerStateHeldRunFatal: The same holders kept the file for
            ``STATE_FILE_SHARING_RETRY_SECONDS``, or changing holders kept it
            for ``STATE_FILE_SHARING_TOTAL_SECONDS``. It is a
            ``BrokerConfigurationError``, so the broker exits 2 and names the file.
    """
    started = time.monotonic()
    last_holder_change = started
    last_holders: frozenset[int] | None = None
    attempt_index = 0
    while True:
        try:
            return operation()
        except PermissionError as error:
            if not is_windows_host():
                raise
            refused_at = time.monotonic()
            holders = state_file_holders(path)
            if holders is not None and last_holders is not None and holders != last_holders:
                last_holder_change = refused_at
            last_holders = holders if holders is not None else last_holders
            if refused_at - started >= STATE_FILE_SHARING_TOTAL_SECONDS:
                raise BrokerStateHeldRunFatal(
                    STATE_FILE_CHURN_MESSAGE_TEMPLATE.format(path=path, seconds=STATE_FILE_SHARING_TOTAL_SECONDS)
                ) from error
            if refused_at - last_holder_change >= STATE_FILE_SHARING_RETRY_SECONDS:
                raise BrokerStateHeldRunFatal(
                    STATE_FILE_BUSY_MESSAGE_TEMPLATE.format(path=path, seconds=STATE_FILE_SHARING_RETRY_SECONDS)
                ) from error
        time.sleep(_sharing_delay_seconds(attempt_index))
        attempt_index += 1


def _load_state(path: Path) -> dict[str, object]:
    if not path.exists():
        return {"meters": {}, "spent": {}, "affinity": {}}
    try:
        parsed_state = json.loads(retry_while_shared(path, lambda: path.read_text(encoding="utf-8")))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {"meters": {}, "spent": {}, "affinity": {}}
    if not isinstance(parsed_state, dict):
        return {"meters": {}, "spent": {}, "affinity": {}}
    return {key: parsed_state.get(key) if isinstance(parsed_state.get(key), dict) else {} for key in ("meters", "spent", "affinity")}


def _acquire_windows_lock(lock_descriptor: int, locking: Callable[[int, int, int], None], lock_mode: int) -> None:
    """Lock the first byte of *lock_descriptor*, retrying while another process holds it.

    ``msvcrt.locking`` with ``LK_LOCK`` gives up after ten one-second attempts and
    raises ``OSError`` with ``EDEADLOCK``. That error means the lock is still busy, so
    the call repeats until it succeeds, matching ``fcntl.flock`` on POSIX. Any other
    ``OSError`` propagates.

    Args:
        lock_descriptor: Open descriptor of the lock file.
        locking: The ``msvcrt.locking`` function.
        lock_mode: The blocking lock mode passed to ``locking``.
    """
    is_locked = False
    while not is_locked:
        is_locked = _attempt_windows_lock(lock_descriptor, locking, lock_mode)


def _attempt_windows_lock(lock_descriptor: int, locking: Callable[[int, int, int], None], lock_mode: int) -> bool:
    os.lseek(lock_descriptor, 0, os.SEEK_SET)
    try:
        locking(lock_descriptor, lock_mode, 1)
    except OSError as error:
        if error.errno != errno.EDEADLOCK:
            raise
        return False
    return True


if sys.platform == "win32":

    def _acquire_state_lock(lock_descriptor: int) -> None:
        _acquire_windows_lock(lock_descriptor, msvcrt.locking, msvcrt.LK_LOCK)

    def _release_state_lock(lock_descriptor: int) -> None:
        os.lseek(lock_descriptor, 0, os.SEEK_SET)
        msvcrt.locking(lock_descriptor, msvcrt.LK_UNLCK, 1)

else:

    def _acquire_state_lock(lock_descriptor: int) -> None:
        fcntl.flock(lock_descriptor, fcntl.LOCK_EX)

    def _release_state_lock(lock_descriptor: int) -> None:
        fcntl.flock(lock_descriptor, fcntl.LOCK_UN)


@contextmanager
def _state_lock(path: Path) -> Iterator[None]:
    """Hold an exclusive operating-system lock on the state file's sibling lock file."""
    lock_descriptor = os.open(path.with_name(path.name + BROKER_STATE_LOCK_SUFFIX), os.O_CREAT | os.O_RDWR)
    try:
        _acquire_state_lock(lock_descriptor)
        try:
            yield
        finally:
            _release_state_lock(lock_descriptor)
    finally:
        os.close(lock_descriptor)


def _read_at(entry: object) -> float:
    if not isinstance(entry, dict):
        return float("-inf")
    read_at = entry.get("measured_at", entry.get("read_at"))
    return float(read_at) if isinstance(read_at, (int, float)) else float("-inf")


def _within_spent_ceiling(all_marks: dict[str, object], spent_ceiling: float) -> dict[str, object]:
    return {
        each_key: each_reset
        for each_key, each_reset in all_marks.items()
        if not isinstance(each_reset, (int, float)) or each_reset <= spent_ceiling
    }


def _merged_state(
    all_saved_state: dict[str, object], all_unsaved_state: dict[str, object], spent_ceiling: float
) -> dict[str, object]:
    """Combine two state documents so each writer keeps the other writer's entries.

    ::

        saved spent 1000, unsaved spent 2000              ->  spent 2000
        saved spent 9999999999, past spent_ceiling, unsaved spent 2000  ->  spent 2000

    A spent mark keeps its latest reset, a meter entry keeps its newest read,
    and the unsaved session bindings take their keys. A spent mark later than
    *spent_ceiling* is dropped from both documents first, so a mark an older
    broker wrote years out does not outrank a bounded one.
    """
    all_meters = dict(all_saved_state["meters"])
    for each_key, each_entry in all_unsaved_state["meters"].items():
        if _read_at(each_entry) >= _read_at(all_meters.get(each_key)):
            all_meters[each_key] = each_entry
    all_spent = _within_spent_ceiling(all_saved_state["spent"], spent_ceiling)
    for each_key, each_reset in _within_spent_ceiling(all_unsaved_state["spent"], spent_ceiling).items():
        saved_reset = all_spent.get(each_key)
        if not isinstance(saved_reset, (int, float)) or (isinstance(each_reset, (int, float)) and each_reset > saved_reset):
            all_spent[each_key] = each_reset
    return {"meters": all_meters, "spent": all_spent, "affinity": {**all_saved_state["affinity"], **all_unsaved_state["affinity"]}}


def _save_state(path: Path, all_state: dict[str, object]) -> None:
    """Merge the caller's state into the saved file under a lock, then refresh the caller's copy."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with _state_lock(path):
        spent_ceiling = (datetime.now(timezone.utc) + MAX_SPENT_DURATION).timestamp()
        all_state.update(_merged_state(_load_state(path), all_state, spent_ceiling))
        temporary_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, prefix="state-", suffix=BROKER_STATE_TEMP_SUFFIX, delete=False, newline="\n") as stream:
                temporary_name = stream.name
                json.dump(all_state, stream, indent=REPORT_INDENT_SPACES, sort_keys=True)
                stream.write("\n")
            retry_while_shared(path, lambda: os.replace(temporary_name, path))
        finally:
            if temporary_name is not None and os.path.exists(temporary_name):
                os.unlink(temporary_name)


def _state_key(account: Account) -> str:
    return f"{account.product.value}:{account.name}:{account.home}"


def _meter_payload(meters: Meters | None) -> dict[str, object] | None:
    if meters is None:
        return None
    return {
        "session_percent_left": meters.session_percent_left,
        "session_resets_at": utc_time_text(meters.session_resets_at),
        "weekly_percent_left": meters.weekly_percent_left,
        "weekly_resets_at": utc_time_text(meters.weekly_resets_at),
        "plan_type": meters.plan_type,
        "has_credits": meters.has_credits,
        "is_credits_unlimited": meters.is_credits_unlimited,
        "credit_balance": meters.credit_balance,
    }


def _meters_from_payload(raw_meters: object) -> Meters | None:
    if not isinstance(raw_meters, dict):
        return None
    all_percentages = (raw_meters.get("session_percent_left"), raw_meters.get("weekly_percent_left"))
    if any(each_percent is not None and not isinstance(each_percent, (int, float)) for each_percent in all_percentages):
        return None
    plan_type = raw_meters.get("plan_type")
    credit_balance = raw_meters.get("credit_balance")
    is_balance_number = isinstance(credit_balance, (int, float)) and not isinstance(credit_balance, bool)
    return Meters(
        all_percentages[0],
        parse_utc_time(raw_meters.get("session_resets_at")),
        all_percentages[1],
        parse_utc_time(raw_meters.get("weekly_resets_at")),
        plan_type if isinstance(plan_type, str) else None,
        raw_meters.get("has_credits") is True,
        raw_meters.get("is_credits_unlimited") is True,
        float(credit_balance) if is_balance_number else None,
    )


def _is_cache_current(all_cached_fields: dict[str, object], now: datetime) -> bool:
    read_at = all_cached_fields.get("read_at")
    if not isinstance(read_at, (int, float)):
        return False
    retry_at = all_cached_fields.get("retry_at")
    is_held = isinstance(retry_at, (int, float)) and now.timestamp() < retry_at
    return is_held or 0 <= now.timestamp() - read_at < METER_CACHE_SECONDS


def _read_one_account(account: Account, adapter: ProductAdapter, all_cache: dict[str, object], now: datetime) -> tuple[Reading, bool]:
    key = _state_key(account)
    raw_cached = all_cache.get(key)
    cached = raw_cached if isinstance(raw_cached, dict) else {}
    if _is_cache_current(cached, now):
        return _reading_from_entry(account, cached, now), False
    meter_read = read_meters_with_backoff(adapter.read_meters, account, now)
    entry = _cache_entry(account, meter_read, cached, now)
    all_cache[key] = entry
    return _reading_from_entry(account, entry, now), True


def _cache_entry(account: Account, meter_read: MeterRead, all_cached_fields: dict[str, object], now: datetime) -> dict[str, object]:
    """Build the state file entry for one meter read.

    ::

        good read at 20:00                              ->  the 20:00 meters, measured 20:00
        good reading at 19:20, timeout at 20:00         ->  the 19:20 meters, measured 19:20, the timeout's reason
        good reading at 19:20, HTTP 429 at 20:00        ->  the 19:20 meters, measured 19:20, retry_at 20:05
        good reading at 19:20, signed out at 20:00      ->  no meters, measured 20:00
        good Codex reading at 19:20, authentication required at 20:00  ->  no meters, measured 20:00

    A transient failure keeps the last good reading, so a timeout or a rate
    limit never erases it. A rate-limited Claude read also holds the next
    probe until ``retry_at``. A failure that carries an HTTP status keeps it
    as ``http_status``.
    """
    kept = _earlier_good_reading(all_cached_fields) if meter_read.meters is None and meter_read.is_transient else None
    if kept is not None:
        meter_payload, measured_at = kept
    else:
        meter_payload, measured_at = _meter_payload(meter_read.meters), _measured_timestamp(meter_read.meters, now)
    entry: dict[str, object] = {
        "read_at": now.timestamp(),
        "measured_at": measured_at,
        "meters": meter_payload,
        "unread_reason": meter_read.unread_reason,
    }
    if account.product is Product.CLAUDE and meter_read.rate_limit_hold_seconds is not None:
        entry["retry_at"] = now.timestamp() + meter_read.rate_limit_hold_seconds
    if meter_read.http_status is not None:
        entry["http_status"] = meter_read.http_status
    return entry


def refresh_account_reading(
    account: Account, adapter: ProductAdapter, *, all_state: dict[str, object], now: datetime
) -> Reading:
    """Read one account's meter now, past the 60-second cache, and save it to the state file.

    ::

        cached read 20 s ago, job just finished  ->  a new read at now, saved over the cached entry
        new read times out                       ->  the last good meters, with the timeout's reason

    Args:
        account: Account whose meter is read.
        adapter: The product's meter reader.
        all_state: Mutable broker state document; its meter entry is replaced.
        now: The read time.

    Returns:
        The reading the new entry gives.
    """
    key = _state_key(account)
    raw_cached = all_state["meters"].get(key)
    cached = raw_cached if isinstance(raw_cached, dict) else {}
    entry = _cache_entry(account, read_meters_with_backoff(adapter.read_meters, account, now), cached, now)
    all_state["meters"][key] = entry
    _save_state(broker_state_path(), all_state)
    return _reading_from_entry(account, entry, now)


def _reading_from_entry(account: Account, all_cached_fields: dict[str, object], now: datetime) -> Reading:
    unread_reason = all_cached_fields.get("unread_reason")
    read_meters = _meters_from_payload(all_cached_fields.get("meters"))
    kept = _last_good_meters(all_cached_fields, now) if unread_reason is not None else None
    chosen_meters = kept[0] if kept is not None else (read_meters if unread_reason is None else None)
    measured_at = all_cached_fields.get("measured_at", all_cached_fields.get("read_at"))
    measured = datetime.fromtimestamp(measured_at, timezone.utc) if isinstance(measured_at, (int, float)) else None
    retry_at = all_cached_fields.get("retry_at")
    next_probe = (
        datetime.fromtimestamp(retry_at, timezone.utc)
        if isinstance(retry_at, (int, float)) and now.timestamp() < retry_at
        else None
    )
    http_status = all_cached_fields.get("http_status")
    return Reading(
        account,
        chosen_meters,
        unread_reason if isinstance(unread_reason, str) else None,
        measured,
        next_probe,
        http_status=http_status if isinstance(http_status, int) and not isinstance(http_status, bool) else None,
    )


def _earlier_good_reading(all_cached_fields: dict[str, object]) -> tuple[dict[str, object], float] | None:
    """Return the saved meters and their measurement time, so a transient failure keeps them.

    ::

        good reading at 19:20, timeout at 20:00  ->  (the 19:20 meters, 19:20)
        no saved meters                          ->  None
    """
    raw_meters = all_cached_fields.get("meters")
    measured_at = all_cached_fields.get("measured_at", all_cached_fields.get("read_at"))
    if _meters_from_payload(raw_meters) is None or not isinstance(measured_at, (int, float)):
        return None
    return raw_meters, float(measured_at)


def _measured_timestamp(meters: Meters | None, now: datetime) -> float:
    """Return when *meters* were measured, never later than *now*.

    ::

        probe read at 12:00                      ->  12:00 (now)
        published reading read at 11:31         ->  11:31
        published reading dated 12:02 (skewed)  ->  12:00 (now)
    """
    if meters is None or meters.measured_at is None:
        return now.timestamp()
    return min(meters.measured_at, now).timestamp()


def _window_after_resets(
    percent_left: float | None, resets_at: datetime | None, window_span: timedelta, measured: datetime, now: datetime
) -> tuple[float | None, datetime | None]:
    has_reset_passed = resets_at is not None and resets_at <= now
    has_span_passed = (
        resets_at is None
        and percent_left is not None
        and percent_left < FULL_PERCENT
        and measured + window_span <= now
    )
    if not (has_reset_passed or has_span_passed):
        return percent_left, resets_at
    return (FULL_PERCENT if percent_left is not None else None), None


def _meters_after_resets(meters: Meters, measured: datetime, now: datetime) -> Meters:
    session_percent_left, session_resets_at = _window_after_resets(
        meters.session_percent_left, meters.session_resets_at, ALL_WINDOW_SPANS[SESSION_WINDOW], measured, now
    )
    weekly_percent_left, weekly_resets_at = _window_after_resets(
        meters.weekly_percent_left, meters.weekly_resets_at, ALL_WINDOW_SPANS[WEEKLY_WINDOW], measured, now
    )
    return dataclasses.replace(
        meters,
        session_percent_left=session_percent_left,
        session_resets_at=session_resets_at,
        weekly_percent_left=weekly_percent_left,
        weekly_resets_at=weekly_resets_at,
    )


def _last_good_meters(all_cached_fields: dict[str, object], now: datetime) -> tuple[Meters, float] | None:
    """Return the saved meters the broker chooses on, brought up to *now*, with their measurement time.

    ::

        timeout or HTTP 429, weekly 87% left, weekly reset in 6 days, read 40 minutes ago
            ->  (the meters, read time)
        session 3% left, its reset passed since the read
            ->  (session 100% left with no reset, the weekly window as read; read time)
        session 74% left with no reset time, read 5 hours ago
            ->  (session 100% left with no reset; read time)
        measured 5 seconds ahead of now (clock skew)                     ->  (the meters, read time)
        measured 10 minutes ahead of now                                 ->  None

    A failed meter read says nothing about the account's quota, so the last
    good reading stays the one the broker chooses on. A window whose reset
    passed since the reading starts over, so it reads 100% left with no
    reset. A window that reports some use but no reset time resets within
    one window span, ``ALL_WINDOW_SPANS``, of the reading, and reads 100%
    left once that span has passed. A measurement up to
    ``PUBLISHED_USAGE_CLOCK_SKEW_SECONDS`` ahead of *now* is clock skew, the
    same skew a published reading may carry, and the reading stays. A
    reading that proves stale ends in a usage limit, and the broker then
    marks the account spent.
    """
    measured_at = all_cached_fields.get("measured_at", all_cached_fields.get("read_at"))
    meters = _meters_from_payload(all_cached_fields.get("meters"))
    if meters is None or not isinstance(measured_at, (int, float)):
        return None
    if now.timestamp() - measured_at < -PUBLISHED_USAGE_CLOCK_SKEW_SECONDS:
        return None
    measured = datetime.fromtimestamp(measured_at, timezone.utc)
    return _meters_after_resets(meters, measured, now), measured_at


def codex_default_account() -> Account:
    """Return the account for the default Codex home, read when no roster is configured.

    ::

        CODEX_HOME "C:/work/codex-a"  ->  the home C:/work/codex-a
        CODEX_HOME unset, "" or "  "  ->  the home ~/.codex

    Returns:
        The account named ``default``. Its home is ``CODEX_HOME`` without its
        padding, or ``~/.codex`` when the variable is unset or blank.
    """
    exported_home = os.environ.get(CODEX_HOME_ENVIRONMENT_VARIABLE, "").strip()
    home = Path(exported_home or Path.home() / MAIN_CODEX_HOME_DIRECTORY_NAME).resolve()
    return Account(Product.CODEX, NO_ROSTER_ACCOUNT_NAME, home, True)


def _account_for_home(all_roster: Sequence[Account], home: Path) -> Account:
    resolved_home = home.expanduser().resolve()
    roster_account = next(
        (each_account for each_account in all_roster if os.path.normcase(each_account.home) == os.path.normcase(resolved_home)),
        None,
    )
    return roster_account or Account(Product.CODEX, resolved_home.name or NO_ROSTER_ACCOUNT_NAME, resolved_home)


def _accounts_to_read(product: Product, adapter: ProductAdapter, home: Path | None) -> Sequence[Account]:
    all_roster = adapter.load_accounts()
    if home is not None:
        return (_account_for_home(all_roster, home),)
    if product is Product.CODEX and not all_roster:
        return (codex_default_account(),)
    return all_roster


def _read_at_the_same_time(
    read_account: Callable[[Account], tuple[Reading, bool]], all_accounts: Sequence[Account]
) -> list[tuple[Reading, bool]]:
    """Read each account in its own daemon thread, and return the reads in account order.

    Python joins executor threads when it exits and leaves daemon threads, so
    Ctrl-C ends the command while a read still waits for its server. The joins
    are short because Windows delivers Ctrl-C only between two waits. An error
    no reader handles is printed by its thread, and the missing read stops the
    command.
    """
    read_by_account: dict[Account, tuple[Reading, bool]] = {}

    def _keep_read(account: Account) -> None:
        read_by_account[account] = read_account(account)

    all_threads = [
        threading.Thread(target=_keep_read, args=(each_account,), daemon=True) for each_account in all_accounts
    ]
    for each_thread in all_threads:
        each_thread.start()
    for each_thread in all_threads:
        while each_thread.is_alive():
            each_thread.join(READ_THREAD_JOIN_SECONDS)
    return [read_by_account[each_account] for each_account in all_accounts]


def read_accounts(
    product: Product,
    adapter: ProductAdapter | None = None,
    *,
    all_state: dict[str, object] | None = None,
    now: datetime | None = None,
    home: Path | None = None,
    pinned_account_digest: str | None = None,
) -> tuple[Reading, ...]:
    """Read every account's meter at the same time, with a 60-second cache.

    Args:
        product: Product whose accounts are read.
        adapter: Injected account and meter readers.
        all_state: Mutable broker state document.
        now: Clock instant used for cache age.
        home: Codex home to read alone, not the roster. A roster account
            with that home keeps its name; any other home reads as one extra account.
        pinned_account_digest: The ``account_digest`` of the one account a
            pinned job may run on, or None. When given, only the accounts with
            that digest are read, so no other account's meter is probed. When
            more than one account has it, no meter is read, since the job
            cannot run on an account the digest does not single out.

    Returns:
        Account readings in roster order. A Codex product with no roster reads
        its default home as the one account. In a Claude Code cloud session the
        Claude product gives the session's own account as the one reading, with
        no meter read and no roster read.
    """
    active = adapter or all_product_adapters[product]
    current = now or datetime.now(timezone.utc)
    if product is Product.CLAUDE and is_cloud_session():
        return (cloud_session_reading(current),)
    all_cache = all_state.get("meters", {}) if all_state is not None else {}
    all_accounts = _accounts_to_read(product, active, home)
    if pinned_account_digest is not None:
        all_accounts = [each_account for each_account in all_accounts if account_digest(each_account.name) == pinned_account_digest]
        if len(all_accounts) > 1:
            return tuple(Reading(each_account, None, AMBIGUOUS_ACCOUNT_DIGEST_UNREAD_REASON) for each_account in all_accounts)
    all_reads = _read_at_the_same_time(lambda each_account: _read_one_account(each_account, active, all_cache, current), all_accounts)
    if any(did_read for _reading, did_read in all_reads) and all_state is not None:
        _save_state(broker_state_path(), all_state)
    return tuple(reading for reading, _did_read in all_reads)


def _session_id_from_json(value: str) -> str | None:
    try:
        payload = json.loads(value)
    except json.JSONDecodeError:
        return None
    session_id = payload.get("session_id") if isinstance(payload, dict) else None
    return session_id if isinstance(session_id, str) and session_id else None


def extract_session_id_from_stdout(stdout: str) -> str | None:
    """Find a session id in JSON or newline-delimited JSON.

    Args:
        stdout: Captured command output.

    Returns:
        Session id, if present.
    """
    return _session_id_from_json(stdout.strip()) or next(
        (found for line in stdout.splitlines() if (found := _session_id_from_json(line.strip())) is not None),
        None,
    )


def _json_object(text: str) -> object:
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return None


def _is_transcript_event(candidate: object) -> bool:
    if not isinstance(candidate, dict):
        return False
    event_type = candidate.get("type")
    return isinstance(event_type, str) and event_type in ALL_TRANSCRIPT_EVENT_TYPES


def _without_undecodable_prefix(line: str) -> str:
    prefix, brace, rest = line.partition("{")
    if brace and all(not each_character.isascii() or each_character.isspace() for each_character in prefix):
        return brace + rest
    return line


def _whole_transcript_events(stdout: str) -> list[dict[str, object]] | None:
    whole_document = _json_object(stdout)
    if _is_transcript_event(whole_document):
        return [whole_document]
    if isinstance(whole_document, list) and whole_document and _is_transcript_event(whole_document[0]):
        return [each_entry for each_entry in whole_document if isinstance(each_entry, dict)]
    return None


def _is_runtime_diagnostic(line: str) -> bool:
    return RUNTIME_DIAGNOSTIC_LINE_PATTERN.match(limit_line_text(line)) is not None


def _is_skipped_trailing_line(line: str, is_stream_json: bool) -> bool:
    if _is_runtime_diagnostic(line):
        return True
    return is_stream_json and not _without_undecodable_prefix(line).startswith(JSON_OBJECT_OPENING)


def _without_trailing_diagnostics(all_lines: Sequence[str], is_stream_json: bool) -> list[str]:
    all_kept = list(all_lines)
    while all_kept and _is_skipped_trailing_line(all_kept[-1], is_stream_json):
        all_kept.pop()
    return all_kept


def requests_stream_json(all_argv: Sequence[str]) -> bool:
    """Report whether a Claude command asks the CLI for ``stream-json`` output.

    ::

        claude -p --output-format stream-json --verbose     ->  True
        claude -p --output-format=stream-json --verbose     ->  True
        claude -p --output-format stream-json --output-format json  ->  False
        claude -p --output-format json                      ->  False
        claude -p                                           ->  False

    The last ``--output-format`` the command names wins, as the CLI's option
    parser reads it. The broker builds nothing from the model's output here,
    so the model cannot make its ``text`` output read as a transcript.

    Args:
        all_argv: The command the broker runs.

    Returns:
        True when the command's last ``--output-format`` is ``stream-json``.
    """
    requested_format: str | None = None
    for each_argument, each_following in zip(all_argv, [*all_argv[1:], None]):
        if each_argument == CLAUDE_OUTPUT_FORMAT_OPTION:
            requested_format = each_following
        elif each_argument.startswith(CLAUDE_OUTPUT_FORMAT_OPTION + OPTION_VALUE_SEPARATOR):
            requested_format = each_argument.partition(OPTION_VALUE_SEPARATOR)[2]
    return requested_format == STREAM_JSON_OUTPUT_FORMAT


def _line_events(all_lines: Sequence[str], is_stream_json: bool) -> list[dict[str, object]]:
    """Return the transcript events of ``stream-json`` lines, or none when the lines are not a transcript.

    ::

        system, assistant, result                                    ->  all three
        warning, system, warning, assistant, result, warning, warning  ->  system, assistant, result
        prose, system, prose, result, prose                          ->  []
        same lines, the command asks for stream-json                 ->  system, result

    The transcript opens at the first line when that line is an event, else
    at the first ``system`` event. When the command asks for ``stream-json``
    output, ``requests_stream_json``, the CLI writes the model's text and
    tool output only inside JSON events, so after the opening every line
    that is not a transcript event is skipped, such as ``Debugger
    attached.``. Otherwise the output may be ``text``, where the model's own
    lines land raw, so after the opening only a runtime warning or
    deprecation notice, ``RUNTIME_DIAGNOSTIC_LINE_PATTERN``, and a JSON line
    that is not a transcript event are skipped; every other line but a
    cut-off last one must be an event, so a JSON line the model writes among
    its prose does not count.
    """
    all_parsed = [_json_object(_without_undecodable_prefix(each_line)) for each_line in all_lines]
    all_marked = [(_is_transcript_event(each_event), each_event) for each_event in all_parsed]
    if all_marked and all_marked[0][0]:
        return [each_event for each_is_event, each_event in all_marked if each_is_event]
    opening_index = next(
        (
            each_index
            for each_index, (each_is_event, each_event) in enumerate(all_marked)
            if each_is_event and each_event.get("type") == STREAM_OPENING_EVENT_TYPE
        ),
        None,
    )
    if opening_index is None:
        return []
    if is_stream_json:
        return [each_event for each_is_event, each_event in all_marked[opening_index:] if each_is_event]
    all_transcript = [
        (each_is_event, each_event)
        for each_line, each_parsed, (each_is_event, each_event) in zip(
            all_lines[opening_index:], all_parsed[opening_index:], all_marked[opening_index:]
        )
        if each_is_event or not (each_parsed is not None or _is_runtime_diagnostic(each_line))
    ]
    if not all(each_is_event for each_is_event, _ in all_transcript[:-1]):
        return []
    return [each_event for each_is_event, each_event in all_transcript if each_is_event]


def _reports_an_error(all_event_fields: dict[str, object]) -> bool:
    is_error = all_event_fields.get("is_error")
    if isinstance(is_error, bool):
        return is_error
    return all_event_fields.get("subtype") != SUCCESS_RESULT_SUBTYPE


def _final_text_lines(stdout: str) -> list[str]:
    all_lines = [each_line for each_line in stdout.splitlines() if each_line.strip()]
    while len(all_lines) > 1 and all_lines[-1].strip().startswith(CLI_HINT_LINE_PREFIX):
        all_lines.pop()
    all_final = all_lines[-1:]
    if all_final and _is_transcript_event(_json_object(_without_undecodable_prefix(all_final[0].strip()))):
        return []
    return all_final


def _final_report_texts(all_event_fields: dict[str, object]) -> list[str]:
    all_errors = all_event_fields.get("errors")
    all_texts = [all_event_fields.get("result"), *(all_errors if isinstance(all_errors, list) else ())]
    return [each_text for each_text in all_texts if isinstance(each_text, str)]


def _cut_off_report_texts(all_lines: Sequence[str], is_stream_json: bool) -> list[str]:
    """Return the result text of a final ``result`` event cut off before its line ends.

    ::

        '{"type": "result", "is_error": true, "result": "You\'ve hit your weekly limit · res'
            ->  ["You've hit your weekly limit · res"]
        '{"type": "result", "is_error": false, "result": "You\'ve hit'      ->  []
        '{"type": "result", "result": "done"}'  (a whole line)              ->  []

    A run stopped mid-write leaves its last ``stream-json`` line unfinished.
    The text read so far still opens with the CLI's limit message, unless the
    event already says ``"is_error": false``. Runtime warnings written after
    it, ``RUNTIME_DIAGNOSTIC_LINE_PATTERN``, are passed over, and, when the
    command asks for ``stream-json``, so is every line after it that does not
    open with ``{``.
    """
    all_reported_lines = _without_trailing_diagnostics(all_lines, is_stream_json)
    last_line = _without_undecodable_prefix(all_reported_lines[-1]) if all_reported_lines else ""
    if not last_line or _json_object(last_line) is not None:
        return []
    truncated = TRUNCATED_RESULT_EVENT_PATTERN.match(last_line)
    if truncated is None or SUCCESSFUL_RESULT_FIELD_PATTERN.search(last_line):
        return []
    escaped_text = PARTIAL_ESCAPE_PATTERN.sub("", truncated["text"])
    try:
        return [json.loads(f'"{escaped_text}"')]
    except ValueError:
        return [escaped_text]


def claude_usage_limit_report_text(stdout: str, stderr: str, *, is_stream_json: bool = False) -> str:
    """Return the parts of a Claude run's output where the CLI reports a usage limit.

    ::

        stream-json stdout, result event "You've hit your session limit"  ->  stderr and that result text
        stream-json stdout, result event with "is_error": false             ->  stderr alone
        stream-json stdout, phrase only in a tool result or assistant text  ->  stderr alone
        a warning line, then a stream-json transcript with an error result  ->  stderr and that result text
        node warnings before, inside, and after a transcript's error result  ->  stderr and that result text
        stream-json stdout whose final result line was cut off             ->  stderr and the text read so far
        stream-json stdout, "Debugger attached." inside, is_stream_json    ->  stderr and that result text
        text stdout ending "Claude AI usage limit reached|1790000000"        ->  stderr and that last line
        text stdout ending in a limit line, then "/upgrade ..."             ->  stderr and the limit line

    The CLI reports a usage limit on stderr or as the final result of the run:
    each ``result`` event of a ``json`` or ``stream-json`` transcript that
    reports an error, and the last line of output before any trailing
    slash-command hint such as ``/upgrade to increase your usage limit.``,
    unless that line is itself a transcript event. A result event reports an
    error when it carries ``"is_error": true``, or, without ``is_error``, when
    its ``subtype`` is not ``success``. A result event on its own line counts
    when the output's first line is a transcript event, or when a ``system``
    event opens a ``stream-json`` transcript. When *is_stream_json* says the
    command asked for ``stream-json`` output, every line inside that
    transcript that is not a transcript event is skipped, such as
    ``Debugger attached.``, since the CLI then writes the model's text and
    tool output only inside events. Otherwise the transcript must run, every
    line a transcript event but a cut-off last one, to the end, and inside it
    only a runtime warning or deprecation notice,
    ``RUNTIME_DIAGNOSTIC_LINE_PATTERN``, and a JSON line that is not a
    transcript event are skipped, so a JSON line the model writes into
    ``text`` output among its prose does not count. Either way warning lines
    before, inside, or after the transcript do not hide it. A final result
    line cut off mid-write gives the text read so far. The rest of a
    transcript holds the model's text and tool results, which can quote a
    usage-limit phrase from any file or command output, so they are left out.

    Args:
        stdout: The run's captured stdout.
        stderr: The run's captured stderr.
        is_stream_json: Whether the command asked for ``stream-json`` output,
            ``requests_stream_json``.

    Returns:
        The text to search for usage-limit signatures.
    """
    all_cli_texts, all_final_lines = _claude_reported_texts(stdout, stderr, is_stream_json)
    return USAGE_LIMIT_REPORT_SEPARATOR.join([*all_cli_texts, *all_final_lines])


def _claude_reported_texts(stdout: str, stderr: str, is_stream_json: bool) -> tuple[list[str], list[str]]:
    """Split the text ``claude_usage_limit_report_text`` reads into the CLI's own and the last ``text`` line.

    The first list holds stderr, each error result, and a cut-off final
    result, which only the CLI writes. The second holds the last line of
    ``text`` output, which is the model's own text unless the CLI stopped the run.
    """
    all_lines = [each_line.strip() for each_line in stdout.splitlines() if each_line.strip()]
    whole_events = _whole_transcript_events(stdout)
    all_events = whole_events if whole_events is not None else _line_events(all_lines, is_stream_json)
    all_cli_texts = [
        stderr,
        *(
            each_text
            for each_event in all_events
            if each_event.get("type") == "result" and _reports_an_error(each_event)
            for each_text in _final_report_texts(each_event)
        ),
    ]
    if whole_events is not None:
        return all_cli_texts, []
    all_cli_texts.extend(_cut_off_report_texts(all_lines, is_stream_json))
    return all_cli_texts, _final_text_lines(stdout)


def _compared_lines(all_texts: Sequence[str]) -> Iterator[str]:
    for each_text in all_texts:
        for each_line in each_text.splitlines():
            yield limit_line_text(each_line)


def claude_usage_limit_message(
    stdout: str, stderr: str, all_signatures: Sequence[str], *, is_stream_json: bool = False
) -> str | None:
    """Return the line where the Claude CLI reports a usage limit, or None.

    ::

        stderr "You've hit your weekly limit · resets Dec 9, 10am (UTC)"  ->  that line
        stderr "\\x1b[31mYou've hit your weekly limit\\x1b[0m"            ->  "You've hit your weekly limit"
        result event, "is_error": true, "You've hit your session limit"   ->  that line
        result event, "is_error": false, "You've hit your session limit"  ->  None
        stderr "You've hit your org's monthly spend limit · resets 5pm"   ->  that line
        stderr "Your org is out of usage · add funds to continue"         ->  that line
        stderr "Your seat type doesn't include usage credits"            ->  that line
        last text line "You've hit your target: all 12 tests pass"        ->  None
        last text line "You've hit your rate limit."                     ->  None
        result event, "is_error": true, "You've hit your rate limit · try again in 1m"  ->  None
        stderr "Your organization is out of usage credits for Claude Code · Add credits"  ->  that line
        stderr "You've hit your session limit_tracker threshold"          ->  None
        last text line "the service printed usage limit reached"         ->  None

    A line counts only at the start of a line of stderr or of the run's
    final result, which ``claude_usage_limit_report_text`` selects, and only
    when ``is_claude_limit_line`` reads it as a limit message: one of
    *all_signatures* as a whole limit name, or a Claude Code limit message
    with a limit name the CLI prints, ``CLAUDE_LIMIT_MESSAGE_PATTERN``, so a
    rate limit never counts. The last line of ``text`` output may be the
    model's own words, so there the message must end the line or meet a
    ``·`` or a period, ``CLAUDE_LISTED_LIMIT_MESSAGE_PATTERN``.
    ANSI color codes and a UTF-8 byte order mark before the message are
    dropped, and a typographic apostrophe reads as a plain one.

    Args:
        stdout: The run's captured stdout.
        stderr: The run's captured stderr.
        all_signatures: Case-insensitive line openings that mark a usage limit.
        is_stream_json: Whether the command asked for ``stream-json`` output,
            ``requests_stream_json``, as ``claude_usage_limit_report_text`` reads it.

    Returns:
        The first matching line, as compared, or None.
    """
    all_cli_texts, all_final_lines = _claude_reported_texts(stdout, stderr, is_stream_json)
    for each_line in _compared_lines(all_cli_texts):
        if is_claude_limit_line(each_line, all_signatures):
            return each_line
    for each_line in _compared_lines(all_final_lines):
        if is_claude_limit_line(each_line, all_signatures, is_model_written=True):
            return each_line
    return None


def claude_model_block_message(stdout: str, stderr: str, *, is_stream_json: bool = False) -> str | None:
    """Return the line where the Claude CLI refuses a model the account reaches only with usage credits.

    ::

        stderr "Opus 4.7 requires usage credits."                          ->  that line
        result event, "is_error": true, "Fable 5 requires usage credits."  ->  that line
        stderr "Opus 4.7 (1M context) requires usage credits."             ->  that line
        stderr "Claude stopped here because Fable 5 now requires usage credits. ..."  ->  that line
        stderr "The Opus model requires usage credits for this org"        ->  None
        last text line "Opus is great; it requires usage credits."         ->  None

    The account can run other models, so this is not a usage limit: the
    broker marks nothing spent and moves the job to the next account. The
    line is read where ``claude_usage_limit_message`` reads one, and counts
    when ``is_claude_model_block_line`` matches it, by the CLI's own rule,
    ``CLAUDE_MODEL_BLOCK_PATTERN``. The last line of ``text``
    output may be the model's own words, so there the whole line must be the
    refusal and the CLI's advice, ``CLAUDE_MODEL_BLOCK_LINE_PATTERN``.

    Args:
        stdout: The run's captured stdout.
        stderr: The run's captured stderr.
        is_stream_json: Whether the command asked for ``stream-json`` output,
            ``requests_stream_json``, as ``claude_usage_limit_report_text`` reads it.

    Returns:
        The first matching line, as compared, or None.
    """
    all_cli_texts, all_final_lines = _claude_reported_texts(stdout, stderr, is_stream_json)
    cli_block = next((each_line for each_line in _compared_lines(all_cli_texts) if is_claude_model_block_line(each_line)), None)
    if cli_block is not None:
        return cli_block
    return next(
        (
            each_line
            for each_line in _compared_lines(all_final_lines)
            if is_claude_model_block_line(each_line, is_whole_line_only=True)
        ),
        None,
    )


def claude_sign_in_failure_message(stdout: str, stderr: str, *, is_stream_json: bool = False) -> str | None:
    """Return the line where the Claude CLI refuses the account's sign-in, or None.

    ::

        stderr "Not logged in · Please run /login"                              ->  that line
        result event, "is_error": true, "Failed to authenticate. API Error: 401 ..."  ->  that line
        stderr 'MCP server "github": SSE error: authorization failed (HTTP 401)'  ->  None
        stderr "PostToolUse hook printed: the deploy stored token expired"      ->  None
        last text line "Not logged in · Please run /login"                      ->  None

    A line counts only where ``claude_usage_limit_message`` reads the CLI's
    own lines, stderr and each error result, and only when it opens with
    ``CLAUDE_SIGN_IN_FAILURE_PATTERN``, so the same words an MCP server, a
    hook, or the model writes elsewhere in a line do not mark the account.

    Args:
        stdout: The run's captured stdout.
        stderr: The run's captured stderr.
        is_stream_json: Whether the command asked for ``stream-json`` output,
            ``requests_stream_json``, as ``claude_usage_limit_report_text`` reads it.

    Returns:
        The first matching line, as compared, or None.
    """
    all_cli_texts, _ = _claude_reported_texts(stdout, stderr, is_stream_json)
    return next(
        (each_line for each_line in _compared_lines(all_cli_texts) if CLAUDE_SIGN_IN_FAILURE_PATTERN.match(each_line)),
        None,
    )


def _codex_failure_message(all_event_fields: dict[str, object]) -> str | None:
    if all_event_fields.get("type") not in ALL_CODEX_FAILURE_EVENT_TYPES:
        return None
    error_fields = all_event_fields.get("error")
    message = error_fields.get("message") if isinstance(error_fields, dict) else all_event_fields.get("message")
    return message if isinstance(message, str) else None


def _without_codex_error_prefix(line_text: str) -> str:
    if line_text.casefold().startswith(CODEX_ERROR_LINE_PREFIX):
        return line_text[len(CODEX_ERROR_LINE_PREFIX):].strip()
    return line_text


def _codex_error_line_message(line: str) -> str | None:
    line_text = limit_line_text(line)
    if not line_text.casefold().startswith(CODEX_ERROR_LINE_PREFIX):
        return None
    return _without_codex_error_prefix(line_text)


def _codex_lines_after_transcript(stderr: str) -> list[str]:
    all_lines = stderr.splitlines()
    last_header_index = max(
        (
            each_index
            for each_index, each_line in enumerate(all_lines)
            if limit_line_text(each_line).casefold() in ALL_CODEX_TRANSCRIPT_SECTION_HEADERS
        ),
        default=-1,
    )
    return all_lines[last_header_index + 1:]


def _codex_stream_events(stdout: str) -> list[dict[str, object]]:
    all_lines = [each_line.strip() for each_line in stdout.splitlines() if each_line.strip()]
    all_events = [_json_object(each_line) for each_line in all_lines]
    if not all_events or not isinstance(all_events[0], dict) or all_events[0].get("type") != CODEX_STREAM_OPENING_EVENT_TYPE:
        return []
    return [each_event for each_event in all_events if isinstance(each_event, dict)]


def codex_usage_limit_message(stdout: str, stderr: str, all_signatures: Sequence[str]) -> str | None:
    """Return the line where the Codex CLI reports quota exhaustion, or None.

    ::

        stderr "ERROR: You've hit your usage limit. Try again at 3:00 PM."  ->  "You've hit your usage limit. Try again at 3:00 PM."
        stdout event {"type": "turn.failed", "error": {"message": "You're out of credits. ..."}}
                                                                             ->  "You're out of credits. ..."
        stderr "ERROR: exceeded retry limit, last status: 429 Too Many Requests"  ->  None
        stderr "You've hit your usage limit." without "ERROR:"              ->  None
        stderr "ERROR: You've hit your usage limit.", then "ERROR: stream disconnected"  ->  None
        stdout text "I added a rate limit to the API handler."              ->  None

    Codex reports a run's failure on stderr, as ``ERROR: <message>``, and in
    ``--json`` output as an ``error`` or ``turn.failed`` event. A stderr line
    counts only when it opens with ``ERROR:``, after any ANSI color codes or
    byte order mark, since ``codex exec`` also writes the model's transcript
    to stderr. Only the lines after the last transcript section header,
    such as ``codex`` or ``exec`` alone on a line, are read, so a command's
    output the transcript echoes, followed by more of the model's turn, does
    not count. Of those lines, only the last ``ERROR:`` line is the run's
    own failure, so an ``ERROR:`` quota line a command printed, followed by
    the CLI's ``ERROR:`` line for a different failure, does not count. An
    echoed quota line that is itself the last ``ERROR:`` line, when the run
    ends without an ``ERROR:`` line of its own, still counts: the text format
    gives no mark that tells it from the CLI's own line. Stdout is read as
    events only when its first line is the ``thread.started`` event that
    opens ``--json`` output, since other stdout
    is the model's final message. A signature matches only at the start of
    such an error line, after its prefix, or of such an event message. The
    model's own text is never scanned, so a run whose model writes about a
    rate limit or a quota, or prints a line shaped like an event, is not a
    quota refusal.

    Args:
        stdout: The run's captured stdout.
        stderr: The run's captured stderr.
        all_signatures: Case-insensitive line openings that mark a quota refusal.

    Returns:
        The first matching line, as compared, or None.
    """
    all_error_lines = [
        each_message
        for each_line in _codex_lines_after_transcript(stderr)
        if (each_message := _codex_error_line_message(each_line)) is not None
    ]
    all_event_messages = (_codex_failure_message(each_event) for each_event in _codex_stream_events(stdout))
    all_reported = [
        *all_error_lines[-1:],
        *(_without_codex_error_prefix(limit_line_text(each_message)) for each_message in all_event_messages if each_message),
    ]
    for each_line in all_reported:
        if opens_with_signature(each_line, all_signatures):
            return each_line
    return None


def _resume_id(all_argv: Sequence[str]) -> str | None:
    for each_index, each_argument in enumerate(all_argv):
        if each_argument == "--resume" and each_index + 1 < len(all_argv):
            candidate = all_argv[each_index + 1]
            return candidate if candidate and not candidate.startswith("-") else None
    return None


def _resolve_command(all_argv: Sequence[str]) -> list[str]:
    command_name, *all_arguments = all_argv
    resolved_command = shutil.which(command_name)
    if resolved_command is None and not os.path.dirname(command_name):
        raise FileNotFoundError(errno.ENOENT, "command not found on PATH", command_name)
    launched_command = resolved_command or command_name
    _refuse_batch_file_shell_metacharacters(launched_command, all_arguments)
    return [launched_command, *all_arguments]


def _refuse_batch_file_shell_metacharacters(launched_command: str, all_arguments: Sequence[str]) -> None:
    if os.path.splitext(launched_command)[1].casefold() not in ALL_BATCH_FILE_EXTENSIONS:
        return
    shell_parsed_argument = next(
        (
            each_argument
            for each_argument in all_arguments
            if any(each_character in CMD_SHELL_METACHARACTERS for each_character in each_argument)
        ),
        None,
    )
    if shell_parsed_argument is None:
        return
    raise OSError(
        errno.EINVAL,
        f"cmd.exe would parse the batch file argument {shell_parsed_argument!r}; send that text on stdin",
        launched_command,
    )


def _run_captured_subprocess(all_argv: Sequence[str], **options: object) -> subprocess.CompletedProcess[str]:
    encoding = str(options.get("encoding") or "utf-8")
    errors = str(options.get("errors") or "replace")
    stdin_bytes = options.get("input")
    live_log = options.get("live_log")
    stdout_target = open(live_log, "w+b") if live_log is not None else tempfile.TemporaryFile()
    with stdout_target as stdout_file, tempfile.TemporaryFile() as stderr_file:
        with subprocess.Popen(
            _resolve_command(all_argv),
            stdin=subprocess.PIPE if stdin_bytes is not None else None,
            stdout=stdout_file,
            stderr=stderr_file,
            env=options.get("env"),
            cwd=options.get("cwd"),
            start_new_session=_process_tree_kill.should_start_new_session(),
        ) as process:
            try:
                process.communicate(input=stdin_bytes, timeout=options.get("timeout"))
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                _process_tree_kill.terminate_process_tree(process)
                process.wait()
                raise
        stdout_file.seek(0)
        stderr_file.seek(0)
        stdout = stdout_file.read().decode(encoding, errors).replace("\r\n", "\n").replace("\r", "\n")
        stderr = stderr_file.read().decode(encoding, errors).replace("\r\n", "\n").replace("\r", "\n")
    return subprocess.CompletedProcess(list(all_argv), process.returncode, stdout, stderr)


subprocess_runner: SubprocessRunner = _run_captured_subprocess
_subprocess_runner_lock = threading.Lock()


@contextmanager
def override_subprocess_runner(runner: SubprocessRunner) -> Iterator[SubprocessRunner]:
    """Replace the captured subprocess runner within a context.

    Args:
        runner: Replacement runner.

    Yields:
        Runner that was active before replacement.
    """
    global subprocess_runner
    with _subprocess_runner_lock:
        previous = subprocess_runner
        subprocess_runner = runner
        try:
            yield previous
        finally:
            subprocess_runner = previous
