"""Choose a Codex account for one pooled job, hold its room, and record how the job ended.

``account_broker.py pool <verb>`` reaches this module. A job asks for an
account with ``select`` and gets one back with a reservation, keeps the
reservation alive with ``heartbeat``, and ends it with ``release``::

    pool select --product codex --job-id review-pr-41 --workload review
      -> {"decision": {"action": "run", "account": "team-mel", "funding": "included",
                       "reservation_id": "res-...", ...}, "accounts": [...]}
    pool release --product codex --reservation-id res-... --outcome exhausted:1900000000
      -> {"released": true}, and team-mel is spent until 1900000000

Selection reads every eligible account's meter and ranks by room per hour
until the limiting window resets, with no plan ranked first. Paid credits
count only when no eligible account has included room. A job's
``--eligible`` and ``--exclude`` live only in this process, so they never
change the saved roster, a spent mark, or the next job's choice. Live
reservations subtract their estimated cost from each account's room, so
concurrent jobs never take the same room.
"""

from __future__ import annotations

import argparse
import dataclasses
import importlib
import json
import os
import secrets
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from statistics import fmean

import codex_account_choice
import codex_pool_ledger as pool_ledger
from account_broker_support import (
    Account,
    BrokerConfigurationError,
    Meters,
    Product,
    Reading,
    _load_state,
    _meter_payload,
    all_product_adapters,
    broker_state_path,
    codex_default_account,
    load_codex_accounts_without_saving,
    read_accounts,
    refresh_account_reading,
)
from claude_account_profile import validate_profile_name
from codex_plan_rules import codex_tier, is_paid_plan
from dev_env_scripts_constants.account_broker_constants import (
    CONFIGURATION_ERROR_EXIT_CODE,
    NO_USABLE_ACCOUNT_EXIT_CODE,
    WAIT_EXIT_CODE,
    is_signed_out_meter_read,
    utc_time_text,
)
from dev_env_scripts_constants.codex_pool_constants import (
    ACTION_RUN,
    ACTION_WAIT,
    ALL_OUTCOMES_THAT_REFRESH_METERS,
    ALL_OUTCOMES_WITH_TIME,
    ALL_OUTCOMES_WITHOUT_DETAIL,
    CAPABILITY_HOLD_SECONDS,
    CAPABILITY_MISSING,
    CODEX_PRODUCT,
    COST_SAMPLE_LIMIT,
    COST_SAMPLE_MINIMUM,
    CREDITS_REASON_TEMPLATE,
    DEFAULT_SPENT_HOLD_SECONDS,
    DEFAULT_THROTTLE_SECONDS,
    ELIGIBLE_SEPARATOR,
    FUNDING_CREDITS,
    FUNDING_INCLUDED,
    INVALID_EXCLUDE_TEMPLATE,
    INVALID_OUTCOME_TEMPLATE,
    MAX_SPENT_HOLD_SECONDS,
    METER_MAX_AGE_SECONDS,
    METER_UNREAD_REASON,
    METER_UNREAD_RETRY_SECONDS,
    MINIMUM_HOURS_TO_RESET,
    NO_ROOM_REASON_TEMPLATE,
    NO_USABLE_REASON,
    OUTCOME_AUTH_EXPIRED,
    OUTCOME_COMPLETED,
    OUTCOME_EXHAUSTED,
    OUTCOME_MISSING_CAPABILITY,
    OUTCOME_SEPARATOR,
    OUTCOME_THROTTLED,
    POOL_JOB_VERB,
    POOL_JOBS_MISSING_MESSAGE,
    POOL_JOBS_MODULE_NAME,
    PRODUCT_ARGUMENT,
    RESERVATION_ID_HEX_DIGITS,
    RESERVATION_ID_PREFIX,
    RESERVATION_TTL_SECONDS,
    RESERVED_REASON_TEMPLATE,
    RUN_REASON_TEMPLATE,
    SECONDS_PER_HOUR,
    SESSION_WINDOW_HOURS,
    SIGNED_OUT_HOLD_SECONDS,
    SPENT_CAUSE_EXHAUSTED,
    THROTTLED_REASON_TEMPLATE,
    UNKNOWN_ELIGIBLE_TEMPLATE,
    UNKNOWN_RESERVATION_TEMPLATE,
    UNKNOWN_TIME_TEXT,
    UNREAD_STALE_TEMPLATE,
    WAIT_CAUSE_METER_UNREAD,
    WAIT_CAUSE_NO_ROOM,
    WAIT_CAUSE_NO_USABLE_ACCOUNT,
    WAIT_CAUSE_RESERVED,
    WAIT_CAUSE_THROTTLED,
    WEEKLY_WINDOW_HOURS,
)

