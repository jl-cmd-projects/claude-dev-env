#!/usr/bin/env python3
"""Choose and run Claude or Codex jobs through one account list."""

from __future__ import annotations

import argparse
import importlib
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Mapping, Sequence

import account_broker_support as support
import codex_account_meters
import codex_pool_broker
from codex_account_chooser import choose_codex
from account_broker_support import (
    all_product_adapters,
    Account,
    BrokerConfigurationError,
    Decision,
    JobOutcome,
    Meters,
    Product,
    ProductAdapter,
    Reading,
    Report,
    _load_state,
    _meter_payload,
    _resume_id,
    _save_state,
    _state_key,
    broker_state_path,
    claude_model_block_message,
    claude_sign_in_failure_message,
    claude_usage_limit_message,
    codex_usage_limit_message,
    extract_session_id_from_stdout,
    load_claude_accounts,
    load_codex_accounts,
    override_subprocess_runner,
    read_accounts,
    read_claude_meters,
    read_codex_account_meters,
    requests_stream_json,
)
from dev_env_scripts_constants.account_broker_constants import (
    ALL_ADAPTER_FAILURE_TYPES,
    _account_reset,
    account_digest,
    normalize_account_digest,
    _choose_claude,
    _wait_decision,
    ALL_PARENT_CLAUDE_SESSION_VARIABLES,
    UNATTENDED_LAUNCH_MODULE_NAME,
    ALL_CHOOSE_AND_CHECK_ACTIONS,
    ACCOUNT_DIGEST_ARGUMENT,
    ACCOUNT_NAME_SEPARATOR,
    ACCOUNT_DIGEST_PATTERN,
    ADVISOR_BLOCKED_STATUS,
    ALL_CHILD_FAILURE_STATUSES,
    MAX_SPENT_DURATION,
    COMMAND_FAILED_STATUS,
    SERVED_STATUS,
    AMBIGUOUS_ACCOUNT_DIGEST_MESSAGE_TEMPLATE,
    AMBIGUOUS_ACCOUNT_DIGEST_STATUS,
    CLAUDE_IDENTITY_ACTION,
    COMMAND_FAILED_EXIT_CODE,
    COMMAND_MISSING_EXIT_CODE,
    CONFIGURATION_ERROR_EXIT_CODE,
    NO_USABLE_ACCOUNT_EXIT_CODE,
    NO_USABLE_REASON_SEPARATOR,
    NO_USABLE_ACCOUNT_STATUS,
    NO_USABLE_TOKEN_REASON_PREFIX,
    PLACEHOLDER_NAME_SLOT,
    REPORT_INDENT_SPACES,
    SIGN_IN_FAILED_STATUS,
    TIMEOUT_EXIT_CODE,
    UNKNOWN_ACCOUNT_DIGEST_EXIT_CODE,
    UNKNOWN_ACCOUNT_DIGEST_MESSAGE_TEMPLATE,
    UNKNOWN_ACCOUNT_DIGEST_STATUS,
    WAIT_CAUSE_OUTSIDE_ROSTER_SPENT,
    WAIT_EXIT_CODE,
    ALL_REJECTED_SIGN_IN_HTTP_STATUSES,
    MODEL_BLOCKED_STATUS,
    is_signed_out_meter_read,
    unread_account_names,
    usage_limit_spent_until,
    utc_time_text as _time_text,
)
from dev_env_scripts_constants.codex_account_constants import (
    ALL_TIERS_BEST_FIRST,
    HOME_CODEX_ONLY_MESSAGE,
    HOME_WITH_SPENT_MESSAGE,
    NO_ROSTER_ACCOUNT_NAME,
    REQUIRE_TIER_ARGUMENT,
)
from dev_env_scripts_constants.codex_pool_constants import POOL_ACTION

monotonic_clock = time.monotonic


def _holds_codex_credits(product: Product, reading: Reading) -> bool:
    return product is Product.CODEX and reading.meters is not None and reading.meters.has_spendable_credits


def choose_from_readings(
    product: Product,
    all_readings: Sequence[Reading],
    *,
    now: datetime,
    all_spent_accounts: frozenset[Account] = frozenset(),
    all_attempted_accounts: frozenset[Account] = frozenset(),
    preferred_command: str | None = None,
    all_spent_resets: Mapping[Account, datetime] | None = None,
    required_tier: str | None = None,
    is_home_named: bool = False,
) -> Decision:
    """Choose an account or a wait.

    Args:
        product: Account product.
        all_readings: Roster and meter readings.
        all_spent_accounts: Accounts a saved mark holds, or that spent an attempt in this run. A Codex account with spendable credits is still chosen unless it spent an attempt in this run.
        all_attempted_accounts: Accounts that spent an attempt in this run. Credits do not keep them.
        required_tier: Codex tier the job needs, or None for any tier. Claude choices ignore it.
        is_home_named: True when the caller named one Codex home, which runs on a paid plan
            whatever its room, unless ``required_tier`` is above the tier it reaches.
            Claude choices ignore it.

    Returns:
        A run or wait decision.
    """
    all_available = [
        each_reading
        for each_reading in all_readings
        if each_reading.account not in all_attempted_accounts
        and (each_reading.account not in all_spent_accounts or _holds_codex_credits(product, each_reading))
    ]
    selected = (
        _choose_claude(all_available, preferred_command)
        if product is Product.CLAUDE
        else choose_codex(all_available, required_tier, is_home_named=is_home_named)
    )
    return selected or _wait_decision(all_readings, now, all_spent_accounts, all_spent_resets or {})


