#!/usr/bin/env python3
"""Read one Codex account's rate-limit windows from its own Codex home.

Codex reports usage through ``codex app-server`` and the JSON-RPC method
``account/rateLimits/read``. The reply names up to two windows, a short one
(5 hours) and a weekly one. The account broker counts the account's room as
the smaller of the two. The reply also names the account's plan, such as
``pro`` or ``team``, and the credits the account holds::

    5-hour window 30% used, week 85% used  -> 15% left
    week window only, 40% used             -> 60% left
    planType "promax"                      -> plan_type "promax"
    no planType                            -> plan_type None
    credits hasCredits, balance "12.5"     -> has_credits, credit_balance 12.5
    credits unlimited                      -> is_credits_unlimited
    no credits object                      -> no credits, credit_balance None
    no window, error reply, no reply       -> CodexMeterUnreadError
    usage endpoint answered 401            -> CodexMeterUnreadError, http_status 401

Every read failure raises ``CodexMeterUnreadError``. A missing Codex
executable raises ``CodexExecutableNotFoundError`` from ``resolve_codex_path``.
The caller decides what an unread account means; this module never guesses a
number.
"""

from __future__ import annotations

import contextlib
import importlib
import json
import math
import os
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import IO

from dev_env_scripts_constants.codex_account_constants import (
    ALL_APP_SERVER_ARGUMENTS,
    ALL_CODEX_BINARY_CANDIDATE_RELATIVE_PARTS,
    ALL_WINDOW_KEYS,
    APP_SERVER_TIMEOUT_SECONDS,
    CLIENT_NAME,
    CLIENT_VERSION,
    CODEX_BINARY_NAME,
    CODEX_HOME_ENVIRONMENT_VARIABLE,
    CREDIT_BALANCE_KEY,
    CREDITS_KEY,
    ERROR_MESSAGE_KEY,
    FULL_PERCENT,
    HAS_CREDITS_KEY,
    INITIALIZE_REQUEST_ID,
    JSONRPC_VERSION,
    METHOD_INITIALIZE,
    METHOD_INITIALIZED,
    METHOD_RATE_LIMITS_READ,
    PROCESS_WAIT_TIMEOUT_SECONDS,
    RATE_LIMITS_REQUEST_ID,
    READER_JOIN_TIMEOUT_SECONDS,
    TEXT_ENCODING,
    UNLIMITED_CREDITS_KEY,
    USAGE_READ_STATUS_PATTERN,
    WEEKLY_WINDOW_MINUTES,
)
from shared_tree_paths import resolve_shared_process_tree_scripts_directory

_shared_process_tree_scripts_directory = resolve_shared_process_tree_scripts_directory(
    __file__,
    all_environment=os.environ,
)
if str(_shared_process_tree_scripts_directory) not in sys.path:
    sys.path.insert(0, str(_shared_process_tree_scripts_directory))

_process_tree_kill = importlib.import_module("process_tree_kill")
_subprocess_window_access = importlib.import_module("subprocess_window_access")

ServerExchange = Callable[[Path, Path, Sequence[Mapping[str, object]]], list[str]]


class CodexMeterUnreadError(Exception):
    """Raised when one account's rate-limit windows cannot be read.

    ``http_status`` is the usage endpoint's HTTP status when the reply names
    one, such as 401 for a sign-in the endpoint refuses, and None otherwise.
    """

    def __init__(self, message: str, http_status: int | None = None) -> None:
        super().__init__(message)
        self.http_status = http_status


def _usage_read_status(error: object) -> int | None:
    if not isinstance(error, Mapping):
        return None
    message = error.get(ERROR_MESSAGE_KEY)
    if not isinstance(message, str):
        return None
    status_match = USAGE_READ_STATUS_PATTERN.search(message)
    return int(status_match["status"]) if status_match is not None else None


class CodexExecutableNotFoundError(FileNotFoundError):
    """Raised when no Codex executable is on PATH or at its install path."""


