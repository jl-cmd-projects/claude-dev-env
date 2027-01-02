"""Probe Claude account usage meters for the account broker."""

from __future__ import annotations

import http.client
import importlib.util
import json
import sys
import threading
import urllib.error
from dataclasses import dataclass
from datetime import datetime
from http import HTTPStatus
from pathlib import Path
from types import ModuleType
from typing import Callable

from dev_env_scripts_constants.claude_chain_usage_constants import (
    CREDENTIALS_OAUTH_SECTION_KEY,
    CREDENTIALS_REFRESH_TOKEN_KEY,
    NO_ACCESS_TOKEN_ERROR_TEMPLATE,
    RESOLVE_USAGE_WINDOW_FILENAME,
    RESOLVE_USAGE_WINDOW_MISSING_ERROR_TEMPLATE,
    RESOLVE_USAGE_WINDOW_MODULE_NAME,
    USAGE_PAUSE_AGENTS_HOME_DIRECTORY_NAME,
    USAGE_PAUSE_SCRIPTS_DIRECTORY_NAME,
    USAGE_PAUSE_SKILL_DIRECTORY_NAME,
    USAGE_PAUSE_SKILL_NAME,
    USAGE_PROBE_FAILED_ERROR_TEMPLATE,
)


class WeeklyUtilizationProbeError(Exception):
    """Raised when an account's usage meters cannot be measured."""


class ClaudeSignedOutError(WeeklyUtilizationProbeError):
    """Raised when an account has no usable token and no way to get one, so a retry cannot help."""


def _usage_pause_scripts_directory(module_file: Path) -> Path:
    """Return the usage-pause scripts directory beside this scripts tree.

    ::

        packages/claude-dev-env/scripts/x.py  ->  packages/claude-dev-env/.agents/skills/usage-pause/scripts
        ~/.claude/scripts/x.py (link)         ->  ~/.agents/skills/usage-pause/scripts

    The installer links ~/.claude/scripts to ~/.agents/scripts, so the
    resolved scripts tree already sits inside the agents home.

    Args:
        module_file: Path of a module inside the scripts tree.

    Returns:
        The directory that holds the usage-pause resolver.
    """
    package_root = module_file.resolve().parent.parent
    agents_home = (
        package_root
        if package_root.name.endswith(USAGE_PAUSE_AGENTS_HOME_DIRECTORY_NAME)
        else package_root / USAGE_PAUSE_AGENTS_HOME_DIRECTORY_NAME
    )
    return (
        agents_home
        / USAGE_PAUSE_SKILL_DIRECTORY_NAME
        / USAGE_PAUSE_SKILL_NAME
        / USAGE_PAUSE_SCRIPTS_DIRECTORY_NAME
    )


def _discard_sys_path_entry(path_text: str) -> None:
    if path_text in sys.path:
        sys.path.remove(path_text)


_resolver_load_lock = threading.Lock()


def _load_resolve_usage_window_module() -> ModuleType:
    with _resolver_load_lock:
        return _loaded_resolver()


def _loaded_resolver() -> ModuleType:
    already_loaded = sys.modules.get(RESOLVE_USAGE_WINDOW_MODULE_NAME)
    if already_loaded is not None:
        return already_loaded
    scripts_directory = _usage_pause_scripts_directory(Path(__file__))
    module_path = scripts_directory / RESOLVE_USAGE_WINDOW_FILENAME
    if not module_path.is_file():
        raise WeeklyUtilizationProbeError(
            RESOLVE_USAGE_WINDOW_MISSING_ERROR_TEMPLATE.format(module_path=module_path)
        )
    scripts_directory_text = str(scripts_directory)
    was_path_inserted = False
    if scripts_directory_text not in sys.path:
        sys.path.insert(0, scripts_directory_text)
        was_path_inserted = True
    is_module_ready = False
    try:
        module_specification = importlib.util.spec_from_file_location(
            RESOLVE_USAGE_WINDOW_MODULE_NAME, module_path
        )
        if module_specification is None or module_specification.loader is None:
            raise WeeklyUtilizationProbeError(
                RESOLVE_USAGE_WINDOW_MISSING_ERROR_TEMPLATE.format(module_path=module_path)
            )
        loaded_module = importlib.util.module_from_spec(module_specification)
        sys.modules[RESOLVE_USAGE_WINDOW_MODULE_NAME] = loaded_module
        module_specification.loader.exec_module(loaded_module)
        is_module_ready = True
    finally:
        if not is_module_ready:
            sys.modules.pop(RESOLVE_USAGE_WINDOW_MODULE_NAME, None)
        if was_path_inserted:
            _discard_sys_path_entry(scripts_directory_text)
    return loaded_module


@dataclass(frozen=True)
class AccountUsageMeters:
    """An account's short and weekly utilization and reset times."""

    session_utilization: float | None
    session_resets_at: datetime | None
    weekly_utilization: float | None
    weekly_resets_at: datetime | None