def decision_payload(decision: Decision, all_readings: Sequence[Reading]) -> dict[str, object]:
    """Serialize a choice, with the accounts whose meter went unread.

    ::

        wait, main unread (HTTP 429), ev unread  ->  {..., "wait_cause": "meter_unread", "meter_unread": ["main", "ev"]}
        wait, every meter read, none has room    ->  {..., "wait_cause": "no_room", "meter_unread": []}
        wait, main held by HTTP 429 for 900 s    ->  {..., "meter_unread_details": [{"account": "main",
                                                      "http_status": 429, "retry_at": "<in 900 s>", ...}],
                                                      "retry_at": "<in 900 s>"}

    ``wait_cause`` tells a wait on unread meters, ``meter_unread``, from a wait
    on spent usage, ``no_room``, or on a spent mark for an account outside the
    roster, ``outside_roster_spent``, without parsing the reason text. It is
    None for a run. ``meter_unread`` names the accounts whose meter went unread.
    For a wait it leaves out an account a spent mark holds, since reading that
    meter would not end the wait, so a ``no_room`` wait lists none.

    ``meter_unread_details`` gives one entry per ``meter_unread`` name, in the
    same order: ``account``, ``unread_reason``, ``http_status`` (the usage
    endpoint's HTTP status, such as 429, 401, or 403, or None), ``retry_at``
    (UTC time the broker holds the next probe until, or None), and
    ``signed_out`` (True for no usable token, an HTTP 401 or 403, or a Codex
    home that reports authentication required). ``retry_at`` is the soonest
    of the entries' ``retry_at``, or None. A caller reads these fields, so it
    parses no reason text.

    Args:
        decision: Account choice.
        all_readings: The readings the choice was made from.

    Returns:
        JSON-compatible decision fields.
    """
    all_unread_details = _meter_unread_details(_meter_unread_names(decision, all_readings), all_readings)
    all_retry_texts = [each_detail["retry_at"] for each_detail in all_unread_details if each_detail["retry_at"] is not None]
    return {
        "action": decision.action,
        "account": decision.account.name if decision.account else None,
        "profile": decision.account.profile if decision.account else None,
        **_launcher_payload(decision.account),
        "home": str(decision.account.home) if decision.account else None,
        "reason": decision.reason,
        "tier": decision.tier,
        "resets_at": _time_text(decision.resets_at),
        "wait_cause": decision.wait_cause,
        "meter_unread": _meter_unread_names(decision, all_readings),
        "meter_unread_details": all_unread_details,
        "retry_at": min(all_retry_texts, default=None),
    }


def _meter_unread_names(decision: Decision, all_readings: Sequence[Reading]) -> list[str]:
    if decision.all_unread_names is not None:
        return list(decision.all_unread_names)
    return [each_reading.account.name for each_reading in all_readings if each_reading.meters is None]


def _is_signed_out_reading(reading: Reading) -> bool:
    return (
        _is_no_token_reading(reading)
        or reading.http_status in ALL_REJECTED_SIGN_IN_HTTP_STATUSES
    )


def _meter_unread_details(all_unread_names: Sequence[str], all_readings: Sequence[Reading]) -> list[dict[str, object]]:
    all_readings_by_name = {each_reading.account.name: each_reading for each_reading in all_readings}
    return [
        {
            "account": each_name,
            "unread_reason": reading.unread_reason,
            "http_status": reading.http_status,
            "retry_at": _time_text(reading.retry_at),
            "signed_out": _is_signed_out_reading(reading),
        }
        for each_name in all_unread_names
        if (reading := all_readings_by_name.get(each_name)) is not None
    ]


def readings_payload(all_readings: Sequence[Reading]) -> list[dict[str, object]]:
    """Serialize account readings.

    Args:
        all_readings: Roster and meters.

    Returns:
        JSON-compatible account entries.
    """
    return [
        {
            **_roster_entry(each_reading.account),
            "priority": each_reading.account.priority,
            "meters": _meter_payload(each_reading.meters),
            "unread_reason": each_reading.unread_reason,
            "measured_at": _time_text(each_reading.measured_at),
        }
        for each_reading in all_readings
    ]


