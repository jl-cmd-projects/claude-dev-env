#!/usr/bin/env python3
"""Report whether the account running the project spends faster than its windows reset.

::

    python usage_pace.py
    {"over_pace": true, "checked_at": "2026-09-29T13:57:40+00:00",
     "windows": [{"window": "five_hour", "used_percent": 3.0,
                  "elapsed_percent": 2.6, "resets_at": "...", "over_pace": false},
                 {"window": "seven_day", "used_percent": 93.0,
                  "elapsed_percent": 39.3, "resets_at": "...", "over_pace": true}]}

A window is over pace when at least 10% of it has elapsed and its used percent
exceeds the percent already elapsed. The floor keeps a window's first minutes,
where any spend outruns the clock, from reading as over pace. The account is
over pace when any window is. An account with only a weekly window reports
``five_hour`` as null or leaves it out, and the verdict then covers the weekly
window alone. The script reads the OAuth usage endpoint with the session
ingress bearer token, or, when no ingress token file is named, the Claude Code
OAuth access token in the credential file under ``CLAUDE_CONFIG_DIR``. With no
config directory named, it reads the ``.claude*`` home signed in as the account
``CLAUDE_CODE_ACCOUNT_UUID`` names, else the home directory's ``.claude``. When that probe is unreadable, the
account's fresh reading under ``CLAUDE_USAGE_READINGS_DIR`` stands in. It is the same probe the usage-pause skill's
``resolve_usage_window.py`` uses. It never prints or stores the token.

Exit codes: 0 over pace, 1 under pace, 2 unreadable. ``--payload-file`` and
``--now`` replace the live probe and the clock for a deterministic run.
"""

from __future__ import annotations

import argparse
import json
import os
import ssl
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)

from hooks_constants.usage_pace_constants import (
    ALL_OPTIONAL_WINDOW_NAMES,
    ALL_RATE_WINDOW_LENGTHS,
    ACCOUNT_HOME_GLOB,
    ACCOUNT_PROFILE_FILE_NAME,
    ACCOUNT_PROFILE_SECTION_KEY,
    ACCOUNT_PROFILE_UUID_KEY,
    ANTHROPIC_BETA_HEADER,
    AUTHORIZATION_HEADER,
    BEARER_PREFIX,
    CONFIG_DIR_ENV_VAR,
    CONTAINER_PROXY_CA_BUNDLE_PATH,
    CONTENT_TYPE_HEADER_NAME,
    CONTENT_TYPE_JSON,
    CLI_LOGIN_ACCESS_FIELD_KEY,
    CLI_LOGIN_FILE_NAME,
    CLI_LOGIN_SECTION_KEY,
    DEFAULT_CONFIG_DIRECTORY_NAME,
    EXIT_CODE_OVER_PACE,
    EXIT_CODE_UNDER_PACE,
    EXIT_CODE_UNREADABLE,
    INGRESS_BEARER_FILE_ENV_VAR,
    ISO_UTC_OFFSET,
    ISO_UTC_SUFFIX,
    MINIMUM_ELAPSED_PERCENT_FOR_PACE,
    PERCENT_DECIMAL_PLACES,
    PERCENT_SCALE,
    PROBE_TIMEOUT_SECONDS,
    PROFILES_ROOT_DIRECTORY_NAME,
    PROFILES_ROOT_ENV_VAR,
    ALL_PUBLISHED_METER_KEYS_BY_WINDOW,
    PUBLISHED_ACCOUNT_NAME_KEY,
    PUBLISHED_ACCOUNTS_KEY,
    PUBLISHED_MAIN_ACCOUNT_NAME,
    PUBLISHED_METERS_KEY,
    PUBLISHED_READ_AT_KEY,
    PUBLISHED_READING_CLOCK_SKEW,
    PUBLISHED_READING_MAXIMUM_AGE,
    PUBLISHED_READINGS_DIRECTORY_ENV_VAR,
    PUBLISHED_READINGS_FILE_PATTERN,
    RESETS_AT_KEY,
    RESULT_KEY_CHECKED_AT,
    RESULT_KEY_ERROR,
    RESULT_KEY_OVER_PACE,
    RESULT_KEY_WINDOWS,
    SESSION_ACCOUNT_UUID_ENV_VAR,
    SSL_CERT_FILE_ENV_VAR,
    USAGE_BETA_VALUE,
    USAGE_ENDPOINT_URL,
    UTILIZATION_KEY,
    WINDOW_KEY_ELAPSED_PERCENT,
    WINDOW_KEY_NAME,
    WINDOW_KEY_OVER_PACE,
    WINDOW_KEY_RESETS_AT,
    WINDOW_KEY_USED_PERCENT,
)