@dataclass(frozen=True)
class UsageWindow:
    """One rate-limit window: its length, the percent used, and when it resets."""

    duration_minutes: int | None
    used_percent: float
    resets_at: datetime | None

    @property
    def is_short(self) -> bool:
        """Whether the window reports a length shorter than a week. A window with no length counts as weekly."""
        return self.duration_minutes is not None and self.duration_minutes < WEEKLY_WINDOW_MINUTES


@dataclass(frozen=True)
class CodexAccountMeters:
    """One account's windows, plan and credits, with its tightest short window and its tightest weekly window."""

    all_windows: tuple[UsageWindow, ...]
    plan_type: str | None = None
    has_credits: bool = False
    is_credits_unlimited: bool = False
    credit_balance: float | None = None

    @property
    def short_window(self) -> UsageWindow | None:
        """The most used window shorter than a week, or None when the account has none."""
        all_short_windows = [each_window for each_window in self.all_windows if each_window.is_short]
        return max(all_short_windows, key=lambda each_window: each_window.used_percent, default=None)

    @property
    def weekly_window(self) -> UsageWindow | None:
        """The most used window of a week or of no reported length, or None when the account has none."""
        all_weekly_windows = [each_window for each_window in self.all_windows if not each_window.is_short]
        return max(all_weekly_windows, key=lambda each_window: each_window.used_percent, default=None)

    @property
    def short_window_percent_left(self) -> float | None:
        """Room left in the windows shorter than a week, or None when the account has none."""
        if self.short_window is None:
            return None
        return FULL_PERCENT - self.short_window.used_percent


def _finite_number(raw_number: object) -> float | None:
    if isinstance(raw_number, bool) or not isinstance(raw_number, (int, float)):
        return None
    if not math.isfinite(raw_number):
        return None
    return float(raw_number)


def _credit_balance(raw_balance: object) -> float | None:
    if not isinstance(raw_balance, str):
        return _finite_number(raw_balance)
    try:
        return _finite_number(float(raw_balance))
    except ValueError:
        return None


def _parse_credits(raw_credits: object) -> tuple[bool, bool, float | None]:
    if not isinstance(raw_credits, Mapping):
        return False, False, None
    return (
        raw_credits.get(HAS_CREDITS_KEY) is True,
        raw_credits.get(UNLIMITED_CREDITS_KEY) is True,
        _credit_balance(raw_credits.get(CREDIT_BALANCE_KEY)),
    )