def _launcher_payload(account: Account | None) -> dict[str, str | None]:
    return {"account_launcher": account.launcher} if account and account.product is Product.CLAUDE else {}


def _roster_entry(account: Account) -> dict[str, object]:
    return {
        "name": account.name,
        "profile": account.profile,
        "home": str(account.home),
        "is_main": account.is_main,
        **_launcher_payload(account),
    }


def _stored_reset(raw: object, now: datetime) -> datetime | None:
    if not isinstance(raw, (int, float)) or not now.timestamp() < raw <= (now + MAX_SPENT_DURATION).timestamp():
        return None
    try:
        return datetime.fromtimestamp(raw, timezone.utc)
    except (ValueError, OSError, OverflowError):
        return None


def _spent_for_readings(all_readings: Sequence[Reading], all_state: dict[str, object], now: datetime) -> tuple[frozenset[Account], dict[Account, datetime]]:
    marks = all_state["spent"]
    spent = {}
    for each_reading in all_readings:
        reset = _stored_reset(marks.get(_state_key(each_reading.account)), now)
        if reset is not None:
            spent[each_reading.account] = reset
    return frozenset(spent), spent


def _record_spent(all_state: dict[str, object], reading: Reading, now: datetime, reset: datetime | None = None) -> datetime:
    until = reset or _account_reset(reading, is_spent=True) or now + timedelta(hours=1)
    if until <= now:
        until = now + timedelta(hours=1)
    until = min(until, now + MAX_SPENT_DURATION)
    all_state["spent"][_state_key(reading.account)] = until.timestamp()
    return until


def _mark_spent(all_state: dict[str, object], reading: Reading, now: datetime, limit_message: str) -> datetime:
    until = _record_spent(all_state, reading, now, usage_limit_spent_until(limit_message, reading, now))
    _save_state(broker_state_path(), all_state)
    return until


def _is_no_roster_name_beside_a_roster(product: Product, name: str, all_readings: Sequence[Reading]) -> bool:
    all_roster_names = {each_reading.account.name for each_reading in all_readings}
    return product is Product.CODEX and bool(all_roster_names) and name == NO_ROSTER_ACCOUNT_NAME and name not in all_roster_names


def _outside_roster_resets(product: Product, all_readings: Sequence[Reading], all_state: Mapping[str, object], now: datetime) -> dict[str, datetime]:
    marks = all_state.get("spent") if isinstance(all_state.get("spent"), dict) else {}
    all_roster_names = {each_reading.account.name for each_reading in all_readings}
    prefix, _, placeholder_suffix = _state_key(Account(product, PLACEHOLDER_NAME_SLOT, Path(), False)).partition(PLACEHOLDER_NAME_SLOT)
    all_resets_by_name = {}
    for each_key, each_raw in marks.items():
        if not (isinstance(each_key, str) and each_key.startswith(prefix) and each_key.endswith(placeholder_suffix)):
            continue
        name = each_key[len(prefix):-len(placeholder_suffix)]
        reset = _stored_reset(each_raw, now)
        if name not in all_roster_names and reset is not None and not _is_no_roster_name_beside_a_roster(product, name, all_readings):
            all_resets_by_name[name] = reset
    return all_resets_by_name


def _with_outside_spent_marks(
    decision: Decision, all_outside_resets_by_name: Mapping[str, datetime], all_unread_names: tuple[str, ...] = ()
) -> Decision:
    if not all_outside_resets_by_name:
        return decision
    outside_name, outside_reset = min(all_outside_resets_by_name.items(), key=lambda each_item: each_item[1])
    if decision.action != "wait":
        return Decision(
            "wait", None, outside_reset,
            f"account {outside_name} outside the roster is spent; next reset at {_time_text(outside_reset)}",
            "wait", WAIT_CAUSE_OUTSIDE_ROSTER_SPENT, all_unread_names,
        )
    if decision.resets_at is not None and decision.resets_at <= outside_reset:
        return decision
    all_unread_in_decision = decision.all_unread_names or ()
    room_text = (
        f"meter unreadable for {ACCOUNT_NAME_SEPARATOR.join(all_unread_in_decision)}; account {outside_name} outside the roster is spent"
        if all_unread_in_decision
        else "no account has room"
    )
    return replace(
        decision,
        resets_at=outside_reset,
        reason=f"{room_text}; next reset at {_time_text(outside_reset)}",
        wait_cause=WAIT_CAUSE_OUTSIDE_ROSTER_SPENT,
    )