class UsageUnreadable(Exception):
    """The usage meters could not be read, so the pace is unknown."""


@dataclass(frozen=True)
class WindowPace:
    """One rate window's spend against the time it has run.

    Attributes:
        name: The usage bucket key, such as ``five_hour``.
        used_percent: Percent of the window's allowance spent.
        elapsed_percent: Percent of the window's length already passed.
        resets_at: When the window resets.
    """

    name: str
    used_percent: float
    elapsed_percent: float
    resets_at: datetime

    @property
    def over_pace(self) -> bool:
        """True when spend runs ahead of the clock past the window's opening stretch.

        ::

            elapsed 2.6%,  used 3.0%   -> False  (under the 10% floor)
            elapsed 39.3%, used 93.0%  -> True
            elapsed 39.3%, used 20.0%  -> False
        """
        return (
            self.elapsed_percent >= MINIMUM_ELAPSED_PERCENT_FOR_PACE
            and self.used_percent > self.elapsed_percent
        )


def _parse_resets_at(raw_resets_at: object, window_name: str) -> datetime:
    if not isinstance(raw_resets_at, str):
        raise UsageUnreadable(f"{window_name} has no resets_at time")
    try:
        parsed = datetime.fromisoformat(raw_resets_at.replace(ISO_UTC_SUFFIX, ISO_UTC_OFFSET))
    except ValueError as parse_error:
        raise UsageUnreadable(f"{window_name} resets_at is unreadable") from parse_error
    if parsed.tzinfo is None:
        raise UsageUnreadable(f"{window_name} resets_at carries no time zone")
    return parsed


def _read_utilization(all_bucket_fields: dict[object, object], window_name: str) -> float:
    raw_utilization = all_bucket_fields.get(UTILIZATION_KEY)
    if isinstance(raw_utilization, bool) or not isinstance(raw_utilization, (int, float)):
        raise UsageUnreadable(f"{window_name} has no utilization number")
    return float(raw_utilization)


def _elapsed_percent(window_length: timedelta, resets_at: datetime, now: datetime) -> float:
    elapsed_fraction = (now - (resets_at - window_length)) / window_length
    clamped_elapsed_fraction = min(max(elapsed_fraction, 0.0), 1.0)
    return round(clamped_elapsed_fraction * PERCENT_SCALE, PERCENT_DECIMAL_PLACES)


def measure_window_pace(
    window_name: str, window_length: timedelta, bucket: object, now: datetime
) -> WindowPace:
    """Measure one usage bucket's spend against its elapsed time.

    ::

        five_hour, 5h, {"utilization": 3.0, "resets_at": 18:50Z}, now 13:58Z
        -> WindowPace("five_hour", 3.0, 2.7, 18:50Z)   over pace

    Elapsed time counts from one window length before the reset, clamped to 0-100.

    Args:
        window_name: The usage bucket key.
        window_length: How long the window runs.
        bucket: The bucket object from the usage response.
        now: The time the pace is measured at.

    Raises:
        UsageUnreadable: The bucket, its utilization, or its reset is unreadable.
    """
    if not isinstance(bucket, dict):
        raise UsageUnreadable(f"usage response has no {window_name} window")
    resets_at = _parse_resets_at(bucket.get(RESETS_AT_KEY), window_name)
    return WindowPace(
        name=window_name,
        used_percent=_read_utilization(bucket, window_name),
        elapsed_percent=_elapsed_percent(window_length, resets_at, now),
        resets_at=resets_at,
    )