def _holds_refresh_token(credentials_path: Path) -> bool:
    """Report whether a credential file holds a refresh token the CLI can renew a login from.

    Args:
        credentials_path: The account's CLI credential file.

    Returns:
        True when the file's OAuth section carries a non-empty refresh token.
    """
    try:
        credentials_payload = json.loads(credentials_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    oauth_section = credentials_payload.get(CREDENTIALS_OAUTH_SECTION_KEY) if isinstance(credentials_payload, dict) else None
    refresh_token = oauth_section.get(CREDENTIALS_REFRESH_TOKEN_KEY) if isinstance(oauth_section, dict) else None
    return isinstance(refresh_token, str) and bool(refresh_token)


def _read_access_token(
    usage_window_resolver: ModuleType,
    credentials_path: Path,
    now: datetime,
    refresh_login: Callable[[Path], object] | None = None,
) -> str | None:
    """Return the bearer token that reads one account's meters.

    ::

        credential file holds a token                ->  that token
        token expired, refresh_login saves a new one ->  the new token
        no token and no refresh token (signed out)   ->  no refresh_login call
        no token, the session's own credential path  ->  the session ingress token
        no token, another account's credential path  ->  None

    A cloud session has no credential file, only the ingress token, and that
    token belongs to the account the session runs on.

    Args:
        usage_window_resolver: The loaded usage-pause resolver module.
        credentials_path: The account's CLI credential file.
        now: The current time, for the token expiry check.
        refresh_login: Called with the account home when the stored token is
            unusable, so a fresh token can be saved before one more read.

    Returns:
        A bearer token, or None when the account has none.
    """
    file_token = usage_window_resolver.read_oauth_access_token(credentials_path, now)
    if file_token is not None:
        return file_token
    if refresh_login is not None and _holds_refresh_token(credentials_path):
        refresh_login(credentials_path.parent)
        refreshed_token = usage_window_resolver.read_oauth_access_token(credentials_path, datetime.now().astimezone())
        if refreshed_token is not None:
            return refreshed_token
    session_credentials_path = usage_window_resolver.default_credentials_path()
    if credentials_path.resolve() != session_credentials_path.resolve():
        return None
    return usage_window_resolver.read_session_ingress_token()


def _token_after_refused_read(
    usage_window_resolver: ModuleType,
    credentials_path: Path,
    refused_token: str,
    refusal: urllib.error.HTTPError,
    refresh_login: Callable[[Path], object] | None,
) -> str | None:
    """Return a new token after the usage endpoint refused an unexpired one with HTTP 401, or None.

    ::

        HTTP 401, refresh token on file, refresh_login saves a new token  ->  the new token
        HTTP 401, refresh_login leaves the same token                     ->  None
        HTTP 401, no refresh token on file                                ->  None, no refresh_login call
        HTTP 403                                                          ->  None, no refresh_login call

    A 401 says the endpoint refuses the token itself, such as one revoked
    before its expiry, so one refresh can fix it. A 403 says the account may
    not read the meter, which a new token does not change, so it is left to
    the caller as a refused sign-in.

    Args:
        usage_window_resolver: The loaded usage-pause resolver module.
        credentials_path: The account's CLI credential file.
        refused_token: The token the endpoint refused.
        refusal: The endpoint's refusal.
        refresh_login: Called with the account home to renew the login.

    Returns:
        A token other than *refused_token* that the credential file now holds, or None.
    """
    if (
        refusal.code != HTTPStatus.UNAUTHORIZED
        or refresh_login is None
        or not _holds_refresh_token(credentials_path)
    ):
        return None
    refresh_login(credentials_path.parent)
    refreshed_token = usage_window_resolver.read_oauth_access_token(credentials_path, datetime.now().astimezone())
    return refreshed_token if refreshed_token is not None and refreshed_token != refused_token else None


def _fetch_account_usage_payload(
    usage_window_resolver: ModuleType,
    credentials_path: Path,
    refresh_login: Callable[[Path], object] | None,
) -> dict[str, object]:
    now = datetime.now().astimezone()
    try:
        access_token = _read_access_token(usage_window_resolver, credentials_path, now, refresh_login)
        if access_token is None:
            raise ClaudeSignedOutError(
                NO_ACCESS_TOKEN_ERROR_TEMPLATE.format(credentials_path=credentials_path)
            )
        try:
            return usage_window_resolver._fetch_usage_payload(access_token)
        except urllib.error.HTTPError as refusal:
            refreshed_token = _token_after_refused_read(
                usage_window_resolver, credentials_path, access_token, refusal, refresh_login
            )
            if refreshed_token is None:
                raise
            return usage_window_resolver._fetch_usage_payload(refreshed_token)
    except WeeklyUtilizationProbeError:
        raise
    except (
        urllib.error.URLError,
        http.client.HTTPException,
        TimeoutError,
        OSError,
        ValueError,
    ) as probe_error:
        raise WeeklyUtilizationProbeError(
            USAGE_PROBE_FAILED_ERROR_TEMPLATE.format(error=probe_error)
        ) from probe_error


def probe_account_meters(
    credentials_path: Path, refresh_login: Callable[[Path], object] | None = None
) -> AccountUsageMeters:
    """Read short and weekly usage meters for one account.

    Args:
        credentials_path: The account's CLI credential file.
        refresh_login: Called with the account home when the stored token is
            unusable, or when the usage endpoint refuses an unexpired token
            with HTTP 401, before one more token read and, after a 401, one
            more meter read with the new token. An HTTP 403 gets no refresh.

    Returns:
        The account's meters.
    """
    usage_window_resolver = _load_resolve_usage_window_module()
    usage_payload = _fetch_account_usage_payload(usage_window_resolver, credentials_path, refresh_login)
    usage_windows = usage_window_resolver.extract_usage_windows(usage_payload)
    return AccountUsageMeters(
        session_utilization=usage_windows.session_utilization,
        session_resets_at=usage_windows.session_resets_at,
        weekly_utilization=usage_windows.weekly_utilization,
        weekly_resets_at=usage_windows.weekly_resets_at,
    )