STATUS_INCLUDED = "included"
STATUS_NO_ROOM = "no_room"
STATUS_RESERVED = "reserved"
STATUS_THROTTLED = "throttled"
STATUS_UNREAD = "unread"
STATUS_UNUSABLE = "unusable"


@dataclass(frozen=True)
class PoolAccount:
    """One canonical account: the roster name that reached it, its reading, and the meters selection trusts."""

    account: Account
    canonical: str
    reading: Reading
    meters: Meters | None
    unread_reason: str | None


@dataclass(frozen=True)
class SelectRequest:
    """What one ``pool select`` call asks for."""

    job_id: str
    workload: str
    all_excluded: frozenset[str]
    all_required: frozenset[str]
    estimate: float | None
    is_observe: bool


@dataclass(frozen=True)
class Assessment:
    """Whether one account can take the job now, and when that may change."""

    pool_account: PoolAccount
    status: str
    is_excluded: bool = False
    has_credits: bool = False
    until: int | None = None
    room: float = 0.0
    rate: float = 0.0
    tier: str | None = None
    estimate: float | None = None


def _now() -> int:
    return int(time.time())


def _moment(timestamp: int) -> datetime:
    return datetime.fromtimestamp(timestamp, timezone.utc)


def _unix(moment: datetime | None) -> int | None:
    return int(moment.timestamp()) if moment is not None else None


def _profiles_root() -> Path:
    return codex_account_choice.default_profiles_root().resolve()


def _eligible_accounts(eligible_text: str) -> list[Account]:
    profiles_root = _profiles_root()
    all_accounts = []
    for each_name in (
        each_part.strip() for each_part in eligible_text.split(ELIGIBLE_SEPARATOR)
    ):
        if not each_name:
            continue
        try:
            validate_profile_name(each_name)
        except ValueError as error:
            raise BrokerConfigurationError(str(error)) from error
        home = profiles_root / each_name
        if not home.exists():
            raise BrokerConfigurationError(
                UNKNOWN_ELIGIBLE_TEMPLATE.format(name=each_name, root=profiles_root)
            )
        all_accounts.append(Account(Product.CODEX, each_name, home.resolve()))
    return all_accounts


def pool_roster(eligible_text: str | None) -> list[Account]:
    """List the accounts a selection may use, one per resolved home, in roster order.

    ::

        roster team-mel, personal, codex-3 (personal links to codex-3)  ->  team-mel, personal
        --eligible team-jon,editor                                      ->  team-jon, editor

    Args:
        eligible_text: The ``--eligible`` names, comma-separated, or None for the roster.

    Returns:
        The accounts; the first name that reaches a home stands for it.

    Raises:
        BrokerConfigurationError: An eligible name is invalid or has no home.
    """
    if eligible_text is not None:
        all_candidates = _eligible_accounts(eligible_text)
    else:
        all_candidates = list(
            load_codex_accounts_without_saving() or (codex_default_account(),)
        )
    all_by_home: dict[str, Account] = {}
    for each_account in all_candidates:
        all_by_home.setdefault(os.path.normcase(str(each_account.home)), each_account)
    return list(all_by_home.values())


def _trusted(reading: Reading, now: int) -> tuple[Meters | None, str | None]:
    if reading.meters is None:
        return None, reading.unread_reason
    measured = _unix(reading.measured_at)
    if measured is not None and now - measured > METER_MAX_AGE_SECONDS:
        return None, UNREAD_STALE_TEMPLATE.format(age_minutes=(now - measured) / 60)
    return reading.meters, reading.unread_reason


def read_pool_accounts(all_accounts: Sequence[Account], now: int) -> list[PoolAccount]:
    """Read each account's meter through the broker's 60-second cache.

    Args:
        all_accounts: The accounts to read.
        now: The read time.

    Returns:
        One entry per account. A reading older than ``METER_MAX_AGE_SECONDS``
        leaves the entry with no trusted meters.
    """
    adapter = dataclasses.replace(
        all_product_adapters[Product.CODEX], load_accounts=lambda: tuple(all_accounts)
    )
    all_state = _load_state(broker_state_path())
    all_readings = read_accounts(
        Product.CODEX, adapter, all_state=all_state, now=_moment(now)
    )
    all_pool_accounts = []
    for each_reading in all_readings:
        meters, unread_reason = _trusted(each_reading, now)
        all_pool_accounts.append(
            PoolAccount(
                each_reading.account,
                each_reading.account.home.name,
                each_reading,
                meters,
                unread_reason,
            )
        )
    return all_pool_accounts