def measure_account_pace(
    all_usage_buckets: dict[str, object], now: datetime
) -> list[WindowPace]:
    """Measure every rate window the account has.

    ::

        {"five_hour": None, "seven_day": {...}}  -> [seven_day]
        {"five_hour": {...}, "seven_day": {...}} -> [five_hour, seven_day]

    The five-hour window is optional because accounts with only a weekly
    window report it as null or leave it out. The weekly window is required.

    Args:
        all_usage_buckets: The decoded usage response body.
        now: The time the pace is measured at.

    Returns:
        One WindowPace per rate window the account has, five-hour first.

    Raises:
        UsageUnreadable: A required window is missing, or a window that is
            present is unreadable.
    """
    all_window_paces: list[WindowPace] = []
    for each_name, each_length in ALL_RATE_WINDOW_LENGTHS:
        each_bucket = all_usage_buckets.get(each_name)
        if each_bucket is None and each_name in ALL_OPTIONAL_WINDOW_NAMES:
            continue
        all_window_paces.append(measure_window_pace(each_name, each_length, each_bucket, now))
    return all_window_paces


def build_verdict(
    all_window_paces: list[WindowPace], now: datetime
) -> dict[str, object]:
    """Assemble the JSON verdict for a set of measured windows.

    Args:
        all_window_paces: The measured windows.
        now: The time the pace was measured at.

    Returns:
        The verdict mapping: the account-level flag, the check time, and
        each window's percents, reset time, and flag.
    """
    return {
        RESULT_KEY_OVER_PACE: any(
            each_pace.over_pace for each_pace in all_window_paces
        ),
        RESULT_KEY_CHECKED_AT: now.isoformat(),
        RESULT_KEY_WINDOWS: [
            {
                WINDOW_KEY_NAME: each_pace.name,
                WINDOW_KEY_USED_PERCENT: each_pace.used_percent,
                WINDOW_KEY_ELAPSED_PERCENT: each_pace.elapsed_percent,
                WINDOW_KEY_RESETS_AT: each_pace.resets_at.isoformat(),
                WINDOW_KEY_OVER_PACE: each_pace.over_pace,
            }
            for each_pace in all_window_paces
        ],
    }


def _read_session_ingress_bearer() -> str:
    configured_path = os.environ.get(INGRESS_BEARER_FILE_ENV_VAR)
    if not configured_path:
        return _read_cli_credentials_bearer()
    try:
        file_text = Path(configured_path).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError) as read_error:
        raise UsageUnreadable("session ingress token file is unreadable") from read_error
    if not file_text:
        raise UsageUnreadable("session ingress token file is empty")
    return file_text


