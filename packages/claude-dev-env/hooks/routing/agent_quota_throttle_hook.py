#!/usr/bin/env python3
"""PreToolUse hook: refuse an agent spawn when live background agents meet the quota cap.

Registered on ``Agent``. The cap comes from the remaining percent of the
5-hour usage window, read through ``usage_pace.py`` (or the script
``COORDINATOR_USAGE_PACE_SCRIPT`` names) and cached for a minute per Claude config directory and session account.

::

    remaining 70% and up -> 4 live agents, 50-69 -> 3, 30-49 -> 2, 15-29 -> 1, under 15 -> 0
    five-hour window over pace -> the cap halves, rounded down, floor 1 while 15% remains
    weekly window at its warn level -> 0, so every spawn is refused
    usage unreadable -> 2, and the deny says the reading failed
    usage unreadable in a cloud session -> 4, and the deny says usage cannot be read there;
        setting CLAUDE_AGENT_QUOTA_CLOUD_FALLBACK_ENABLED to 0 restores the cap of 2
    live agents under the cap -> no output; the spawn runs
    live agents at the cap -> deny with one line: live count, cap, used percent, reset time
    chat opted out with --ignore-usage -> no output

The window is over pace when ``usage_pace.py`` says so, or when more than 10%
is used and the used percent is more than double the elapsed percent, which
covers the window's first 30 minutes that ``usage_pace.py`` leaves out. Live
agents are counted from the transcript by ``live_background_agents.py``.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)
routing_directory = str(Path(__file__).resolve().parent)
if routing_directory not in sys.path:
    sys.path.insert(0, routing_directory)

from hooks_constants.agent_quota_throttle_hook_constants import (
    AGENT_TOOL_NAME,
    ALL_CAP_TIERS_BY_MINIMUM_REMAINING_PERCENT,
    ALL_CLOUD_FALLBACK_ENABLED_VALUES,
    ANTIGRAVITY_HOOK_BRIDGE_ACTIVE_VALUE,
    ANTIGRAVITY_HOOK_BRIDGE_ENV_VAR,
    CACHE_ENCODING,
    CACHE_EXIT_CODE_KEY,
    CACHE_FETCHED_AT_KEY,
    CACHE_STDOUT_KEY,
    CLOUD_FALLBACK_ENABLED_ENV_VAR,
    CLOUD_SESSION_ACTIVE_VALUE,
    CLOUD_SESSION_ENV_VAR,
    CLOUD_SESSION_UNREADABLE_USAGE_AGENT_CAP,
    CONFIG_DIR_ENV_VAR,
    DENY_REASON_CLOUD_UNREADABLE_TEMPLATE,
    DENY_REASON_TEMPLATE,
    DENY_REASON_UNREADABLE_TEMPLATE,
    EARLY_OVER_PACE_ELAPSED_MULTIPLE,
    EARLY_OVER_PACE_MINIMUM_USED_PERCENT,
    ELAPSED_PERCENT_KEY,
    FIVE_HOUR_WINDOW_NAME,
    NO_RESET_TIME_TEXT,
    OVER_PACE_CAP_DIVISOR,
    OVER_PACE_CAP_FLOOR,
    OVER_PACE_FLOOR_MINIMUM_REMAINING_PERCENT,
    OVER_PACE_KEY,
    OVER_PACE_NOTE,
    PERCENT_SCALE,
    PERMISSION_DENY,
    PERMISSION_DECISION_REASON_KEY,
    PRE_TOOL_USE_EVENT_NAME,
    READING_CACHE_ACCOUNT_KEY_LENGTH,
    READING_CACHE_ACCOUNT_KEY_SEPARATOR,
    READING_CACHE_FILE_TEMPLATE,
    READING_CACHE_MAXIMUM_AGE_SECONDS,
    RESETS_AT_KEY,
    SESSION_ACCOUNT_UUID_ENV_VAR,
    SEVEN_DAY_WINDOW_NAME,
    UNREADABLE_USAGE_AGENT_CAP,
    USED_PERCENT_KEY,
    WEEKLY_NEAR_CAP_USED_PERCENT,
    WINDOW_NAME_KEY,
    WINDOWS_KEY,
    TOOL_NAME_KEY,
    TRANSCRIPT_PATH_KEY,
    WEEKLY_DENY_REASON_TEMPLATE,
)
from hooks_constants.hook_specific_output_keys import (
    HOOK_EVENT_NAME_KEY,
    HOOK_SPECIFIC_OUTPUT_KEY,
    PERMISSION_DECISION_KEY,
)
from hooks_constants.pre_tool_use_context_runner import run_context_hook
from hooks_constants.usage_pace_constants import EXIT_CODE_OVER_PACE, EXIT_CODE_UNDER_PACE
from live_background_agents import live_background_agent_count
from thread_spawn_pace_hook import _session_ignores_usage, run_usage_pace


def _cache_path() -> Path:
    account_identity = READING_CACHE_ACCOUNT_KEY_SEPARATOR.join(
        os.environ.get(each_name, "") for each_name in (CONFIG_DIR_ENV_VAR, SESSION_ACCOUNT_UUID_ENV_VAR)
    )
    account_key = hashlib.sha256(account_identity.encode(CACHE_ENCODING)).hexdigest()
    return Path(tempfile.gettempdir()) / READING_CACHE_FILE_TEMPLATE.format(
        account_key=account_key[:READING_CACHE_ACCOUNT_KEY_LENGTH]
    )


def _cached_reading() -> tuple[int, str] | None:
    try:
        cached = json.loads(_cache_path().read_text(encoding=CACHE_ENCODING))
        fetched_at = cached[CACHE_FETCHED_AT_KEY]
        if time.time() - fetched_at > READING_CACHE_MAXIMUM_AGE_SECONDS:
            return None
        return int(cached[CACHE_EXIT_CODE_KEY]), str(cached[CACHE_STDOUT_KEY])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _store_reading(exit_code: int, stdout_text: str) -> None:
    try:
        _cache_path().write_text(
            json.dumps(
                {
                    CACHE_FETCHED_AT_KEY: time.time(),
                    CACHE_EXIT_CODE_KEY: exit_code,
                    CACHE_STDOUT_KEY: stdout_text,
                }
            ),
            encoding=CACHE_ENCODING,
        )
    except OSError:
        return


def read_usage_windows() -> dict[str, dict[str, object]] | None:
    """Read the account's rate windows by name, from the cache or one probe.

    Returns:
        The windows keyed by name, or None when the usage cannot be read.
    """
    cached = _cached_reading()
    exit_code, stdout_text = cached if cached is not None else run_usage_pace()
    if cached is None:
        _store_reading(exit_code, stdout_text)
    if exit_code not in (EXIT_CODE_OVER_PACE, EXIT_CODE_UNDER_PACE):
        return None
    try:
        all_windows = json.loads(stdout_text)[WINDOWS_KEY]
        return {each_window[WINDOW_NAME_KEY]: each_window for each_window in all_windows}
    except (ValueError, KeyError, TypeError):
        return None


def table_cap(remaining_percent: float) -> int:
    """Return the live-agent cap the remaining percent of the window allows.

    ::

        85 -> 4,  60 -> 3,  35 -> 2,  20 -> 1,  10 -> 0
    """
    return next(
        each_cap
        for each_minimum, each_cap in ALL_CAP_TIERS_BY_MINIMUM_REMAINING_PERCENT
        if remaining_percent >= each_minimum
    )


def is_over_pace(all_five_hour_fields: dict[str, object]) -> bool:
    """Return True when the five-hour window spends faster than its clock runs.

    ::

        usage_pace flags it                       -> True
        used 15%, elapsed 5% (floor hides it)     -> True
        used 8%, elapsed 2%                       -> False
    """
    if all_five_hour_fields.get(OVER_PACE_KEY) is True:
        return True
    used_percent = float(all_five_hour_fields[USED_PERCENT_KEY])
    elapsed_percent = float(all_five_hour_fields[ELAPSED_PERCENT_KEY])
    return (
        used_percent > EARLY_OVER_PACE_MINIMUM_USED_PERCENT
        and used_percent > EARLY_OVER_PACE_ELAPSED_MULTIPLE * elapsed_percent
    )


def allowed_live_agents(all_five_hour_fields: dict[str, object]) -> tuple[int, bool]:
    """Return the cap for a five-hour reading and whether the pace rule halved it.

    ::

        used 20%, on pace   -> (4, False)
        used 40%, over pace -> (1, True)
        used 80%, over pace -> (1, True)   floor of 1 while 15% remains
        used 90%, over pace -> (0, False)
    """
    remaining_percent = PERCENT_SCALE - float(all_five_hour_fields[USED_PERCENT_KEY])
    cap = table_cap(remaining_percent)
    if cap == 0 or not is_over_pace(all_five_hour_fields):
        return cap, False
    halved_cap = cap // OVER_PACE_CAP_DIVISOR
    if remaining_percent >= OVER_PACE_FLOOR_MINIMUM_REMAINING_PERCENT:
        halved_cap = max(halved_cap, OVER_PACE_CAP_FLOOR)
    return halved_cap, True


def _deny_output(reason: str) -> dict[str, object]:
    return {
        HOOK_SPECIFIC_OUTPUT_KEY: {
            HOOK_EVENT_NAME_KEY: PRE_TOOL_USE_EVENT_NAME,
            PERMISSION_DECISION_KEY: PERMISSION_DENY,
            PERMISSION_DECISION_REASON_KEY: reason,
        }
    }


def _cloud_fallback_applies() -> bool:
    if os.environ.get(CLOUD_SESSION_ENV_VAR, "").strip().lower() != CLOUD_SESSION_ACTIVE_VALUE:
        return False
    raw_setting = os.environ.get(CLOUD_FALLBACK_ENABLED_ENV_VAR, "").strip().lower()
    return raw_setting == "" or raw_setting in ALL_CLOUD_FALLBACK_ENABLED_VALUES


def _unreadable_deny_reason(live_count: int) -> str | None:
    cap, template = (
        (CLOUD_SESSION_UNREADABLE_USAGE_AGENT_CAP, DENY_REASON_CLOUD_UNREADABLE_TEMPLATE)
        if _cloud_fallback_applies()
        else (UNREADABLE_USAGE_AGENT_CAP, DENY_REASON_UNREADABLE_TEMPLATE)
    )
    if live_count < cap:
        return None
    return template.format(cap=cap, live_count=live_count)


def _deny_reason(
    live_count: int, all_windows: dict[str, dict[str, object]] | None
) -> str | None:
    if all_windows is None:
        return _unreadable_deny_reason(live_count)
    weekly_window = all_windows.get(SEVEN_DAY_WINDOW_NAME)
    all_five_hour_fields = all_windows.get(FIVE_HOUR_WINDOW_NAME)
    if weekly_window is not None and float(weekly_window[USED_PERCENT_KEY]) >= WEEKLY_NEAR_CAP_USED_PERCENT:
        return WEEKLY_DENY_REASON_TEMPLATE.format(
            live_count=live_count,
            used_percent=float(weekly_window[USED_PERCENT_KEY]),
            resets_at=weekly_window.get(RESETS_AT_KEY) or NO_RESET_TIME_TEXT,
        )
    if all_five_hour_fields is None:
        return None
    cap, halved = allowed_live_agents(all_five_hour_fields)
    if live_count < cap:
        return None
    return DENY_REASON_TEMPLATE.format(
        live_count=live_count,
        cap=cap,
        used_percent=float(all_five_hour_fields[USED_PERCENT_KEY]),
        pace_note=OVER_PACE_NOTE if halved else "",
        resets_at=all_five_hour_fields.get(RESETS_AT_KEY) or NO_RESET_TIME_TEXT,
    )


def decide_hook_output(all_hook_fields: dict[str, object]) -> dict[str, object] | None:
    """Deny an Agent spawn when live background agents meet the quota cap.

    Args:
        all_hook_fields: The parsed PreToolUse payload.

    Returns:
        None to let the call run, else the deny output.
    """
    if all_hook_fields.get(TOOL_NAME_KEY) != AGENT_TOOL_NAME:
        return None
    if os.environ.get(ANTIGRAVITY_HOOK_BRIDGE_ENV_VAR) == ANTIGRAVITY_HOOK_BRIDGE_ACTIVE_VALUE:
        return None
    if _session_ignores_usage(all_hook_fields):
        return None
    live_count = live_background_agent_count(all_hook_fields.get(TRANSCRIPT_PATH_KEY))
    deny_reason = _deny_reason(live_count, read_usage_windows())
    return None if deny_reason is None else _deny_output(deny_reason)


def main() -> int:
    """Run the hook on the stdin payload; always 0."""
    return run_context_hook(decide_hook_output)


if __name__ == "__main__":
    sys.exit(main())
