"""Decide which Codex account takes one pooled job, from meters and the reservation ledger.

Each eligible account gets an assessment, then the decision follows::

    team-mel 60% left, team-jon 50% left, nothing reserved  ->  run on team-mel, funding included
    every account out of included room, codex-3 holds credits  ->  run on codex-3, funding credits
    every account out of room, the soonest reset at 21:00   ->  wait, no_room, retry at 21:00
    every account signed out or lacking the tool            ->  wait, no_usable_account

Included room ranks by room per hour until the limiting window resets, and no
plan ranks first. Credits count only when no account has included room, held
room, a throttle that will lift, or a meter that went unread. Live reservations subtract their
estimated cost, and an account with no estimate for a workload takes one job
at a time.
"""

from __future__ import annotations

import dataclasses
import os
import secrets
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
)
from claude_account_profile import validate_profile_name
from codex_plan_rules import codex_blocking_flags, codex_tier, is_paid_plan
from dev_env_scripts_constants.account_broker_constants import (
    is_signed_out_meter_read,
    utc_time_text,
)
from dev_env_scripts_constants.codex_pool_constants import (
    ACTION_RUN,
    ACTION_WAIT,
    CAPABILITY_MISSING,
    COST_SAMPLE_MINIMUM,
    CREDITS_REASON_TEMPLATE,
    ELIGIBLE_SEPARATOR,
    FUNDING_CREDITS,
    FUNDING_INCLUDED,
    METER_MAX_AGE_SECONDS,
    METER_UNREAD_REASON,
    METER_UNREAD_RETRY_SECONDS,
    MINIMUM_HOURS_TO_RESET,
    NO_ROOM_REASON_TEMPLATE,
    NO_USABLE_REASON,
    OWNER_GRACE_SECONDS,
    RESERVATION_ID_BYTES,
    RESERVATION_ID_PREFIX,
    RESERVATION_TTL_SECONDS,
    RESERVED_REASON_TEMPLATE,
    RUN_REASON_TEMPLATE,
    SECONDS_PER_HOUR,
    SECONDS_PER_MINUTE,
    SESSION_PERCENT_KEY,
    SESSION_WINDOW_HOURS,
    STATUS_INCLUDED,
    STATUS_NO_ROOM,
    STATUS_RESERVED,
    STATUS_THROTTLED,
    STATUS_UNREAD,
    STATUS_UNUSABLE,
    THROTTLED_REASON_TEMPLATE,
    EMPTY_ELIGIBLE_MESSAGE,
    UNKNOWN_ELIGIBLE_TEMPLATE,
    UNKNOWN_TIME_TEXT,
    UNREAD_STALE_TEMPLATE,
    WAIT_CAUSE_METER_UNREAD,
    WAIT_CAUSE_NO_ROOM,
    WAIT_CAUSE_NO_USABLE_ACCOUNT,
    WAIT_CAUSE_RESERVED,
    WAIT_CAUSE_THROTTLED,
    WEEKLY_PERCENT_KEY,
    WEEKLY_WINDOW_HOURS,
)


class PoolRequestRunFatal(BrokerConfigurationError):
    """A pool call names an account, exclusion, outcome or reservation the pool cannot use; the call stops with exit 2."""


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


def moment(timestamp: int) -> datetime:
    """Return the UTC time of a UNIX timestamp."""
    return datetime.fromtimestamp(timestamp, timezone.utc)


def unix_time(when: datetime | None) -> int | None:
    """Return a time as whole UNIX seconds, or None."""
    return int(when.timestamp()) if when is not None else None


def number_or_none(raw: object) -> float | None:
    """Return a JSON number as a float, or None for anything else, booleans included."""
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    return float(raw)


def profiles_root() -> Path:
    """Return the resolved directory that holds one Codex home per account."""
    return codex_account_choice.default_profiles_root().resolve()


def _eligible_account(name: str, root: Path) -> Account:
    try:
        validate_profile_name(name)
    except ValueError as error:
        raise PoolRequestRunFatal(str(error)) from error
    home = root / name
    if not home.exists():
        raise PoolRequestRunFatal(
            UNKNOWN_ELIGIBLE_TEMPLATE.format(name=name, root=root)
        )
    return Account(Product.CODEX, name, home.resolve())