def _marks(document: dict[str, object], canonical: str) -> dict[str, object]:
    raw_marks = document["accounts"].get(canonical)
    return raw_marks if isinstance(raw_marks, dict) else {}


def _number(raw: object) -> float | None:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    return float(raw)


def _live_spent(marks: dict[str, object], now: int) -> dict[str, object] | None:
    spent = marks.get("spent")
    if isinstance(spent, dict) and (_number(spent.get("until")) or 0) > now:
        return spent
    return None


def _is_signed_out(marks: dict[str, object], now: int) -> bool:
    return (_number(marks.get("signed_out_until")) or 0) > now


def _throttled_until(marks: dict[str, object], now: int) -> int | None:
    retry_at = _number(marks.get("retry_at"))
    return int(retry_at) if retry_at is not None and retry_at > now else None


def _missing_capabilities(marks: dict[str, object], now: int) -> frozenset[str]:
    raw_capabilities = marks.get("capabilities")
    if not isinstance(raw_capabilities, dict):
        return frozenset()
    return frozenset(
        each_name
        for each_name, each_until in raw_capabilities.items()
        if (_number(each_until) or 0) > now
    )


def _samples(marks: dict[str, object], workload: str) -> list[float]:
    raw_samples = marks.get("samples")
    if not isinstance(raw_samples, dict) or not isinstance(
        raw_samples.get(workload), list
    ):
        return []
    return [
        each_sample
        for each_sample in raw_samples[workload]
        if _number(each_sample) is not None
    ]


def _is_reservation_live(reservation: object, now: int) -> bool:
    if not isinstance(reservation, dict):
        return False
    return (
        _number(reservation.get("expires_at")) or 0
    ) > now or pool_ledger.is_owner_running(reservation.get("owner"))


def _reclaim_abandoned(document: dict[str, object], now: int) -> None:
    all_reservations = document["reservations"]
    for each_id in [
        each_key
        for each_key, each_value in all_reservations.items()
        if not _is_reservation_live(each_value, now)
    ]:
        del all_reservations[each_id]


def _live_reservations(
    document: dict[str, object], canonical: str, now: int
) -> list[dict[str, object]]:
    return [
        each_reservation
        for each_reservation in document["reservations"].values()
        if _is_reservation_live(each_reservation, now)
        and each_reservation.get("canonical_account") == canonical
    ]


def _reserved_estimate(all_live: Sequence[dict[str, object]]) -> float:
    return sum(
        _number(each_reservation.get("estimate")) or 0.0
        for each_reservation in all_live
    )


def _without_credits(meters: Meters) -> Meters:
    return dataclasses.replace(
        meters, has_credits=False, is_credits_unlimited=False, credit_balance=None
    )


def _less(meters: Meters, amount: float) -> Meters:
    return dataclasses.replace(
        meters,
        session_percent_left=None
        if meters.session_percent_left is None
        else meters.session_percent_left - amount,
        weekly_percent_left=None
        if meters.weekly_percent_left is None
        else meters.weekly_percent_left - amount,
    )


def _window_resets(meters: Meters, now: int) -> list[tuple[float, int]]:
    all_windows = []
    for each_percent, each_reset, each_hours in (
        (meters.session_percent_left, meters.session_resets_at, SESSION_WINDOW_HOURS),
        (meters.weekly_percent_left, meters.weekly_resets_at, WEEKLY_WINDOW_HOURS),
    ):
        if each_percent is not None:
            all_windows.append(
                (
                    each_percent,
                    _unix(each_reset) or now + int(each_hours * SECONDS_PER_HOUR),
                )
            )
    return all_windows


def _limiting_reset(meters: Meters, now: int) -> int:
    all_windows = _window_resets(meters, now)
    tightest = min(each_percent for each_percent, _ in all_windows)
    return max(
        each_reset
        for each_percent, each_reset in all_windows
        if each_percent == tightest
    )


def _estimate(request: SelectRequest, marks: dict[str, object]) -> float | None:
    if request.estimate is not None:
        return request.estimate
    all_samples = _samples(marks, request.workload)
    return fmean(all_samples) if len(all_samples) >= COST_SAMPLE_MINIMUM else None


def _soonest_expiry(all_live: Sequence[dict[str, object]], now: int) -> int:
    return int(
        min(
            (
                _number(each_reservation.get("expires_at")) or now
                for each_reservation in all_live
            ),
            default=now,
        )
    )