def _account_uuid_of(config_home: Path) -> str | None:
    all_profile_paths = [config_home / ACCOUNT_PROFILE_FILE_NAME]
    if config_home == Path.home() / DEFAULT_CONFIG_DIRECTORY_NAME:
        all_profile_paths.insert(0, Path.home() / ACCOUNT_PROFILE_FILE_NAME)
    for each_profile_path in all_profile_paths:
        try:
            decoded = json.loads(each_profile_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        account_section = decoded.get(ACCOUNT_PROFILE_SECTION_KEY) if isinstance(decoded, dict) else None
        account_uuid = account_section.get(ACCOUNT_PROFILE_UUID_KEY) if isinstance(account_section, dict) else None
        if isinstance(account_uuid, str):
            return account_uuid
    return None


def _active_session_config_home() -> Path:
    """Return the Claude config home signed in as the account the active session runs on.

    ::

        CLAUDE_CONFIG_DIR=/homes/ev                          -> /homes/ev
        no config dir, no CLAUDE_CODE_ACCOUNT_UUID           -> ~/.claude
        no config dir, account uuid of ~/.claude-editor      -> ~/.claude-editor
        no config dir, account uuid of ~/.claude-profiles/ev -> ~/.claude-profiles/ev
        no config dir, account uuid no home is signed in as  -> UsageUnreadable

    A desktop session signs in through its host and leaves ``CLAUDE_CONFIG_DIR``
    unset, so the default home can hold a different account's login. The homes
    searched are the default home, each ``~/.claude*`` folder, and each profile
    under the profiles root ``LLM_SETTINGS_PROFILES_ROOT`` names, else under
    ``~/.claude-profiles``.
    """
    config_directory = os.environ.get(CONFIG_DIR_ENV_VAR)
    if config_directory:
        return Path(config_directory)
    default_home = Path.home() / DEFAULT_CONFIG_DIRECTORY_NAME
    session_account_uuid = os.environ.get(SESSION_ACCOUNT_UUID_ENV_VAR)
    if not session_account_uuid:
        return default_home
    profiles_root_text = os.environ.get(PROFILES_ROOT_ENV_VAR)
    profiles_root = Path(profiles_root_text) if profiles_root_text else Path.home() / PROFILES_ROOT_DIRECTORY_NAME
    all_legacy_homes = sorted(
        each_home
        for each_home in Path.home().glob(ACCOUNT_HOME_GLOB)
        if each_home.is_dir() and each_home != default_home
    )
    all_profile_homes = (
        sorted(each_home for each_home in profiles_root.iterdir() if each_home.is_dir())
        if profiles_root.is_dir()
        else []
    )
    for each_home in (default_home, *all_legacy_homes, *all_profile_homes):
        if (each_home / CLI_LOGIN_FILE_NAME).is_file() and _account_uuid_of(each_home) == session_account_uuid:
            return each_home
    raise UsageUnreadable("no Claude config home is signed in as the active session's account")


def _credentials_file_path() -> Path:
    return _active_session_config_home() / CLI_LOGIN_FILE_NAME


def _read_cli_credentials_bearer() -> str:
    try:
        decoded = json.loads(_credentials_file_path().read_text(encoding="utf-8"))
    except (OSError, ValueError) as read_error:
        raise UsageUnreadable(
            f"{INGRESS_BEARER_FILE_ENV_VAR} is unset and the CLI credential file is unreadable"
        ) from read_error
    oauth_section = decoded.get(CLI_LOGIN_SECTION_KEY) if isinstance(decoded, dict) else None
    access_token = oauth_section.get(CLI_LOGIN_ACCESS_FIELD_KEY) if isinstance(oauth_section, dict) else None
    if not isinstance(access_token, str) or not access_token.strip():
        raise UsageUnreadable("the CLI credential file holds no OAuth access token")
    return access_token.strip()


def _certificate_context() -> ssl.SSLContext:
    named_bundle = os.environ.get(SSL_CERT_FILE_ENV_VAR)
    if named_bundle:
        return ssl.create_default_context(cafile=named_bundle)
    if Path(CONTAINER_PROXY_CA_BUNDLE_PATH).is_file():
        return ssl.create_default_context(cafile=CONTAINER_PROXY_CA_BUNDLE_PATH)
    return ssl.create_default_context()


def _build_usage_request() -> urllib.request.Request:
    return urllib.request.Request(
        USAGE_ENDPOINT_URL,
        headers={
            AUTHORIZATION_HEADER: f"{BEARER_PREFIX}{_read_session_ingress_bearer()}",
            ANTHROPIC_BETA_HEADER: USAGE_BETA_VALUE,
            CONTENT_TYPE_HEADER_NAME: CONTENT_TYPE_JSON,
        },
    )


def _published_account_names() -> set[str]:
    if os.environ.get(INGRESS_BEARER_FILE_ENV_VAR):
        return set()
    try:
        config_home = _active_session_config_home()
    except UsageUnreadable:
        return set()
    folder_name = config_home.name.casefold()
    if config_home == Path.home() / DEFAULT_CONFIG_DIRECTORY_NAME:
        return {folder_name, PUBLISHED_MAIN_ACCOUNT_NAME}
    return {folder_name}


def _fresh_published_rows(now: datetime) -> list[tuple[datetime, dict[object, object]]]:
    folder_text = os.environ.get(PUBLISHED_READINGS_DIRECTORY_ENV_VAR)
    if not folder_text:
        return []
    all_fresh_rows: list[tuple[datetime, dict[object, object]]] = []
    for each_path in sorted(Path(folder_text).glob(PUBLISHED_READINGS_FILE_PATTERN)):
        try:
            reading = json.loads(each_path.read_text(encoding="utf-8-sig"))
            read_at = _parse_resets_at(reading[PUBLISHED_READ_AT_KEY], PUBLISHED_READ_AT_KEY)
            all_rows = reading[PUBLISHED_ACCOUNTS_KEY]
        except (OSError, ValueError, KeyError, TypeError, UsageUnreadable):
            continue
        if not -PUBLISHED_READING_CLOCK_SKEW <= now - read_at <= PUBLISHED_READING_MAXIMUM_AGE:
            continue
        if isinstance(all_rows, list):
            all_fresh_rows.extend((read_at, each_row) for each_row in all_rows if isinstance(each_row, dict))
    return all_fresh_rows


def _published_usage_payload(now: datetime) -> dict[str, object] | None:
    """Read the active session account's usage from the readings a usage reader publishes.

    ::

        session account home ~/.claude-profiles/editor, CLAUDE_USAGE_READINGS_DIR=/readings
        /readings/meters-EDITOR.json  {"read_at": "<5 minutes ago>", "accounts": [{"name": "editor",
            "meters": {"session_percent_left": null, "weekly_percent_left": 65.0,
                       "weekly_resets_at": "2026-12-19T20:00:00Z"}}]}
            -> {"five_hour": None, "seven_day": {"utilization": 35.0, "resets_at": "2026-12-19T20:00:00Z"}}

    A row matches on the home's full folder name, or on ``main`` for the
    default home. The newest fresh row wins. A window whose reset has passed
    starts over: it reads 0% used and resets one window length after its last
    reset, or as many lengths as bring that reset past now.

    Returns:
        The usage buckets in the usage endpoint's shape, or None when no fresh
        reading names the account or the reading has no weekly meter.
    """
    all_account_names = _published_account_names()
    all_matches = [
        (each_read_at, each_row)
        for each_read_at, each_row in _fresh_published_rows(now)
        if str(each_row.get(PUBLISHED_ACCOUNT_NAME_KEY, "")).casefold() in all_account_names
    ]
    if not all_matches:
        return None
    all_meters = max(all_matches, key=lambda each_match: each_match[0])[1].get(PUBLISHED_METERS_KEY)
    if not isinstance(all_meters, dict):
        return None
    all_window_lengths = dict(ALL_RATE_WINDOW_LENGTHS)
    all_usage_buckets: dict[str, object] = {}
    for each_window, each_percent_key, each_reset_key in ALL_PUBLISHED_METER_KEYS_BY_WINDOW:
        percent_left = all_meters.get(each_percent_key)
        if isinstance(percent_left, bool) or not isinstance(percent_left, (int, float)):
            all_usage_buckets[each_window] = None
            continue
        all_usage_buckets[each_window] = _rolled_forward_bucket(
            PERCENT_SCALE - float(percent_left),
            all_meters.get(each_reset_key),
            all_window_lengths[each_window],
            now,
        )
    return all_usage_buckets


def _rolled_forward_bucket(
    utilization: float, raw_resets_at: object, window_length: timedelta, now: datetime
) -> dict[str, object]:
    try:
        resets_at = _parse_resets_at(raw_resets_at, RESETS_AT_KEY)
    except UsageUnreadable:
        return {UTILIZATION_KEY: utilization, RESETS_AT_KEY: raw_resets_at}
    if resets_at > now:
        return {UTILIZATION_KEY: utilization, RESETS_AT_KEY: raw_resets_at}
    passed_window_count = (now - resets_at) // window_length + 1
    return {
        UTILIZATION_KEY: 0.0,
        RESETS_AT_KEY: (resets_at + passed_window_count * window_length).isoformat(),
    }


def fetch_usage_payload() -> dict[str, object]:
    """Read the usage of the account the active session runs on.

    The usage endpoint is probed with the session's token. When that probe is
    unreadable, the account's published reading stands in.

    Returns:
        The usage buckets by window name.

    Raises:
        UsageUnreadable: The probe failed and no fresh published reading names
            the account. The message names the failure type, never the token.
    """
    try:
        return _probe_usage_endpoint()
    except UsageUnreadable:
        published_payload = _published_usage_payload(datetime.now(timezone.utc))
        if published_payload is None:
            raise
        return published_payload


def _probe_usage_endpoint() -> dict[str, object]:
    try:
        with urllib.request.urlopen(
            _build_usage_request(),
            timeout=PROBE_TIMEOUT_SECONDS,
            context=_certificate_context(),
        ) as usage_reply:
            decoded = json.loads(usage_reply.read())
    except urllib.error.HTTPError as http_error:
        raise UsageUnreadable(f"usage endpoint answered HTTP {http_error.code}") from http_error
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as probe_error:
        raise UsageUnreadable(
            f"usage probe failed with {type(probe_error).__name__}"
        ) from probe_error
    if not isinstance(decoded, dict):
        raise UsageUnreadable("usage response body is not a JSON object")
    return decoded


def _read_payload_file(payload_path: str) -> dict[str, object]:
    try:
        decoded = json.loads(Path(payload_path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as read_error:
        raise UsageUnreadable(
            f"payload file unreadable: {type(read_error).__name__}"
        ) from read_error
    if not isinstance(decoded, dict):
        raise UsageUnreadable("payload file is not a JSON object")
    return decoded


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Report whether the account running the project spends faster than its windows reset.",
    )
    parser.add_argument(
        "--payload-file",
        default=None,
        help="A saved usage response to read instead of probing the endpoint.",
    )
    parser.add_argument(
        "--now",
        default=None,
        help="ISO-8601 time with a zone to measure at; defaults to the current time.",
    )
    return parser.parse_args()


def _measure_verdict(arguments: argparse.Namespace) -> dict[str, object]:
    now = datetime.fromisoformat(arguments.now) if arguments.now else datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise UsageUnreadable("--now carries no time zone")
    all_usage_buckets = (
        _read_payload_file(arguments.payload_file)
        if arguments.payload_file
        else fetch_usage_payload()
    )
    return build_verdict(measure_account_pace(all_usage_buckets, now), now)


def _write_json_line(all_document_fields: dict[str, object]) -> None:
    sys.stdout.write(json.dumps(all_document_fields) + "\n")
    sys.stdout.flush()


def main() -> int:
    """Print the pace verdict JSON and return its exit code.

    Returns:
        0 when any window is over pace, 1 when every window is under pace,
        2 when the meters or the arguments are unreadable.
    """
    try:
        verdict = _measure_verdict(_parse_arguments())
    except (UsageUnreadable, ValueError) as unreadable:
        _write_json_line({RESULT_KEY_OVER_PACE: None, RESULT_KEY_ERROR: str(unreadable)})
        return EXIT_CODE_UNREADABLE
    _write_json_line(verdict)
    return EXIT_CODE_OVER_PACE if verdict[RESULT_KEY_OVER_PACE] else EXIT_CODE_UNDER_PACE


if __name__ == "__main__":
    sys.exit(main())