def pool_roster(eligible_text: str | None) -> list[Account]:
    """List the accounts a selection may use, one per resolved home, in roster order.

    ::

        roster team-mel, personal, codex-3 (personal links to codex-3)  ->  team-mel, personal
        --eligible team-jon,editor                                      ->  team-jon, editor
        --eligible " , "                                                 ->  PoolRequestRunFatal, no default home

    Args:
        eligible_text: The ``--eligible`` names, comma-separated, or None for the roster.

    Returns:
        The accounts; the first name that reaches a home stands for it.

    Raises:
        PoolRequestRunFatal: An eligible name is invalid or has no home, or the list names no account.
    """
    if eligible_text is None:
        all_candidates = list(
            load_codex_accounts_without_saving() or (codex_default_account(),)
        )
    else:
        root = profiles_root()
        all_names = [
            each_part.strip()
            for each_part in eligible_text.split(ELIGIBLE_SEPARATOR)
            if each_part.strip()
        ]
        if not all_names:
            raise PoolRequestRunFatal(EMPTY_ELIGIBLE_MESSAGE)
        all_candidates = [_eligible_account(each_name, root) for each_name in all_names]
    all_by_home: dict[str, Account] = {}
    for each_account in all_candidates:
        all_by_home.setdefault(os.path.normcase(str(each_account.home)), each_account)
    return list(all_by_home.values())


def _trusted(reading: Reading, now: int) -> tuple[Meters | None, str | None]:
    measured = unix_time(reading.measured_at)
    if (
        reading.meters is not None
        and measured is not None
        and now - measured > METER_MAX_AGE_SECONDS
    ):
        return None, UNREAD_STALE_TEMPLATE.format(
            age_minutes=(now - measured) / SECONDS_PER_MINUTE
        )
    return reading.meters, reading.unread_reason


def read_pool_accounts(all_accounts: Sequence[Account], now: int) -> list[PoolAccount]:
    """Read each account's meter through the broker's 60-second cache, keyed by its home's folder name.

    ::

        personal, a link to the codex-3 home  ->  read and cached as codex-3, reported as personal

    Every name for one home shares one cache entry, so a release under one
    name refreshes the meter the next selection under another name reads.

    Args:
        all_accounts: The accounts to read.
        now: The read time.

    Returns:
        One entry per account. A reading older than ``METER_MAX_AGE_SECONDS``
        leaves the entry with no trusted meters.
    """
    all_canonical_accounts = tuple(
        dataclasses.replace(each_account, name=each_account.home.name)
        for each_account in all_accounts
    )
    adapter = dataclasses.replace(
        all_product_adapters[Product.CODEX], load_accounts=lambda: all_canonical_accounts
    )
    all_readings = read_accounts(
        Product.CODEX,
        adapter,
        all_state=_load_state(broker_state_path()),
        now=moment(now),
    )
    all_pool_accounts = []
    for each_account, each_reading in zip(all_accounts, all_readings):
        meters, unread_reason = _trusted(each_reading, now)
        all_pool_accounts.append(
            PoolAccount(
                each_account,
                each_account.home.name,
                dataclasses.replace(each_reading, account=each_account),
                meters,
                unread_reason,
            )
        )
    return all_pool_accounts


def account_marks(all_ledger: dict[str, object], canonical: str) -> dict[str, object]:
    """Return one account's pool marks from the ledger, or an empty mapping."""
    raw_marks = all_ledger["accounts"].get(canonical)
    return raw_marks if isinstance(raw_marks, dict) else {}


def live_spent(all_marks: dict[str, object], now: int) -> dict[str, object] | None:
    """Return an account's spent mark while it holds.

    Args:
        all_marks: The account's pool marks.
        now: The current time.

    Returns:
        The ``until`` and ``cause`` mark, or None once its time has passed.
    """
    spent = all_marks.get("spent")
    if isinstance(spent, dict) and (number_or_none(spent.get("until")) or 0) > now:
        return spent
    return None