def _room_assessment(
    pool_account: PoolAccount,
    marks: dict[str, object],
    request: SelectRequest,
    all_live: list,
    now: int,
) -> Assessment:
    meters = pool_account.meters
    has_credits = meters.has_spendable_credits
    spent = _live_spent(marks, now)
    if spent is not None:
        return Assessment(
            pool_account,
            STATUS_NO_ROOM,
            has_credits=has_credits,
            until=int(_number(spent.get("until")) or now),
        )
    included = _without_credits(meters)
    reserved = _reserved_estimate(all_live)
    estimate = _estimate(request, marks)
    if codex_tier(_less(included, estimate or 0.0)) is None:
        return Assessment(
            pool_account,
            STATUS_NO_ROOM,
            has_credits=has_credits,
            until=_limiting_reset(included, now),
        )
    is_held_by_unknown_cost = any(
        _number(each_reservation.get("estimate")) is None
        for each_reservation in all_live
    )
    tier = codex_tier(_less(included, reserved + (estimate or 0.0)))
    if all_live and (tier is None or is_held_by_unknown_cost or estimate is None):
        return Assessment(
            pool_account,
            STATUS_RESERVED,
            has_credits=has_credits,
            until=_soonest_expiry(all_live, now),
        )
    after_reservations = _less(included, reserved)
    room = after_reservations.tightest_percent_left or 0.0
    hours = max(
        MINIMUM_HOURS_TO_RESET,
        (_limiting_reset(after_reservations, now) - now) / SECONDS_PER_HOUR,
    )
    return Assessment(
        pool_account,
        STATUS_INCLUDED,
        has_credits=has_credits,
        room=room,
        rate=room / hours,
        tier=tier,
        estimate=estimate,
    )


def assess(
    pool_account: PoolAccount,
    document: dict[str, object],
    request: SelectRequest,
    now: int,
) -> Assessment:
    """Tell whether one account can take this job now.

    ::

        signed out, lacking a required tool, or on a refused plan  ->  unusable
        no recent meter                                            ->  unread
        throttled until 14:00                                      ->  throttled, until 14:00
        spent, or out of included room                             ->  no_room, until the reset
        room held by live reservations                             ->  reserved, until the soonest expiry
        room after reservations and this job's estimate            ->  included, with its room per hour

    An account with no estimate for this workload, from ``--estimate`` or
    from five cost samples, takes one job at a time.

    Args:
        pool_account: The account and its reading.
        document: The ledger document.
        request: The selection request.
        now: The selection time.

    Returns:
        The account's assessment.
    """
    marks = _marks(document, pool_account.canonical)
    is_excluded = (
        pool_account.canonical in request.all_excluded
        or pool_account.account.name in request.all_excluded
    )
    is_reading_signed_out = (
        pool_account.reading.meters is None
        and is_signed_out_meter_read(pool_account.reading.unread_reason)
    )
    if (
        _is_signed_out(marks, now)
        or is_reading_signed_out
        or request.all_required & _missing_capabilities(marks, now)
    ):
        return Assessment(pool_account, STATUS_UNUSABLE, is_excluded)
    if pool_account.meters is None:
        return Assessment(
            pool_account,
            STATUS_UNREAD,
            is_excluded,
            until=now + METER_UNREAD_RETRY_SECONDS,
        )
    if not is_paid_plan(pool_account.meters):
        return Assessment(pool_account, STATUS_UNUSABLE, is_excluded)
    throttled_until = _throttled_until(marks, now)
    if throttled_until is not None:
        return Assessment(
            pool_account, STATUS_THROTTLED, is_excluded, until=throttled_until
        )
    assessment = _room_assessment(
        pool_account,
        marks,
        request,
        _live_reservations(document, pool_account.canonical, now),
        now,
    )
    return dataclasses.replace(assessment, is_excluded=is_excluded)


def _time_text(timestamp: int | None) -> str:
    return (
        utc_time_text(_moment(timestamp))
        if timestamp is not None
        else UNKNOWN_TIME_TEXT
    )


def _decision(
    action: str, assessment: Assessment | None, **all_fields: object
) -> dict[str, object]:
    account = assessment.pool_account.account if assessment is not None else None
    return {
        "action": action,
        "account": account.name if account else None,
        "canonical_account": assessment.pool_account.canonical
        if assessment is not None
        else None,
        "home": str(account.home) if account else None,
        "tier": all_fields.get("tier", ACTION_WAIT),
        "funding": all_fields.get("funding"),
        "reason": all_fields["reason"],
        "reservation_id": None,
        "retry_at": all_fields.get("retry_at"),
        "resets_at": all_fields.get("resets_at"),
        "wait_cause": all_fields.get("wait_cause"),
    }