def _write_report(path: Path, report: Report) -> None:
    payload = {
        "product": report.product.value,
        "command": report.command,
        "events": report.events,
        "final_decision": decision_payload(report.final_decision, report.all_readings) if report.final_decision else None,
    }
    if report.product is Product.CLAUDE:
        payload["account_email"] = report.account_email
    payload["pinned_account_digest"] = report.pinned_account_digest
    payload["child_exit_code"] = report.child_exit_code
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=REPORT_INDENT_SPACES) + "\n", encoding="utf-8", newline="\n")


@dataclass
class _RunContext:
    product: Product
    all_argv: list[str]
    active: ProductAdapter
    now: datetime
    all_state: dict[str, object]
    all_readings: tuple[Reading, ...]
    report: Report
    stdin_bytes: bytes | None
    timeout_seconds: float | None
    cwd: str | Path | None
    encoding: str
    errors: str
    preferred_command: str | None
    all_attempts: list[tuple[str, str]]
    all_spent_accounts: set[Account]
    all_spent_resets: dict[Account, datetime]
    start_failure_text: str = ""
    live_log: Path | None = None
    all_skip_reasons: dict[str, str] = field(default_factory=dict)
    all_attempted_accounts: set[Account] = field(default_factory=set)
    all_choice_readings: tuple[Reading, ...] = ()
    started_monotonic: float = 0.0


def _prepare_run(
    product: Product, all_argv: Sequence[str], now: datetime, timeout_seconds: float | None,
    stdin_text: str | bytes | None, cwd: str | Path | None, encoding: str, errors: str,
    pinned_account_digest: str | None,
) -> _RunContext:
    started_monotonic = monotonic_clock()
    all_state = _load_state(broker_state_path())
    active = all_product_adapters[product]
    all_readings = read_accounts(product, active, all_state=all_state, now=now, pinned_account_digest=pinned_account_digest)
    session_id = _resume_id(all_argv) if product is Product.CLAUDE else None
    preferred = all_state["affinity"].get(session_id) if session_id else None
    spent, all_spent_resets = _spent_for_readings(all_readings, all_state, now)
    stdin_bytes = stdin_text.encode(encoding, errors) if isinstance(stdin_text, str) else stdin_text
    return _RunContext(
        product, list(all_argv), active, now, all_state, all_readings, Report(product, list(all_argv), all_readings=all_readings),
        stdin_bytes, timeout_seconds, cwd, encoding, errors, preferred, [], set(spent), all_spent_resets,
        started_monotonic=started_monotonic,
    )


def _limit_time(context: _RunContext) -> datetime:
    """Return when the run hit its limit: the run's start plus the whole seconds it ran, so a clock reset reads from that moment."""
    return context.now + timedelta(seconds=max(0, int(monotonic_clock() - context.started_monotonic)))


def _record_sign_in_failure(
    context: _RunContext, account: Account, completion: subprocess.CompletedProcess[str], reason: str
) -> None:
    context.all_skip_reasons[account.name] = reason
    context.report.events.append({"type": "sign_in_failure", "account": account.name, "reason": reason})
    _record_spent_attempt(context, account, SIGN_IN_FAILED_STATUS, completion.returncode)


def _skip_notes(context: _RunContext) -> str:
    return "".join(
        f"skipped {each_name}: {each_reason}\n" for each_name, each_reason in context.all_skip_reasons.items()
    )


def _record_model_block(context: _RunContext, account: Account, completion: subprocess.CompletedProcess[str], block_message: str) -> None:
    context.all_skip_reasons[account.name] = block_message
    context.report.events.append({"type": MODEL_BLOCKED_STATUS, "account": account.name, "reason": block_message})
    _record_spent_attempt(context, account, MODEL_BLOCKED_STATUS, completion.returncode)


def _is_no_token_reading(reading: Reading) -> bool:
    if reading.meters is not None or reading.unread_reason is None:
        return False
    return reading.unread_reason.startswith(NO_USABLE_TOKEN_REASON_PREFIX) or is_signed_out_meter_read(reading.unread_reason)


def _no_usable_account_reasons(context: _RunContext) -> list[str]:
    all_reasons: list[str] = []
    for each_reading in context.all_choice_readings:
        name = each_reading.account.name
        if name in context.all_skip_reasons:
            reason = context.all_skip_reasons[name]
        elif each_reading.meters is None and _is_signed_out_reading(each_reading):
            reason = each_reading.unread_reason
        else:
            return []
        all_reasons.append(f"{name}: {reason}")
    return all_reasons