def is_signed_out(all_marks: dict[str, object], now: int) -> bool:
    """Tell whether an ``auth_expired`` hold keeps the account out now."""
    return (number_or_none(all_marks.get("signed_out_until")) or 0) > now


def _is_signed_out_reading(reading: Reading) -> bool:
    return reading.meters is None and is_signed_out_meter_read(reading.unread_reason)


def throttled_until(all_marks: dict[str, object], now: int) -> int | None:
    """Return the retry time of a throttle that still holds, else None."""
    retry_at = number_or_none(all_marks.get("retry_at"))
    return int(retry_at) if retry_at is not None and retry_at > now else None


def missing_capabilities(all_marks: dict[str, object], now: int) -> frozenset[str]:
    """Return the capabilities an account is recorded as lacking.

    Args:
        all_marks: The account's pool marks.
        now: The current time.

    Returns:
        Each capability whose hold has not passed.
    """
    all_capabilities = all_marks.get("capabilities")
    if not isinstance(all_capabilities, dict):
        return frozenset()
    return frozenset(
        each_name
        for each_name, each_until in all_capabilities.items()
        if (number_or_none(each_until) or 0) > now
    )


def _cost_samples(all_marks: dict[str, object], workload: str) -> list[float]:
    all_workload_samples = all_marks.get("samples")
    if not isinstance(all_workload_samples, dict) or not isinstance(
        all_workload_samples.get(workload), list
    ):
        return []
    return [
        each_sample
        for each_sample in all_workload_samples[workload]
        if number_or_none(each_sample) is not None
    ]


def is_reservation_live(reservation: object, now: int) -> bool:
    """Tell whether a reservation still holds the room it took.

    Args:
        reservation: One ledger reservation.
        now: The current time.

    Returns:
        True before its expiry, and for up to ``OWNER_GRACE_SECONDS`` after it
        while its owner process, with the start time it had, still runs on this host.
    """
    if not isinstance(reservation, dict):
        return False
    expires_at = number_or_none(reservation.get("expires_at")) or 0
    if expires_at > now:
        return True
    return now < expires_at + OWNER_GRACE_SECONDS and pool_ledger.is_owner_running(reservation.get("owner"))


def reclaim_abandoned(all_ledger: dict[str, object], now: int) -> None:
    """Drop each reservation past its expiry whose owner process has ended or runs on another host.

    Args:
        all_ledger: The ledger document, changed in place.
        now: The current time.
    """
    all_reservations = all_ledger["reservations"]
    for each_id in [
        each_key
        for each_key, each_entry in all_reservations.items()
        if not is_reservation_live(each_entry, now)
    ]:
        del all_reservations[each_id]


def live_reservations(
    all_ledger: dict[str, object], canonical: str, now: int
) -> list[dict[str, object]]:
    """Return the live reservations on one canonical account.

    Args:
        all_ledger: The ledger document.
        canonical: The canonical account name.
        now: The current time.

    Returns:
        Each reservation on that account that still holds its room.
    """
    return [
        each_reservation
        for each_reservation in all_ledger["reservations"].values()
        if is_reservation_live(each_reservation, now)
        and each_reservation.get("canonical_account") == canonical
    ]