def _run_decision(
    all_assessments: Sequence[Assessment],
) -> tuple[dict[str, object], Assessment] | None:
    all_open = [each for each in all_assessments if not each.is_excluded]
    all_included = [each for each in all_open if each.status == STATUS_INCLUDED]
    if all_included:
        best = max(all_included, key=lambda each: each.rate)
        reason = RUN_REASON_TEMPLATE.format(
            name=best.pool_account.account.name, room=best.room, rate=best.rate
        )
        return _decision(
            ACTION_RUN, best, tier=best.tier, funding=FUNDING_INCLUDED, reason=reason
        ), best
    if any(each.status in (STATUS_RESERVED, STATUS_THROTTLED) for each in all_open):
        return None
    all_credit_accounts = [
        each for each in all_open if each.status == STATUS_NO_ROOM and each.has_credits
    ]
    if not all_credit_accounts:
        return None
    chosen = all_credit_accounts[0]
    reason = CREDITS_REASON_TEMPLATE.format(name=chosen.pool_account.account.name)
    return _decision(
        ACTION_RUN,
        chosen,
        tier=codex_tier(chosen.pool_account.meters),
        funding=FUNDING_CREDITS,
        reason=reason,
    ), chosen


def _wait_decision(
    all_assessments: Sequence[Assessment], now: int
) -> dict[str, object]:
    all_waiting = [
        each
        for each in all_assessments
        if not each.is_excluded and each.status != STATUS_UNUSABLE
    ]
    if not all_waiting:
        all_waiting = [
            each
            for each in all_assessments
            if each.is_excluded and each.status == STATUS_NO_ROOM
        ]
    if not all_waiting:
        return _decision(
            ACTION_WAIT,
            None,
            reason=NO_USABLE_REASON,
            wait_cause=WAIT_CAUSE_NO_USABLE_ACCOUNT,
        )
    all_statuses = {each.status for each in all_waiting}
    retry_at = min((each.until for each in all_waiting if each.until is not None), default=None)
    all_resets = [
        each.until
        for each in all_waiting
        if each.status == STATUS_NO_ROOM and each.until is not None
    ]
    resets_at = min(all_resets, default=None)
    if STATUS_RESERVED in all_statuses:
        cause, reason = (
            WAIT_CAUSE_RESERVED,
            RESERVED_REASON_TEMPLATE.format(retry=_time_text(retry_at)),
        )
    elif STATUS_THROTTLED in all_statuses:
        cause, reason = (
            WAIT_CAUSE_THROTTLED,
            THROTTLED_REASON_TEMPLATE.format(retry=_time_text(retry_at)),
        )
    elif STATUS_NO_ROOM in all_statuses:
        cause, reason = (
            WAIT_CAUSE_NO_ROOM,
            NO_ROOM_REASON_TEMPLATE.format(reset=_time_text(resets_at)),
        )
    else:
        cause, reason = WAIT_CAUSE_METER_UNREAD, METER_UNREAD_REASON
    return _decision(
        ACTION_WAIT,
        None,
        reason=reason,
        wait_cause=cause,
        retry_at=retry_at,
        resets_at=resets_at,
    )


def _meter_start(meters: Meters | None) -> dict[str, float | None]:
    if meters is None:
        return {"session_percent_left": None, "weekly_percent_left": None}
    return {
        "session_percent_left": meters.session_percent_left,
        "weekly_percent_left": meters.weekly_percent_left,
    }


def _reserve(
    document: dict[str, object],
    chosen: Assessment,
    request: SelectRequest,
    funding: str,
    now: int,
) -> str:
    reservation_id = RESERVATION_ID_PREFIX + secrets.token_hex(
        RESERVATION_ID_HEX_DIGITS // 2
    )
    all_live = _live_reservations(document, chosen.pool_account.canonical, now)
    for each_reservation in all_live:
        each_reservation["overlapped"] = True
    document["reservations"][reservation_id] = {
        "reservation_id": reservation_id,
        "owner": pool_ledger.current_owner(),
        "job_id": request.job_id,
        "workload": request.workload,
        "account": chosen.pool_account.account.name,
        "canonical_account": chosen.pool_account.canonical,
        "funding": funding,
        "estimate": request.estimate if funding == FUNDING_CREDITS else chosen.estimate,
        "started_at": now,
        "heartbeat_at": now,
        "expires_at": now + RESERVATION_TTL_SECONDS,
        "meter_at_start": _meter_start(chosen.pool_account.meters),
        "overlapped": bool(all_live),
    }
    return reservation_id