def _wait_outcome(context: _RunContext, decision: Decision) -> JobOutcome:
    context.report.final_decision = decision
    all_attempt_statuses = {each_status for _, each_status in context.all_attempts}
    if all_attempt_statuses == {"start_failed"}:
        return JobOutcome(COMMAND_MISSING_EXIT_CODE, "", context.start_failure_text, None, tuple(context.all_attempts), "start_failed", None, None)
    all_no_usable_reasons = _no_usable_account_reasons(context)
    if all_no_usable_reasons:
        no_usable_text = "no usable account: " + NO_USABLE_REASON_SEPARATOR.join(all_no_usable_reasons)
        return JobOutcome(NO_USABLE_ACCOUNT_EXIT_CODE, "", no_usable_text, None, tuple(context.all_attempts), NO_USABLE_ACCOUNT_STATUS, None, None, no_usable_text)
    status = "exhausted" if context.all_attempts else "wait"
    return JobOutcome(WAIT_EXIT_CODE, "", "", None, tuple(context.all_attempts), status, None, decision.resets_at, decision.reason)


def _record_spent_attempt(
    context: _RunContext, account: Account, status: str, returncode: int | None, limit_message: str | None = None
) -> None:
    context.all_attempts.append((account.name, status))
    attempt_event = _attempt_event(account, status, returncode)
    context.report.events.append(attempt_event)
    reading = next(each_reading for each_reading in context.all_readings if each_reading.account == account)
    context.all_spent_accounts.add(account)
    context.all_attempted_accounts.add(account)
    if limit_message is not None:
        spent_until = _mark_spent(context.all_state, reading, _limit_time(context), limit_message)
        context.all_spent_resets[account] = spent_until
        attempt_event["spent_until"] = _time_text(spent_until)


def _attempt_event(account: Account, status: str, returncode: int | None) -> dict[str, object]:
    return {
        "type": "attempt", "account": account.name, **_launcher_payload(account),
        "status": status, "exit_code": returncode,
    }


def _job_environment(context: _RunContext, account: Account) -> dict[str, str]:
    environment = {
        each_variable_name: each_setting
        for each_variable_name, each_setting in os.environ.items()
        if context.product is not Product.CLAUDE or each_variable_name not in ALL_PARENT_CLAUDE_SESSION_VARIABLES
    }
    environment[context.active.environment_variable] = str(account.home)
    return environment


def _launch_arguments(context: _RunContext, all_environment: dict[str, str]) -> list[str]:
    if context.product is not Product.CLAUDE:
        return context.all_argv
    account_home = Path(all_environment[context.active.environment_variable])
    state_directory = broker_state_path().parent
    try:
        unattended_launch = importlib.import_module(UNATTENDED_LAUNCH_MODULE_NAME)
        return unattended_launch.unattended_launch_arguments(context.all_argv, account_home, state_directory)
    except ALL_ADAPTER_FAILURE_TYPES:
        return context.all_argv