def reserved_estimate(all_live: Sequence[dict[str, object]]) -> float:
    """Add up the known cost estimates of live reservations.

    Args:
        all_live: Live reservations on one account.

    Returns:
        The summed estimates; a reservation with no estimate adds nothing.
    """
    return sum(
        number_or_none(each_reservation.get("estimate")) or 0.0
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


def window_resets(meters: Meters, now: int) -> list[tuple[float, int]]:
    """List each read window's percent left and reset time.

    Args:
        meters: One account's meters.
        now: The current time.

    Returns:
        A pair per window with a percent; a missing reset counts as one window length away.
    """
    all_windows = []
    for each_percent, each_reset, each_hours in (
        (meters.session_percent_left, meters.session_resets_at, SESSION_WINDOW_HOURS),
        (meters.weekly_percent_left, meters.weekly_resets_at, WEEKLY_WINDOW_HOURS),
    ):
        if each_percent is not None:
            all_windows.append(
                (
                    each_percent,
                    unix_time(each_reset) or now + int(each_hours * SECONDS_PER_HOUR),
                )
            )
    return all_windows


def limiting_reset(meters: Meters, now: int) -> int:
    """Return when the tightest window resets.

    Args:
        meters: One account's meters, with at least one read window.
        now: The current time.

    Returns:
        The latest reset among the windows with the least room left.
    """
    all_windows = window_resets(meters, now)
    tightest = min(each_percent for each_percent, _ in all_windows)
    return max(
        each_reset
        for each_percent, each_reset in all_windows
        if each_percent == tightest
    )


def _blocking_reset(meters: Meters, now: int) -> int:
    all_blocked_resets = [
        unix_time(each_reset) or now + int(each_hours * SECONDS_PER_HOUR)
        for each_is_blocked, each_reset, each_hours in zip(
            codex_blocking_flags(meters),
            (meters.session_resets_at, meters.weekly_resets_at),
            (SESSION_WINDOW_HOURS, WEEKLY_WINDOW_HOURS),
        )
        if each_is_blocked
    ]
    return max(all_blocked_resets) if all_blocked_resets else limiting_reset(meters, now)


def _estimate(request: SelectRequest, all_marks: dict[str, object]) -> float | None:
    if request.estimate is not None:
        return request.estimate
    all_samples = _cost_samples(all_marks, request.workload)
    return fmean(all_samples) if len(all_samples) >= COST_SAMPLE_MINIMUM else None


def _soonest_expiry(all_live: Sequence[dict[str, object]], now: int) -> int:
    return int(
        min(
            (
                number_or_none(each_reservation.get("expires_at")) or now
                for each_reservation in all_live
            ),
            default=now,
        )
    )


def _included_assessment(
    pool_account: PoolAccount,
    included: Meters,
    reserved: float,
    estimate: float | None,
    now: int,
) -> Assessment:
    after_reservations = _less(included, reserved)
    room = after_reservations.tightest_percent_left or 0.0
    hours = max(
        MINIMUM_HOURS_TO_RESET,
        (limiting_reset(after_reservations, now) - now) / SECONDS_PER_HOUR,
    )
    tier = codex_tier(_less(included, reserved + (estimate or 0.0)))
    return Assessment(
        pool_account,
        STATUS_INCLUDED,
        room=room,
        rate=room / hours,
        tier=tier,
        estimate=estimate,
    )


def _room_assessment(
    pool_account: PoolAccount,
    all_marks: dict[str, object],
    request: SelectRequest,
    all_live: list[dict[str, object]],
    now: int,
) -> Assessment:
    meters = pool_account.meters
    spent = live_spent(all_marks, now)
    if spent is not None:
        return Assessment(
            pool_account,
            STATUS_NO_ROOM,
            until=int(number_or_none(spent.get("until")) or now),
        )
    included = _without_credits(meters)
    estimate = _estimate(request, all_marks)
    after_estimate = _less(included, estimate or 0.0)
    if codex_tier(after_estimate) is None:
        return Assessment(
            pool_account, STATUS_NO_ROOM, until=_blocking_reset(after_estimate, now)
        )
    reserved = reserved_estimate(all_live)
    is_held_by_unknown_cost = any(
        number_or_none(each_reservation.get("estimate")) is None
        for each_reservation in all_live
    )
    is_over_room = codex_tier(_less(included, reserved + (estimate or 0.0))) is None
    if all_live and (is_over_room or is_held_by_unknown_cost or estimate is None):
        return Assessment(
            pool_account, STATUS_RESERVED, until=_soonest_expiry(all_live, now)
        )
    return _included_assessment(pool_account, included, reserved, estimate, now)


def _unusable_or_unread(
    pool_account: PoolAccount,
    all_marks: dict[str, object],
    request: SelectRequest,
    now: int,
) -> str | None:
    if (
        is_signed_out(all_marks, now)
        or _is_signed_out_reading(pool_account.reading)
        or request.all_required & missing_capabilities(all_marks, now)
    ):
        return STATUS_UNUSABLE
    if pool_account.meters is None:
        return STATUS_UNREAD
    return None if is_paid_plan(pool_account.meters) else STATUS_UNUSABLE


def assess(
    pool_account: PoolAccount,
    all_ledger: dict[str, object],
    request: SelectRequest,
    now: int,
) -> Assessment:
    """Tell whether one account can take this job now.

    ::

        signed out, lacking a required tool, or on a refused plan  ->  unusable
        no recent meter                                            ->  unread
        throttled until 14:00                                      ->  throttled, until 14:00
        spent, or out of included room                             ->  no_room, until the blocking window resets
        room held by live reservations                             ->  reserved, until the soonest expiry
        out of included room, credits, and a live reservation      ->  reserved, until the soonest expiry
        room after reservations and this job's estimate            ->  included, with its room per hour

    Args:
        pool_account: The account and its reading.
        all_ledger: The ledger document.
        request: The selection request.
        now: The selection time.

    Returns:
        The account's assessment, marked excluded when this job excluded it.
    """
    all_marks = account_marks(all_ledger, pool_account.canonical)
    is_excluded = bool(
        {pool_account.canonical, pool_account.account.name} & request.all_excluded
    )
    blocked_status = _unusable_or_unread(pool_account, all_marks, request, now)
    if blocked_status is not None:
        until = (
            now + METER_UNREAD_RETRY_SECONDS
            if blocked_status == STATUS_UNREAD
            else None
        )
        return Assessment(pool_account, blocked_status, is_excluded, until=until)
    retry_at = throttled_until(all_marks, now)
    if retry_at is not None:
        return Assessment(pool_account, STATUS_THROTTLED, is_excluded, until=retry_at)
    all_live = live_reservations(all_ledger, pool_account.canonical, now)
    has_credits = pool_account.meters.has_spendable_credits
    assessment = _room_assessment(pool_account, all_marks, request, all_live, now)
    if assessment.status == STATUS_NO_ROOM and has_credits and all_live:
        assessment = Assessment(
            pool_account, STATUS_RESERVED, until=_soonest_expiry(all_live, now)
        )
    return dataclasses.replace(
        assessment,
        is_excluded=is_excluded,
        has_credits=has_credits,
    )


def _time_text(timestamp: int | None) -> str:
    return (
        utc_time_text(moment(timestamp)) if timestamp is not None else UNKNOWN_TIME_TEXT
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


def run_decision(
    all_assessments: Sequence[Assessment],
) -> tuple[dict[str, object], Assessment] | None:
    """Pick the run, included room first and credits only after it, or None for a wait.

    Args:
        all_assessments: Every account's assessment, in roster order.

    Returns:
        The run decision and the chosen assessment, or None.
    """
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
    if any(each.status in (STATUS_RESERVED, STATUS_THROTTLED, STATUS_UNREAD) for each in all_open):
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


def _waiting_assessments(all_assessments: Sequence[Assessment]) -> list[Assessment]:
    all_waiting = [
        each
        for each in all_assessments
        if not each.is_excluded and each.status != STATUS_UNUSABLE
    ]
    return all_waiting or [
        each
        for each in all_assessments
        if each.is_excluded and each.status == STATUS_NO_ROOM
    ]


def _wait_cause_and_reason(
    all_statuses: set[str], retry_at: int | None, resets_at: int | None
) -> tuple[str, str]:
    if STATUS_RESERVED in all_statuses:
        return WAIT_CAUSE_RESERVED, RESERVED_REASON_TEMPLATE.format(
            retry=_time_text(retry_at)
        )
    if STATUS_THROTTLED in all_statuses:
        return WAIT_CAUSE_THROTTLED, THROTTLED_REASON_TEMPLATE.format(
            retry=_time_text(retry_at)
        )
    if STATUS_NO_ROOM in all_statuses:
        return WAIT_CAUSE_NO_ROOM, NO_ROOM_REASON_TEMPLATE.format(
            reset=_time_text(resets_at)
        )
    return WAIT_CAUSE_METER_UNREAD, METER_UNREAD_REASON


def wait_decision(all_assessments: Sequence[Assessment]) -> dict[str, object]:
    """Build the wait: its cause, the soonest retry time, and the soonest quota reset.

    ::

        held room expires 14:15, a spent account resets 21:00  ->  reserved, retry 14:15, resets 21:00
        every account signed out                               ->  no_usable_account

    Args:
        all_assessments: Every account's assessment, in roster order.

    Returns:
        The wait decision.
    """
    all_waiting = _waiting_assessments(all_assessments)
    if not all_waiting:
        return _decision(
            ACTION_WAIT,
            None,
            reason=NO_USABLE_REASON,
            wait_cause=WAIT_CAUSE_NO_USABLE_ACCOUNT,
        )
    retry_at = min(
        (each.until for each in all_waiting if each.until is not None), default=None
    )
    resets_at = min(
        (
            each.until
            for each in all_waiting
            if each.status == STATUS_NO_ROOM and each.until is not None
        ),
        default=None,
    )
    cause, reason = _wait_cause_and_reason(
        {each.status for each in all_waiting}, retry_at, resets_at
    )
    return _decision(
        ACTION_WAIT,
        None,
        reason=reason,
        wait_cause=cause,
        retry_at=retry_at,
        resets_at=resets_at,
    )


def _meter_start(meters: Meters | None) -> dict[str, float | None]:
    return {
        SESSION_PERCENT_KEY: meters.session_percent_left if meters else None,
        WEEKLY_PERCENT_KEY: meters.weekly_percent_left if meters else None,
    }


def reserve(
    all_ledger: dict[str, object],
    chosen: Assessment,
    request: SelectRequest,
    funding: str,
    now: int,
) -> str:
    """Add one reservation for the chosen account to the ledger and return its id.

    A reservation that shares its account with another live one is marked
    ``overlapped`` on both sides, so neither yields a cost sample.

    Args:
        all_ledger: The ledger document, changed in place.
        chosen: The chosen account's assessment.
        request: The selection request.
        funding: ``included`` or ``credits``.
        now: The selection time.

    Returns:
        The new reservation id.
    """
    reservation_id = RESERVATION_ID_PREFIX + secrets.token_hex(RESERVATION_ID_BYTES)
    all_live = live_reservations(all_ledger, chosen.pool_account.canonical, now)
    for each_reservation in all_live:
        each_reservation["overlapped"] = True
    all_ledger["reservations"][reservation_id] = {
        "reservation_id": reservation_id,
        "owner": pool_ledger.current_owner(),
        "job_id": request.job_id,
        "workload": request.workload,
        "account": chosen.pool_account.account.name,
        "home": str(chosen.pool_account.account.home),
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


def account_entry(
    pool_account: PoolAccount, all_ledger: dict[str, object], now: int
) -> dict[str, object]:
    """Describe one account the way ``choose`` does, plus its canonical name, reserved room and pool marks.

    Args:
        pool_account: The account and its reading.
        all_ledger: The ledger document.
        now: The current time.

    Returns:
        The JSON-compatible account entry.
    """
    account = pool_account.account
    all_marks = account_marks(all_ledger, pool_account.canonical)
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
        "reserved_estimate": reserved_estimate(
            live_reservations(all_ledger, pool_account.canonical, now)
        ),
        "spent": live_spent(all_marks, now),
        "capabilities": {
            each_name: CAPABILITY_MISSING
            for each_name in sorted(missing_capabilities(all_marks, now))
        },
        "signed_out": is_signed_out(all_marks, now)
        or _is_signed_out_reading(pool_account.reading),
        "retry_at": throttled_until(all_marks, now),
    }


def record_account(pool_account: PoolAccount) -> dict[str, object]:
    """Describe one account's meters for the selection record, with no home or account id.

    Args:
        pool_account: The account and its trusted meters.

    Returns:
        The JSON-compatible record entry.
    """
    meters = pool_account.meters
    return {
        "canonical_account": pool_account.canonical,
        WEEKLY_PERCENT_KEY: meters.weekly_percent_left if meters else None,
        SESSION_PERCENT_KEY: meters.session_percent_left if meters else None,
        "weekly_resets_at": unix_time(meters.weekly_resets_at) if meters else None,
        "session_resets_at": unix_time(meters.session_resets_at) if meters else None,
        "unread": meters is None,
    }