def _account_entry(
    pool_account: PoolAccount, document: dict[str, object], now: int
) -> dict[str, object]:
    account = pool_account.account
    marks = _marks(document, pool_account.canonical)
    return {
        "name": account.name,
        "profile": account.profile,
        "home": str(account.home),
        "is_main": account.is_main,
        "priority": account.priority,
        "meters": _meter_payload(pool_account.reading.meters),
        "unread_reason": pool_account.unread_reason,
        "measured_at": utc_time_text(pool_account.reading.measured_at),
        "canonical_account": pool_account.canonical,
        "reserved_estimate": _reserved_estimate(
            _live_reservations(document, pool_account.canonical, now)
        ),
        "spent": _live_spent(marks, now),
        "capabilities": {
            each_name: CAPABILITY_MISSING
            for each_name in sorted(_missing_capabilities(marks, now))
        },
        "signed_out": _is_signed_out(marks, now),
        "retry_at": _throttled_until(marks, now),
    }


def _record_account(pool_account: PoolAccount) -> dict[str, object]:
    meters = pool_account.meters
    return {
        "canonical_account": pool_account.canonical,
        "weekly_percent_left": meters.weekly_percent_left if meters else None,
        "session_percent_left": meters.session_percent_left if meters else None,
        "weekly_resets_at": _unix(meters.weekly_resets_at) if meters else None,
        "session_resets_at": _unix(meters.session_resets_at) if meters else None,
        "unread": meters is None,
    }


def _parse_excluded(all_exclusions: Sequence[str]) -> frozenset[str]:
    all_names = set()
    for each_exclusion in all_exclusions:
        name, separator, reason = each_exclusion.partition(OUTCOME_SEPARATOR)
        if not name.strip() or not separator or not reason.strip():
            raise BrokerConfigurationError(
                INVALID_EXCLUDE_TEMPLATE.format(exclude=each_exclusion)
            )
        all_names.add(name.strip())
    return frozenset(all_names)


def _select_cli(parsed: argparse.Namespace) -> int:
    now = _now()
    request = SelectRequest(
        parsed.job_id,
        parsed.workload,
        _parse_excluded(parsed.exclude),
        frozenset(
            [
                *parsed.require_tool,
                *([parsed.require_model] if parsed.require_model else []),
            ]
        ),
        parsed.estimate,
        parsed.observe,
    )
    all_pool_accounts = read_pool_accounts(pool_roster(parsed.eligible), now)

    def select_in(
        document: dict[str, object],
    ) -> tuple[dict[str, object], list[dict[str, object]]]:
        _reclaim_abandoned(document, now)
        all_assessments = [
            assess(each_account, document, request, now)
            for each_account in all_pool_accounts
        ]
        chosen_run = _run_decision(all_assessments)
        decision = chosen_run[0] if chosen_run else _wait_decision(all_assessments, now)
        if chosen_run and not request.is_observe:
            decision["reservation_id"] = _reserve(
                document, chosen_run[1], request, str(decision["funding"]), now
            )
        return decision, [
            _account_entry(each_account, document, now)
            for each_account in all_pool_accounts
        ]

    decision, all_entries = pool_ledger.update_ledger(
        pool_ledger.default_ledger(), select_in
    )
    pool_ledger.append_record(
        {
            "ts": now,
            "job_id": request.job_id,
            "workload": request.workload,
            "action": decision["action"],
            "canonical_account": decision["canonical_account"],
            "funding": decision["funding"],
            "reason": decision["reason"],
            "observe": request.is_observe,
            "reservation_id": decision["reservation_id"],
            "retry_at": decision["retry_at"],
            "accounts": [
                _record_account(each_account) for each_account in all_pool_accounts
            ],
        }
    )
    print(json.dumps({"decision": decision, "accounts": all_entries}))
    if decision["action"] == ACTION_RUN:
        return 0
    return (
        NO_USABLE_ACCOUNT_EXIT_CODE
        if decision["wait_cause"] == WAIT_CAUSE_NO_USABLE_ACCOUNT
        else WAIT_EXIT_CODE
    )


def _heartbeat_cli(parsed: argparse.Namespace) -> int:
    now = _now()

    def extend(document: dict[str, object]) -> int:
        reservation = document["reservations"].get(parsed.reservation_id)
        if not isinstance(reservation, dict):
            raise BrokerConfigurationError(
                UNKNOWN_RESERVATION_TEMPLATE.format(
                    reservation_id=parsed.reservation_id
                )
            )
        reservation["heartbeat_at"] = now
        reservation["expires_at"] = now + RESERVATION_TTL_SECONDS
        return now + RESERVATION_TTL_SECONDS

    expires_at = pool_ledger.update_ledger(pool_ledger.default_ledger(), extend)
    print(
        json.dumps({"reservation_id": parsed.reservation_id, "expires_at": expires_at})
    )
    return 0