def _parse_resets_at(raw_resets_at: object) -> datetime | None:
    seconds = _finite_number(raw_resets_at)
    if seconds is None:
        return None
    try:
        return datetime.fromtimestamp(seconds, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _parse_window(raw_window: object) -> UsageWindow | None:
    if not isinstance(raw_window, Mapping):
        return None
    used_percent = _finite_number(raw_window.get("usedPercent"))
    if used_percent is None:
        return None
    duration = _finite_number(raw_window.get("windowDurationMins"))
    return UsageWindow(
        duration_minutes=None if duration is None else int(duration),
        used_percent=min(FULL_PERCENT, max(0.0, used_percent)),
        resets_at=_parse_resets_at(raw_window.get("resetsAt")),
    )


def _reply_body(reply_text: str) -> Mapping[str, object]:
    try:
        reply = json.loads(reply_text)
    except json.JSONDecodeError as error:
        raise CodexMeterUnreadError("rate-limit reply is not JSON") from error
    if not isinstance(reply, dict):
        raise CodexMeterUnreadError("rate-limit reply is not an object")
    if reply.get("error") is not None:
        raise CodexMeterUnreadError(
            f"rate-limit read failed: {reply['error']}",
            _usage_read_status(reply["error"]),
        )
    body = reply.get("result")
    if not isinstance(body, dict):
        raise CodexMeterUnreadError("rate-limit reply has no result")
    return body


def _rate_limits_mapping(reply_text: str) -> Mapping[str, object]:
    rate_limits = _reply_body(reply_text).get("rateLimits")
    if not isinstance(rate_limits, dict):
        raise CodexMeterUnreadError("rate-limit reply names no rateLimits")
    return rate_limits


def parse_rate_limits_reply(reply_text: str) -> CodexAccountMeters:
    """Parse the server's reply to the rate-limit read.

    ::

        {"id": 2, "result": {"rateLimits": {"primary": {"usedPercent": 30, ...},
                                            "secondary": {"usedPercent": 85, ...},
                                            "planType": "promax"}}}
        -> CodexAccountMeters with two windows, 15% left, plan_type "promax"
        the same reply without "planType" -> plan_type None
        "credits": {"hasCredits": true, "unlimited": false, "balance": "12.5"}
        -> has_credits True, is_credits_unlimited False, credit_balance 12.5
        the same reply without "credits" -> no credits, credit_balance None

    Args:
        reply_text: One line the ``codex app-server`` process wrote.

    Returns:
        The windows, the plan type and the credits the reply carries.

    Raises:
        CodexMeterUnreadError: The line is no reply, an error reply, or names
            no window with a used percent.
    """
    rate_limits = _rate_limits_mapping(reply_text)
    all_windows = tuple(
        each_window
        for each_key in ALL_WINDOW_KEYS
        if (each_window := _parse_window(rate_limits.get(each_key))) is not None
    )
    if not all_windows:
        raise CodexMeterUnreadError("rate-limit reply names no usage window")
    plan_type = rate_limits.get("planType")
    has_credits, is_credits_unlimited, credit_balance = _parse_credits(rate_limits.get(CREDITS_KEY))
    return CodexAccountMeters(
        all_windows=all_windows,
        plan_type=plan_type if isinstance(plan_type, str) else None,
        has_credits=has_credits,
        is_credits_unlimited=is_credits_unlimited,
        credit_balance=credit_balance,
    )


def request_messages() -> list[dict[str, object]]:
    """Build the handshake and the rate-limit read, in send order.

    Returns:
        The initialize request, the initialized notice, and the read request.
    """
    return [
        {
            "jsonrpc": JSONRPC_VERSION,
            "id": INITIALIZE_REQUEST_ID,
            "method": METHOD_INITIALIZE,
            "params": {
                "clientInfo": {"name": CLIENT_NAME, "version": CLIENT_VERSION},
                "capabilities": {"experimentalApi": True},
            },
        },
        {"jsonrpc": JSONRPC_VERSION, "method": METHOD_INITIALIZED, "params": {}},
        {
            "jsonrpc": JSONRPC_VERSION,
            "id": RATE_LIMITS_REQUEST_ID,
            "method": METHOD_RATE_LIMITS_READ,
            "params": {},
        },
    ]


def _is_rate_limits_reply(line: str) -> bool:
    try:
        message = json.loads(line)
    except json.JSONDecodeError:
        return False
    return isinstance(message, dict) and message.get("id") == RATE_LIMITS_REQUEST_ID


def _read_until_reply(server_stdout: IO[str], all_lines: list[str]) -> None:
    for each_line in server_stdout:
        stripped = each_line.strip()
        if stripped:
            all_lines.append(stripped)
        if _is_rate_limits_reply(stripped):
            return


def _collect_lines(
    server_stdout: IO[str], all_lines: list[str], is_done: threading.Event
) -> None:
    try:
        _read_until_reply(server_stdout, all_lines)
    except (OSError, ValueError):
        pass
    is_done.set()


def _stop_server(server: subprocess.Popen[str]) -> None:
    if server.stdin is not None:
        with contextlib.suppress(OSError):
            server.stdin.close()
        with contextlib.suppress(subprocess.TimeoutExpired):
            server.wait(timeout=PROCESS_WAIT_TIMEOUT_SECONDS)
    _process_tree_kill.terminate_process_tree(server)
    try:
        server.wait(timeout=PROCESS_WAIT_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return


def _send_and_collect(server: subprocess.Popen[str], input_text: str) -> list[str]:
    if server.stdin is None or server.stdout is None:
        _stop_server(server)
        raise OSError("codex app-server offered no stdio pipes")
    all_lines: list[str] = []
    is_done = threading.Event()
    reader = threading.Thread(
        target=_collect_lines, args=(server.stdout, all_lines, is_done), daemon=True
    )
    reader.start()
    try:
        server.stdin.write(input_text)
        server.stdin.flush()
        is_done.wait(timeout=APP_SERVER_TIMEOUT_SECONDS)
    finally:
        _stop_server(server)
        reader.join(timeout=READER_JOIN_TIMEOUT_SECONDS)
    return list(all_lines)


def exchange_with_app_server(
    codex_path: Path,
    codex_home: Path,
    all_messages: Sequence[Mapping[str, object]],
) -> list[str]:
    """Run ``codex app-server`` under one Codex home and collect the lines it writes.

    Input stays open until the reply lands, since the server quits unanswered on end of input.

    Args:
        codex_path: The Codex executable.
        codex_home: The account's Codex home, passed as ``CODEX_HOME``.
        all_messages: JSON-RPC messages to send.

    Returns:
        The non-empty lines, ending with the rate-limit reply when it came.
    """
    input_text = "".join(json.dumps(each_message) + "\n" for each_message in all_messages)
    with subprocess.Popen(
        [str(codex_path), *ALL_APP_SERVER_ARGUMENTS],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding=TEXT_ENCODING,
        env={**os.environ, CODEX_HOME_ENVIRONMENT_VARIABLE: str(codex_home)},
        start_new_session=_process_tree_kill.should_start_new_session(),
        creationflags=_subprocess_window_access.hidden_window_creation_flags(),
    ) as server:
        return _send_and_collect(server, input_text)


def read_codex_meters(
    codex_path: Path,
    codex_home: Path,
    exchange: ServerExchange = exchange_with_app_server,
) -> CodexAccountMeters:
    """Read one account's windows through the app server under its Codex home.

    Args:
        codex_path: The Codex executable.
        codex_home: The account's Codex home.
        exchange: Sends messages and returns output lines; tests pass a fake.

    Returns:
        The account's windows.

    Raises:
        CodexMeterUnreadError: The server failed, timed out, or sent no usable reply.
    """
    return parse_rate_limits_reply(_rate_limits_reply_line(codex_path, codex_home, exchange))


def read_rate_limit_records(
    codex_path: Path,
    codex_home: Path,
    exchange: ServerExchange = exchange_with_app_server,
) -> Mapping[str, object]:
    """Read one account's whole rate-limit reply through the app server.

    ::

        {"id": 2, "result": {"rateLimits": {...}, "rateLimitsByLimitId": {...}}}
        -> {"rateLimits": {...}, "rateLimitsByLimitId": {...}}

    Args:
        codex_path: The Codex executable.
        codex_home: The account's Codex home.
        exchange: Sends messages and returns output lines; tests pass a fake.

    Returns:
        The reply's ``result`` object, with every limit record it carries.

    Raises:
        CodexMeterUnreadError: The server failed, timed out, or sent no usable reply.
    """
    return _reply_body(_rate_limits_reply_line(codex_path, codex_home, exchange))


def _rate_limits_reply_line(
    codex_path: Path, codex_home: Path, exchange: ServerExchange
) -> str:
    try:
        all_lines = exchange(codex_path, codex_home, request_messages())
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as error:
        raise CodexMeterUnreadError(f"codex app-server failed: {error}") from error
    for each_line in all_lines:
        if _is_rate_limits_reply(each_line):
            return each_line
    raise CodexMeterUnreadError("codex app-server sent no rate-limit reply")


def resolve_codex_path(explicit_path: Path | None) -> Path:
    """Find the Codex executable.

    Args:
        explicit_path: A path the caller named, used as given.

    Returns:
        The named path, else ``codex`` on PATH, else a known install path.

    Raises:
        CodexExecutableNotFoundError: No Codex executable was found.
    """
    if explicit_path is not None:
        return explicit_path
    on_path = shutil.which(CODEX_BINARY_NAME)
    if on_path is not None:
        return Path(on_path)
    for each_parts in ALL_CODEX_BINARY_CANDIDATE_RELATIVE_PARTS:
        candidate = Path.home().joinpath(*each_parts)
        if candidate.is_file():
            return candidate
    raise CodexExecutableNotFoundError("no codex executable on PATH or at its install path")