def _invoke(context: _RunContext, all_environment: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return support.subprocess_runner(
        _launch_arguments(context, all_environment),
        env=all_environment,
        input=context.stdin_bytes,
        timeout=context.timeout_seconds,
        cwd=str(context.cwd) if context.cwd is not None else None,
        encoding=context.encoding,
        errors=context.errors,
        live_log=context.live_log,
    )


def _finished_status(product: Product, returncode: int) -> str:
    if returncode == 0:
        return SERVED_STATUS
    return ADVISOR_BLOCKED_STATUS if product is Product.CLAUDE else COMMAND_FAILED_STATUS


def _finish_attempt(context: _RunContext, decision: Decision, completion: subprocess.CompletedProcess[str]) -> JobOutcome:
    account = decision.account
    status = _finished_status(context.product, completion.returncode)
    context.all_attempts.append((account.name, status))
    context.report.events.append(_attempt_event(account, status, completion.returncode))
    context.report.final_decision = decision
    session_id = extract_session_id_from_stdout(completion.stdout) if completion.returncode == 0 else None
    if context.product is Product.CLAUDE and session_id:
        context.all_state["affinity"][session_id] = account.command or account.name
        _save_state(broker_state_path(), context.all_state)
    return JobOutcome(completion.returncode, completion.stdout, _skip_notes(context) + completion.stderr, account.name, tuple(context.all_attempts), status, session_id, None)


def _usage_limit_message(context: _RunContext, completion: subprocess.CompletedProcess[str]) -> str | None:
    if context.product is Product.CLAUDE:
        return claude_usage_limit_message(
            completion.stdout, completion.stderr, context.active.usage_limit_signatures,
            is_stream_json=requests_stream_json(context.all_argv),
        )
    return codex_usage_limit_message(completion.stdout, completion.stderr, context.active.usage_limit_signatures)


def _attempt_once(context: _RunContext, decision: Decision, all_environment: dict[str, str]) -> JobOutcome | None:
    account = decision.account
    try:
        completion = _invoke(context, all_environment)
    except subprocess.TimeoutExpired as error:
        _record_spent_attempt(context, account, "timeout", TIMEOUT_EXIT_CODE)
        context.report.final_decision = decision
        return JobOutcome(TIMEOUT_EXIT_CODE, "", str(error), account.name, tuple(context.all_attempts), "timeout", None, None)
    except OSError as error:
        _record_spent_attempt(context, account, "start_failed", COMMAND_MISSING_EXIT_CODE)
        context.start_failure_text = str(error)
        return None
    context.report.child_exit_code = completion.returncode
    limit_message = _usage_limit_message(context, completion) if completion.returncode != 0 else None
    if limit_message is not None:
        _record_spent_attempt(context, account, "usage_limited", completion.returncode, limit_message)
        return None
    block_message = (
        claude_model_block_message(completion.stdout, completion.stderr, is_stream_json=requests_stream_json(context.all_argv))
        if context.product is Product.CLAUDE and completion.returncode != 0
        else None
    )
    if block_message is not None:
        _record_model_block(context, account, completion, block_message)
        return None
    sign_in_message = (
        claude_sign_in_failure_message(completion.stdout, completion.stderr, is_stream_json=requests_stream_json(context.all_argv))
        if context.product is Product.CLAUDE and completion.returncode != 0
        else None
    )
    if sign_in_message is not None:
        _record_sign_in_failure(context, account, completion, sign_in_message)
        return None
    return _finish_attempt(context, decision, completion)


def _pin_choice_readings(context: _RunContext, pinned_digest: str | None) -> JobOutcome | None:
    context.report.pinned_account_digest = pinned_digest
    if pinned_digest is None:
        context.all_choice_readings = context.all_readings
        return None
    context.all_choice_readings = tuple(
        each_reading for each_reading in context.all_readings if account_digest(each_reading.account.name) == pinned_digest
    )
    context.report.all_readings = context.all_choice_readings
    match_count = len(context.all_choice_readings)
    if match_count == 1:
        return None
    if match_count == 0:
        status = UNKNOWN_ACCOUNT_DIGEST_STATUS
        message = UNKNOWN_ACCOUNT_DIGEST_MESSAGE_TEMPLATE.format(product=context.product.value, digest=pinned_digest)
    else:
        status = AMBIGUOUS_ACCOUNT_DIGEST_STATUS
        message = AMBIGUOUS_ACCOUNT_DIGEST_MESSAGE_TEMPLATE.format(
            count=match_count, product=context.product.value, digest=pinned_digest
        )
    context.report.events.append({"type": status, "account_digest": pinned_digest})
    return JobOutcome(UNKNOWN_ACCOUNT_DIGEST_EXIT_CODE, "", message + "\n", None, (), status, None, None)


def _execute(
    product: Product, all_argv: Sequence[str], *, now: datetime,
    timeout_seconds: float | None = None, stdin_text: str | bytes | None = None,
    cwd: str | Path | None = None, encoding: str = "utf-8", errors: str = "replace",
    live_log: Path | None = None,
    should_include_account_email: bool = False,
    pinned_account_digest: str | None = None,
) -> tuple[JobOutcome, Report]:
    if pinned_account_digest is not None:
        pinned_account_digest = normalize_account_digest(pinned_account_digest)
    context = _prepare_run(product, all_argv, now, timeout_seconds, stdin_text, cwd, encoding, errors, pinned_account_digest)
    context.live_log = live_log
    unknown_pin_outcome = _pin_choice_readings(context, pinned_account_digest)
    if unknown_pin_outcome is not None:
        return unknown_pin_outcome, context.report
    while True:
        picked = choose_from_readings(product, context.all_choice_readings, now=now, all_spent_accounts=frozenset(context.all_spent_accounts), all_attempted_accounts=frozenset(context.all_attempted_accounts), preferred_command=context.preferred_command, all_spent_resets=context.all_spent_resets)
        all_outside_resets = {} if pinned_account_digest is not None else _outside_roster_resets(product, context.all_readings, context.all_state, now)
        all_unread_names = unread_account_names(context.all_choice_readings, frozenset(context.all_spent_accounts))
        decision = _with_outside_spent_marks(picked, all_outside_resets, all_unread_names)
        context.report.events.append({"type": "pick", "decision": decision_payload(decision, context.all_choice_readings)})
        account = decision.account
        if account is None:
            return _wait_outcome(context, decision), context.report
        environment = _job_environment(context, account)
        email = support.claude_auth_email(environment, context.cwd) if should_include_account_email and product is Product.CLAUDE else None
        outcome = _attempt_once(context, decision, environment)
        if outcome is not None:
            context.report.account_email = email
            return replace(outcome, account_launcher=account.launcher, account_email=email), context.report


def run_job(
    product: Product,
    all_argv: Sequence[str],
    *,
    timeout_seconds: float | None = None,
    stdin_text: str | bytes | None = None,
    cwd: str | Path | None = None,
    encoding: str = "utf-8",
    errors: str = "replace",
    live_log: Path | None = None,
    should_include_account_email: bool = False,
    pinned_account_digest: str | None = None,
) -> JobOutcome:
    """Run one job on a chosen account, moving to another account after a usage limit.

    Args:
        product: Account product.
        all_argv: The command to run. A ``claude`` print run gets the unattended
            launch profile when the local opt-in is on, as
            ``account_broker_unattended.py`` describes.
        timeout_seconds: Seconds before the job is stopped, or None for no limit.
        stdin_text: Bytes or text sent to the command's stdin on each attempt.
        cwd: Working directory of the command.
        encoding: Encoding of the command's output.
        errors: Decoding error handler for the command's output.
        live_log: File that receives the command's stdout as it runs.
        should_include_account_email: True to read the chosen account's email.
        pinned_account_digest: The ``account_digest`` of the one account the job
            may run on, in either digit case, or None for any account. A pinned job waits while that
            account has no room and never moves to another account. A spent
            mark for an account outside the roster does not hold it. A pinned
            account with no usable token, a token the usage endpoint refuses
            with HTTP 401 or 403, a signed-out Codex home, a sign-in failure,
            or a model block gives ``NO_USABLE_ACCOUNT_STATUS``.

    Returns:
        The job's outcome.
    """
    outcome, _ = _execute(
        product, all_argv, now=datetime.now(timezone.utc), timeout_seconds=timeout_seconds,
        stdin_text=stdin_text, cwd=cwd, encoding=encoding, errors=errors,
        live_log=live_log, should_include_account_email=should_include_account_email,
        pinned_account_digest=pinned_account_digest,
    )
    return outcome


def _account_digest_argument(text: str) -> str:
    digest = normalize_account_digest(text)
    if not ACCOUNT_DIGEST_PATTERN.fullmatch(digest):
        raise argparse.ArgumentTypeError(f"{text!r} is not 12 hex digits")
    return digest


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for each_action in ("choose", "check", "accounts", CLAUDE_IDENTITY_ACTION, "limits", "run"):
        command = commands.add_parser(each_action)
        only_product = {CLAUDE_IDENTITY_ACTION: Product.CLAUDE, "limits": Product.CODEX}.get(each_action)
        all_product_choices = [only_product.value] if only_product else [each_product.value for each_product in Product]
        command.add_argument("--product", choices=all_product_choices, required=True)
        if each_action in (CLAUDE_IDENTITY_ACTION, "run"):
            command.add_argument("--include-account-email", action="store_true")
        if each_action in ALL_CHOOSE_AND_CHECK_ACTIONS:
            command.add_argument(REQUIRE_TIER_ARGUMENT, choices=ALL_TIERS_BEST_FIRST, default=None)
            command.add_argument("--home", type=Path, default=None)
        if each_action == "choose":
            command.add_argument("--spent", action="append", default=[])
        if each_action == "limits":
            command.add_argument("--home", type=Path, required=True)
            command.add_argument("--codex", type=Path)
        if each_action == "run":
            command.add_argument("--report", type=Path, required=True)
            command.add_argument(ACCOUNT_DIGEST_ARGUMENT, dest="account_digest", type=_account_digest_argument, default=None)
            command.add_argument("command", nargs=argparse.REMAINDER)
    return parser


def _parse_spent_mark(all_accounts_by_name: Mapping[str, Reading], mark: str, product: Product) -> tuple[Reading, datetime | None]:
    name, separator, reset_text = mark.rpartition(":")
    if mark in all_accounts_by_name or not separator:
        name, separator, reset_text = mark, "", ""
    if not name:
        raise BrokerConfigurationError(f"spent mark {mark!r} needs an account name")
    try:
        reset = datetime.fromtimestamp(float(reset_text), timezone.utc) if separator else None
    except (ValueError, OSError, OverflowError) as error:
        raise BrokerConfigurationError(f"invalid reset in spent mark {mark!r}") from error
    reading = all_accounts_by_name.get(name)
    if reading is None:
        return Reading(Account(product, name, Path(), False), None), reset
    return reading, reset


def _save_spent_arguments(all_marks: Sequence[str], all_readings: Sequence[Reading], all_state: dict[str, object], now: datetime, product: Product) -> None:
    all_accounts_by_profile = {each_reading.account.profile: each_reading for each_reading in all_readings if each_reading.account.profile}
    all_accounts_by_name = all_accounts_by_profile | {each_reading.account.name: each_reading for each_reading in all_readings}
    all_parsed_marks = [_parse_spent_mark(all_accounts_by_name, each_mark, product) for each_mark in all_marks]
    all_saved_marks = [each_mark for each_mark in all_parsed_marks if not _is_no_roster_name_beside_a_roster(product, each_mark[0].account.name, all_readings)]
    for each_reading, each_reset in all_saved_marks:
        _record_spent(all_state, each_reading, now, each_reset)
    if all_saved_marks:
        _save_state(broker_state_path(), all_state)
    for each_reading, _ in all_parsed_marks:
        name = each_reading.account.name
        if _is_no_roster_name_beside_a_roster(product, name, all_readings):
            print(f"warning: spent mark names {name}, the home used only with no roster, so it is outside the roster; choose ignores it", file=sys.stderr)
        elif name not in all_accounts_by_name and (all_accounts_by_name or name != NO_ROSTER_ACCOUNT_NAME):
            print(f"warning: spent mark names {name}, an account outside the roster; choose waits until its reset", file=sys.stderr)


def _accounts_cli(product: Product) -> int:
    roster = all_product_adapters[product].load_accounts()
    print(json.dumps({"accounts": [_roster_entry(each_account) for each_account in roster]}))
    return 0


def _identity_cli(should_include_account_email: bool) -> int:
    account = support.session_claude_account()
    email = support.claude_auth_email(os.environ) if should_include_account_email else None
    print(json.dumps({"source": "parent_session", "account_launcher": account.launcher, "account_email": email}))
    return 0


def _limits_cli(parsed: argparse.Namespace) -> int:
    try:
        rate_limit_records = codex_account_meters.read_rate_limit_records(
            codex_account_meters.resolve_codex_path(parsed.codex), parsed.home
        )
    except (codex_account_meters.CodexMeterUnreadError, OSError) as error:
        raise BrokerConfigurationError(str(error)) from error
    print(json.dumps({"home": str(parsed.home), "rate_limits": rate_limit_records}))
    return 0


def _run_cli(product: Product, parsed: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    command = list(parsed.command)
    if command and command[0] == "--":
        command.pop(0)
    if not command:
        parser.error("run needs a command after --")
    stdin_bytes = sys.stdin.buffer.read()
    outcome, report = _execute(
        product, command, stdin_text=stdin_bytes, now=datetime.now(timezone.utc),
        should_include_account_email=parsed.include_account_email,
        pinned_account_digest=parsed.account_digest,
    )
    _write_report(parsed.report, report)
    sys.stdout.write(outcome.stdout)
    sys.stderr.write(outcome.stderr)
    return COMMAND_FAILED_EXIT_CODE if outcome.status in ALL_CHILD_FAILURE_STATUSES else outcome.returncode


def _refuse_home_misuse(product: Product, parsed: argparse.Namespace) -> None:
    if parsed.home is None:
        return
    if product is not Product.CODEX:
        raise BrokerConfigurationError(HOME_CODEX_ONLY_MESSAGE)
    if getattr(parsed, "spent", None):
        raise BrokerConfigurationError(HOME_WITH_SPENT_MESSAGE)


def _choose_cli(product: Product, parsed: argparse.Namespace) -> int:
    _refuse_home_misuse(product, parsed)
    now = datetime.now(timezone.utc)
    all_state = _load_state(broker_state_path())
    all_readings = read_accounts(product, all_state=all_state, now=now, home=parsed.home)
    if parsed.action == "choose" and parsed.spent:
        _save_spent_arguments(parsed.spent, all_readings, all_state, now, product)
    spent, resets = _spent_for_readings(all_readings, all_state, now)
    decision = choose_from_readings(product, all_readings, now=now, all_spent_accounts=spent, all_spent_resets=resets, required_tier=parsed.require_tier, is_home_named=parsed.home is not None)
    if parsed.home is None:
        decision = _with_outside_spent_marks(
            decision, _outside_roster_resets(product, all_readings, all_state, now), unread_account_names(all_readings, spent)
        )
    if parsed.action == "choose":
        print(json.dumps({"decision": decision_payload(decision, all_readings), "accounts": readings_payload(all_readings), "state_path": str(broker_state_path())}))
    return WAIT_EXIT_CODE if decision.action == "wait" else 0


def main(all_arguments: Sequence[str]) -> int:
    """Execute a broker command.

    A first token of ``pool`` hands the tokens after it to
    ``codex_pool_broker.main``; every other command runs here.

    Args:
        all_arguments: Command-line tokens.

    Returns:
        Process exit code.
    """
    if list(all_arguments[:1]) == [POOL_ACTION]:
        return codex_pool_broker.main(all_arguments[1:])
    parser = _parser()
    parsed = parser.parse_args(all_arguments)
    product = Product(parsed.product)
    try:
        if parsed.action == "accounts":
            return _accounts_cli(product)
        if parsed.action == CLAUDE_IDENTITY_ACTION:
            return _identity_cli(parsed.include_account_email)
        if parsed.action == "limits":
            return _limits_cli(parsed)
        if parsed.action == "run":
            return _run_cli(product, parsed, parser)
        return _choose_cli(product, parsed)
    except BrokerConfigurationError as error:
        print(str(error), file=sys.stderr)
        return CONFIGURATION_ERROR_EXIT_CODE


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