def _parse_outcome(outcome: str) -> tuple[str, str | None]:
    name, separator, detail = outcome.partition(OUTCOME_SEPARATOR)
    if name in ALL_OUTCOMES_WITHOUT_DETAIL and not separator:
        return name, None
    if name in ALL_OUTCOMES_WITH_TIME and (not separator or detail.isdigit()):
        return name, detail or None
    if name == OUTCOME_MISSING_CAPABILITY and detail.strip():
        return name, detail.strip()
    raise BrokerConfigurationError(INVALID_OUTCOME_TEMPLATE.format(outcome=outcome))


def _refreshed_reading(reservation: dict[str, object], now: int) -> Reading:
    account_name = str(reservation.get("account"))
    validate_profile_name(account_name)
    account = Account(
        Product.CODEX, account_name, (_profiles_root() / account_name).resolve()
    )
    all_state = _load_state(broker_state_path())
    return refresh_account_reading(
        account,
        all_product_adapters[Product.CODEX],
        all_state=all_state,
        now=_moment(now),
    )


def _spent_until(detail: str | None, reading: Reading | None, now: int) -> int:
    if detail is not None:
        until = int(detail)
    else:
        all_resets = (
            []
            if reading is None or reading.meters is None
            else [
                each_reset
                for _, each_reset in _window_resets(reading.meters, now)
                if each_reset > now
            ]
        )
        until = min(all_resets, default=now + DEFAULT_SPENT_HOLD_SECONDS)
    if until <= now:
        until = now + DEFAULT_SPENT_HOLD_SECONDS
    return min(until, now + MAX_SPENT_HOLD_SECONDS)


def _cost_sample(
    reservation: dict[str, object], reading: Reading | None, now: int
) -> float | None:
    start = reservation.get("meter_at_start")
    if (
        reservation.get("overlapped")
        or reading is None
        or reading.meters is None
        or not isinstance(start, dict)
    ):
        return None
    if _unix(reading.measured_at) != now:
        return None
    all_deltas = []
    for each_key, each_after in (
        ("session_percent_left", reading.meters.session_percent_left),
        ("weekly_percent_left", reading.meters.weekly_percent_left),
    ):
        before = _number(start.get(each_key))
        if before is not None and each_after is not None:
            all_deltas.append(before - each_after)
    if not all_deltas or min(all_deltas) < 0:
        return None
    return round(max(all_deltas), 3)


def _apply_outcome(
    marks: dict[str, object],
    reservation: dict[str, object],
    outcome: tuple[str, str | None],
    reading: Reading | None,
    now: int,
) -> None:
    name, detail = outcome
    if name == OUTCOME_EXHAUSTED:
        marks["spent"] = {
            "until": _spent_until(detail, reading, now),
            "cause": SPENT_CAUSE_EXHAUSTED,
        }
    elif name == OUTCOME_AUTH_EXPIRED:
        marks["signed_out_until"] = now + SIGNED_OUT_HOLD_SECONDS
    elif name == OUTCOME_THROTTLED:
        marks["retry_at"] = int(detail) if detail else now + DEFAULT_THROTTLE_SECONDS
    elif name == OUTCOME_MISSING_CAPABILITY:
        marks.setdefault("capabilities", {})[detail] = now + CAPABILITY_HOLD_SECONDS
    elif name == OUTCOME_COMPLETED:
        sample = _cost_sample(reservation, reading, now)
        if sample is not None:
            all_samples = marks.setdefault("samples", {}).setdefault(
                str(reservation.get("workload")), []
            )
            all_samples.append(sample)
            del all_samples[:-COST_SAMPLE_LIMIT]


def _release_cli(parsed: argparse.Namespace) -> int:
    now = _now()
    outcome = _parse_outcome(parsed.outcome)
    ledger = pool_ledger.default_ledger()
    known = ledger.load()[0]["reservations"].get(parsed.reservation_id)
    if not isinstance(known, dict):
        raise BrokerConfigurationError(
            UNKNOWN_RESERVATION_TEMPLATE.format(reservation_id=parsed.reservation_id)
        )
    reading = (
        _refreshed_reading(known, now)
        if outcome[0] in ALL_OUTCOMES_THAT_REFRESH_METERS
        else None
    )

    def release_in(document: dict[str, object]) -> dict[str, object]:
        reservation = document["reservations"].pop(parsed.reservation_id, None)
        if not isinstance(reservation, dict):
            raise BrokerConfigurationError(
                UNKNOWN_RESERVATION_TEMPLATE.format(
                    reservation_id=parsed.reservation_id
                )
            )
        canonical = str(reservation.get("canonical_account"))
        if not isinstance(document["accounts"].get(canonical), dict):
            document["accounts"][canonical] = {}
        _apply_outcome(
            document["accounts"][canonical], reservation, outcome, reading, now
        )
        return reservation

    reservation = pool_ledger.update_ledger(ledger, release_in)
    pool_ledger.append_record(
        {
            "ts": now,
            "reservation_id": parsed.reservation_id,
            "outcome": parsed.outcome,
            "job_id": reservation.get("job_id"),
            "workload": reservation.get("workload"),
            "canonical_account": reservation.get("canonical_account"),
        }
    )
    print(json.dumps({"released": True}))
    return 0


def _status_cli(parsed: argparse.Namespace) -> int:
    now = _now()
    all_pool_accounts = read_pool_accounts(pool_roster(None), now)
    document = pool_ledger.default_ledger().load()[0]
    all_marks = {
        each_name: each_marks
        for each_name, each_marks in document["accounts"].items()
        if isinstance(each_marks, dict)
    }
    all_samples = {
        each_name: {
            each_workload: list(each_list)
            for each_workload, each_list in each_marks["samples"].items()
            if each_list
        }
        for each_name, each_marks in all_marks.items()
        if isinstance(each_marks.get("samples"), dict)
        and any(each_marks["samples"].values())
    }
    payload = {
        "accounts": [
            _account_entry(each_account, document, now)
            for each_account in all_pool_accounts
        ],
        "reservations": [
            {
                each_key: each_value
                for each_key, each_value in each_reservation.items()
                if each_key != "owner"
            }
            for each_reservation in document["reservations"].values()
            if _is_reservation_live(each_reservation, now)
        ],
        "spent": {
            each_name: spent
            for each_name, each_marks in all_marks.items()
            if (spent := _live_spent(each_marks, now))
        },
        "capabilities": {
            each_name: {
                each_capability: CAPABILITY_MISSING
                for each_capability in sorted(missing)
            }
            for each_name, each_marks in all_marks.items()
            if (missing := _missing_capabilities(each_marks, now))
        },
        "samples": all_samples,
        "state_directory": str(pool_ledger.pool_state_directory()),
    }
    print(json.dumps(payload))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="account_broker.py pool", description="Pooled Codex account selection."
    )
    verbs = parser.add_subparsers(dest="verb", required=True)
    for each_verb, each_handler in (
        ("select", _select_cli),
        ("heartbeat", _heartbeat_cli),
        ("release", _release_cli),
        ("status", _status_cli),
    ):
        command = verbs.add_parser(each_verb)
        command.set_defaults(handler=each_handler)
        command.add_argument(PRODUCT_ARGUMENT, choices=[CODEX_PRODUCT], required=True)
        if each_verb == "select":
            command.add_argument("--job-id", required=True)
            command.add_argument("--workload", required=True)
            command.add_argument("--eligible", default=None)
            command.add_argument("--exclude", action="append", default=[])
            command.add_argument("--require-model", default=None)
            command.add_argument("--require-tool", action="append", default=[])
            command.add_argument("--estimate", type=float, default=None)
            command.add_argument("--observe", action="store_true")
        if each_verb in ("heartbeat", "release"):
            command.add_argument("--reservation-id", required=True)
        if each_verb == "release":
            command.add_argument("--outcome", required=True)
    return parser


def _jobs_cli(all_arguments: Sequence[str]) -> int:
    all_remaining = list(all_arguments)
    for each_index in range(len(all_remaining) - 1):
        if all_remaining[each_index : each_index + 2] == [PRODUCT_ARGUMENT, CODEX_PRODUCT]:
            del all_remaining[each_index : each_index + 2]
            break
    try:
        jobs_module = importlib.import_module(POOL_JOBS_MODULE_NAME)
    except ModuleNotFoundError as error:
        if error.name != POOL_JOBS_MODULE_NAME:
            raise
        print(POOL_JOBS_MISSING_MESSAGE, file=sys.stderr)
        return CONFIGURATION_ERROR_EXIT_CODE
    return jobs_module.main(all_remaining)


def main(all_arguments: Sequence[str]) -> int:
    """Run one pool verb.

    ``job`` and the tokens after it go to ``codex_pool_jobs.main``, with the
    first ``--product codex`` pair among them dropped. ``select``, ``heartbeat``,
    ``release`` and ``status`` run here.

    Args:
        all_arguments: The tokens after ``pool``.

    Returns:
        ``0`` for a run or a done verb, ``3`` for a wait, ``4`` when no
        eligible account can run the job, ``2`` for a configuration error.
    """
    if list(all_arguments[:1]) == [POOL_JOB_VERB]:
        return _jobs_cli(all_arguments[1:])
    parsed = _parser().parse_args(list(all_arguments))
    try:
        return parsed.handler(parsed)
    except BrokerConfigurationError as error:
        print(str(error), file=sys.stderr)
        return CONFIGURATION_ERROR_EXIT_CODE
