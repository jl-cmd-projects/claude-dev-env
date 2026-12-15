"""Run the broker's ``pool`` verbs: select an account for one job, hold its room, and record how the job ended.

``account_broker.py pool <verb>`` reaches this module::

    pool select --product codex --job-id review-pr-41 --workload review
      -> {"decision": {"action": "run", "account": "team-mel", "funding": "included",
                       "reservation_id": "res-...", ...}, "accounts": [...]}
    pool release --product codex --reservation-id res-... --outcome exhausted:1900000000
      -> {"released": true}, and team-mel is spent until 1900000000

``codex_pool_policy`` makes each decision. A job's ``--eligible`` and
``--exclude`` live only in this process, so they never change the saved
roster, a spent mark, or the next job's choice. Only ``release`` writes pool
marks, and only ``release --outcome exhausted`` writes a spent mark.
"""

from __future__ import annotations

import argparse
import importlib
import json
import math
import sys
import time
from collections.abc import Sequence
from functools import partial
from pathlib import Path

import codex_pool_ledger as pool_ledger
import codex_pool_policy as policy
from account_broker_support import (
    Account,
    BrokerConfigurationError,
    Product,
    Reading,
    _load_state,
    all_product_adapters,
    broker_state_path,
    refresh_account_reading,
)
from claude_account_profile import validate_profile_name
from dev_env_scripts_constants.account_broker_constants import (
    CONFIGURATION_ERROR_EXIT_CODE,
    NO_USABLE_ACCOUNT_EXIT_CODE,
    WAIT_EXIT_CODE,
)
from dev_env_scripts_constants.codex_pool_constants import (
    ACTION_RUN,
    ALL_OUTCOMES_THAT_REFRESH_METERS,
    ALL_OUTCOMES_WITH_TIME,
    ALL_OUTCOMES_WITHOUT_DETAIL,
    CAPABILITY_HOLD_SECONDS,
    CAPABILITY_MISSING,
    CODEX_PRODUCT,
    COST_SAMPLE_LIMIT,
    DEFAULT_SPENT_HOLD_SECONDS,
    DEFAULT_THROTTLE_SECONDS,
    INVALID_ESTIMATE_TEMPLATE,
    INVALID_EXCLUDE_TEMPLATE,
    INVALID_OUTCOME_TEMPLATE,
    LEDGER_BUSY_MESSAGE,
    LEDGER_SWAP_ATTEMPTS,
    MAX_SPENT_HOLD_SECONDS,
    MAX_THROTTLE_HOLD_SECONDS,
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
    PRODUCT_OPTION_TOKEN_COUNT,
    RELEASE_COUNT_KEY,
    RESERVATION_TTL_SECONDS,
    SESSION_PERCENT_KEY,
    SIGNED_OUT_HOLD_SECONDS,
    SPENT_CAUSE_EXHAUSTED,
    UNKNOWN_RESERVATION_TEMPLATE,
    VERB_HEARTBEAT,
    VERB_RELEASE,
    VERB_SELECT,
    VERB_STATUS,
    WAIT_CAUSE_NO_USABLE_ACCOUNT,
    WEEKLY_PERCENT_KEY,
)


def _now() -> int:
    return int(time.time())


def _parse_excluded(all_exclusions: Sequence[str]) -> frozenset[str]:
    all_names = set()
    for each_exclusion in all_exclusions:
        name, separator, reason = each_exclusion.partition(OUTCOME_SEPARATOR)
        if not name.strip() or not separator or not reason.strip():
            raise policy.PoolRequestRunFatal(INVALID_EXCLUDE_TEMPLATE.format(exclude=each_exclusion))
        all_names.add(name.strip())
    return frozenset(all_names)


def _select_request(parsed: argparse.Namespace) -> policy.SelectRequest:
    if parsed.estimate is not None and not (math.isfinite(parsed.estimate) and parsed.estimate >= 0):
        raise policy.PoolRequestRunFatal(INVALID_ESTIMATE_TEMPLATE.format(estimate=parsed.estimate))
    all_required = [*parsed.require_tool, *([parsed.require_model] if parsed.require_model else [])]
    return policy.SelectRequest(
        parsed.job_id, parsed.workload, _parse_excluded(parsed.exclude), frozenset(all_required), parsed.estimate, parsed.observe
    )


def _release_counts(all_ledger: dict[str, object]) -> dict[str, object]:
    return {
        each_name: each_marks.get(RELEASE_COUNT_KEY)
        for each_name, each_marks in all_ledger["accounts"].items()
        if isinstance(each_marks, dict)
    }


def _select_in(
    all_ledger: dict[str, object],
    request: policy.SelectRequest,
    all_pool_accounts: Sequence[policy.PoolAccount],
    all_release_counts_at_read: dict[str, object],
    now: int,
) -> tuple[dict[str, object], list[dict[str, object]]] | None:
    if _release_counts(all_ledger) != all_release_counts_at_read:
        return None
    policy.reclaim_abandoned(all_ledger, now)
    all_assessments = [policy.assess(each_account, all_ledger, request, now) for each_account in all_pool_accounts]
    chosen_run = policy.run_decision(all_assessments)
    decision = chosen_run[0] if chosen_run else policy.wait_decision(all_assessments)
    if chosen_run and not request.is_observe:
        decision["reservation_id"] = policy.reserve(all_ledger, chosen_run[1], request, str(decision["funding"]), now)
    return decision, [policy.account_entry(each_account, all_ledger, now) for each_account in all_pool_accounts]


def _record_selection(
    all_decision: dict[str, object], request: policy.SelectRequest, all_pool_accounts: Sequence[policy.PoolAccount], now: int
) -> None:
    pool_ledger.append_record(
        {
            "ts": now, "job_id": request.job_id, "workload": request.workload, "action": all_decision["action"],
            "canonical_account": all_decision["canonical_account"], "funding": all_decision["funding"], "reason": all_decision["reason"],
            "observe": request.is_observe, "reservation_id": all_decision["reservation_id"], "retry_at": all_decision["retry_at"],
            "accounts": [policy.record_account(each_account) for each_account in all_pool_accounts],
        }
    )


def _select_exit_code(all_decision: dict[str, object]) -> int:
    if all_decision["action"] == ACTION_RUN:
        return 0
    return NO_USABLE_ACCOUNT_EXIT_CODE if all_decision["wait_cause"] == WAIT_CAUSE_NO_USABLE_ACCOUNT else WAIT_EXIT_CODE


def _select_cli(parsed: argparse.Namespace) -> int:
    request = _select_request(parsed)
    all_roster = policy.pool_roster(parsed.eligible)
    ledger = pool_ledger.default_ledger()
    selected = None
    for _ in range(LEDGER_SWAP_ATTEMPTS):
        now = _now()
        all_release_counts_at_read = _release_counts(ledger.load()[0])
        all_pool_accounts = policy.read_pool_accounts(all_roster, now)
        select_in = partial(
            _select_in,
            request=request,
            all_pool_accounts=all_pool_accounts,
            all_release_counts_at_read=all_release_counts_at_read,
            now=now,
        )
        selected = pool_ledger.update_ledger(ledger, select_in)
        if selected is not None:
            break
    if selected is None:
        raise BrokerConfigurationError(LEDGER_BUSY_MESSAGE)
    decision, all_entries = selected
    _record_selection(decision, request, all_pool_accounts, now)
    print(json.dumps({"decision": decision, "accounts": all_entries}))
    return _select_exit_code(decision)


def _held_reservation(all_ledger: dict[str, object], reservation_id: str) -> dict[str, object]:
    reservation = all_ledger["reservations"].get(reservation_id)
    if not isinstance(reservation, dict):
        raise policy.PoolRequestRunFatal(UNKNOWN_RESERVATION_TEMPLATE.format(reservation_id=reservation_id))
    return reservation


def _extend_in(all_ledger: dict[str, object], reservation_id: str, now: int) -> int:
    reservation = _held_reservation(all_ledger, reservation_id)
    reservation["heartbeat_at"] = now
    reservation["expires_at"] = now + RESERVATION_TTL_SECONDS
    return now + RESERVATION_TTL_SECONDS


def _heartbeat_cli(parsed: argparse.Namespace) -> int:
    extend_in = partial(_extend_in, reservation_id=parsed.reservation_id, now=_now())
    expires_at = pool_ledger.update_ledger(pool_ledger.default_ledger(), extend_in)
    print(json.dumps({"reservation_id": parsed.reservation_id, "expires_at": expires_at}))
    return 0


def _parse_outcome(outcome: str) -> tuple[str, str | None]:
    name, separator, detail = outcome.partition(OUTCOME_SEPARATOR)
    if name in ALL_OUTCOMES_WITHOUT_DETAIL and not separator:
        return name, None
    if name in ALL_OUTCOMES_WITH_TIME and (not separator or detail.isdigit()):
        return name, detail or None
    if name == OUTCOME_MISSING_CAPABILITY and detail.strip():
        return name, detail.strip()
    raise policy.PoolRequestRunFatal(INVALID_OUTCOME_TEMPLATE.format(outcome=outcome))


def _reserved_account(all_reservation_fields: dict[str, object]) -> Account:
    account_name = str(all_reservation_fields.get("canonical_account") or all_reservation_fields.get("account"))
    home_text = all_reservation_fields.get("home")
    if isinstance(home_text, str) and home_text:
        return Account(Product.CODEX, account_name, Path(home_text))
    try:
        validate_profile_name(account_name)
    except ValueError as error:
        raise policy.PoolRequestRunFatal(str(error)) from error
    return Account(Product.CODEX, account_name, (policy.profiles_root() / account_name).resolve())


def _refreshed_reading(all_reservation_fields: dict[str, object], now: int) -> Reading:
    account = _reserved_account(all_reservation_fields)
    all_state = _load_state(broker_state_path())
    return refresh_account_reading(account, all_product_adapters[Product.CODEX], all_state=all_state, now=policy.moment(now))


def _reported_tightest_reset(reading: Reading | None) -> int | None:
    if reading is None or reading.meters is None:
        return None
    all_windows = [
        (each_percent, policy.unix_time(each_reset))
        for each_percent, each_reset in (
            (reading.meters.session_percent_left, reading.meters.session_resets_at),
            (reading.meters.weekly_percent_left, reading.meters.weekly_resets_at),
        )
        if each_percent is not None
    ]
    if not all_windows:
        return None
    tightest = min(each_percent for each_percent, _ in all_windows)
    all_tightest_resets = [each_reset for each_percent, each_reset in all_windows if each_percent == tightest]
    return None if None in all_tightest_resets else max(all_tightest_resets)


def _spent_until(detail: str | None, reading: Reading | None, now: int) -> int:
    meter_reset = _reported_tightest_reset(reading) or now + DEFAULT_SPENT_HOLD_SECONDS
    until = int(detail) if detail is not None else meter_reset
    if until <= now:
        until = now + DEFAULT_SPENT_HOLD_SECONDS
    return min(until, now + MAX_SPENT_HOLD_SECONDS)


def _throttle_until(detail: str | None, now: int) -> int:
    retry_at = int(detail) if detail else now + DEFAULT_THROTTLE_SECONDS
    if retry_at <= now:
        retry_at = now + DEFAULT_THROTTLE_SECONDS
    return min(retry_at, now + MAX_THROTTLE_HOLD_SECONDS)


def _window_deltas(all_start: dict[str, object], reading: Reading) -> list[float]:
    all_deltas = []
    for each_key, each_after in (
        (SESSION_PERCENT_KEY, reading.meters.session_percent_left),
        (WEEKLY_PERCENT_KEY, reading.meters.weekly_percent_left),
    ):
        before = policy.number_or_none(all_start.get(each_key))
        if before is not None and each_after is not None:
            all_deltas.append(before - each_after)
    return all_deltas


def _cost_sample(all_reservation_fields: dict[str, object], reading: Reading | None, now: int) -> float | None:
    all_start = all_reservation_fields.get("meter_at_start")
    if all_reservation_fields.get("overlapped") or not isinstance(all_start, dict):
        return None
    if reading is None or reading.meters is None or policy.unix_time(reading.measured_at) != now:
        return None
    all_deltas = _window_deltas(all_start, reading)
    if not all_deltas or min(all_deltas) < 0:
        return None
    return round(max(all_deltas), 3)


def _keep_sample(all_marks: dict[str, object], workload: str, sample: float) -> None:
    all_workload_samples = all_marks.setdefault("samples", {})
    all_samples = all_workload_samples.setdefault(workload, [])
    all_samples.append(sample)
    del all_samples[:-COST_SAMPLE_LIMIT]


def _apply_outcome(
    all_marks: dict[str, object], all_reservation_fields: dict[str, object], outcome_name: str, detail: str | None,
    reading: Reading | None, now: int,
) -> None:
    if outcome_name == OUTCOME_EXHAUSTED:
        all_marks["spent"] = {"until": _spent_until(detail, reading, now), "cause": SPENT_CAUSE_EXHAUSTED}
    elif outcome_name == OUTCOME_AUTH_EXPIRED:
        all_marks["signed_out_until"] = now + SIGNED_OUT_HOLD_SECONDS
    elif outcome_name == OUTCOME_THROTTLED:
        all_marks["retry_at"] = _throttle_until(detail, now)
    elif outcome_name == OUTCOME_MISSING_CAPABILITY:
        all_marks.setdefault("capabilities", {})[detail] = now + CAPABILITY_HOLD_SECONDS
    elif outcome_name == OUTCOME_COMPLETED:
        sample = _cost_sample(all_reservation_fields, reading, now)
        if sample is not None:
            _keep_sample(all_marks, str(all_reservation_fields.get("workload")), sample)


def _release_in(
    all_ledger: dict[str, object], reservation_id: str, outcome_name: str, detail: str | None, reading: Reading | None, now: int
) -> dict[str, object]:
    reservation = _held_reservation(all_ledger, reservation_id)
    del all_ledger["reservations"][reservation_id]
    canonical = str(reservation.get("canonical_account"))
    if not isinstance(all_ledger["accounts"].get(canonical), dict):
        all_ledger["accounts"][canonical] = {}
    all_marks = all_ledger["accounts"][canonical]
    all_marks[RELEASE_COUNT_KEY] = int(policy.number_or_none(all_marks.get(RELEASE_COUNT_KEY)) or 0) + 1
    _apply_outcome(all_ledger["accounts"][canonical], reservation, outcome_name, detail, reading, now)
    return reservation


def _release_cli(parsed: argparse.Namespace) -> int:
    now = _now()
    outcome_name, detail = _parse_outcome(parsed.outcome)
    ledger = pool_ledger.default_ledger()
    known = _held_reservation(ledger.load()[0], parsed.reservation_id)
    reading = _refreshed_reading(known, now) if outcome_name in ALL_OUTCOMES_THAT_REFRESH_METERS else None
    release_in = partial(
        _release_in, reservation_id=parsed.reservation_id, outcome_name=outcome_name, detail=detail, reading=reading, now=now
    )
    reservation = pool_ledger.update_ledger(ledger, release_in)
    pool_ledger.append_record(
        {
            "ts": now, "reservation_id": parsed.reservation_id, "outcome": parsed.outcome,
            "job_id": reservation.get("job_id"), "workload": reservation.get("workload"),
            "canonical_account": reservation.get("canonical_account"),
        }
    )
    print(json.dumps({"released": True}))
    return 0


def _marks_by_account(all_ledger: dict[str, object]) -> dict[str, dict[str, object]]:
    return {each_name: each_marks for each_name, each_marks in all_ledger["accounts"].items() if isinstance(each_marks, dict)}


def _samples_by_account(all_marks_by_account: dict[str, dict[str, object]]) -> dict[str, dict[str, list[float]]]:
    all_samples_by_account = {}
    for each_name in all_marks_by_account:
        all_workload_samples = all_marks_by_account[each_name].get("samples")
        if not isinstance(all_workload_samples, dict):
            continue
        all_kept = {each_workload: list(each_list) for each_workload, each_list in all_workload_samples.items() if each_list}
        if all_kept:
            all_samples_by_account[each_name] = all_kept
    return all_samples_by_account


def _status_payload(all_pool_accounts: Sequence[policy.PoolAccount], all_ledger: dict[str, object], now: int) -> dict[str, object]:
    all_marks_by_account = _marks_by_account(all_ledger)
    return {
        "accounts": [policy.account_entry(each_account, all_ledger, now) for each_account in all_pool_accounts],
        "reservations": [
            {each_key: each_field for each_key, each_field in each_reservation.items() if each_key != "owner"}
            for each_reservation in all_ledger["reservations"].values()
            if policy.is_reservation_live(each_reservation, now)
        ],
        "spent": {
            each_name: spent for each_name, each_marks in all_marks_by_account.items() if (spent := policy.live_spent(each_marks, now))
        },
        "capabilities": {
            each_name: {each_capability: CAPABILITY_MISSING for each_capability in sorted(missing)}
            for each_name, each_marks in all_marks_by_account.items()
            if (missing := policy.missing_capabilities(each_marks, now))
        },
        "samples": _samples_by_account(all_marks_by_account),
        "state_directory": str(pool_ledger.pool_state_directory()),
    }


def _status_cli(parsed: argparse.Namespace) -> int:
    now = _now()
    all_pool_accounts = policy.read_pool_accounts(policy.pool_roster(None), now)
    print(json.dumps(_status_payload(all_pool_accounts, pool_ledger.default_ledger().load()[0], now)))
    return 0


def _add_select_arguments(command: argparse.ArgumentParser) -> None:
    command.add_argument("--job-id", required=True)
    command.add_argument("--workload", required=True)
    command.add_argument("--eligible", default=None)
    command.add_argument("--exclude", action="append", default=[])
    command.add_argument("--require-model", default=None)
    command.add_argument("--require-tool", action="append", default=[])
    command.add_argument("--estimate", type=float, default=None)
    command.add_argument("--observe", action="store_true")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="account_broker.py pool", description="Pooled Codex account selection.")
    verbs = parser.add_subparsers(dest="verb", required=True)
    for each_verb, each_handler in (
        (VERB_SELECT, _select_cli), (VERB_HEARTBEAT, _heartbeat_cli), (VERB_RELEASE, _release_cli), (VERB_STATUS, _status_cli),
    ):
        command = verbs.add_parser(each_verb)
        command.set_defaults(handler=each_handler)
        command.add_argument(PRODUCT_ARGUMENT, choices=[CODEX_PRODUCT], required=True)
        if each_verb == VERB_SELECT:
            _add_select_arguments(command)
        if each_verb in (VERB_HEARTBEAT, VERB_RELEASE):
            command.add_argument("--reservation-id", required=True)
        if each_verb == VERB_RELEASE:
            command.add_argument("--outcome", required=True)
    return parser


def _without_product_option(all_arguments: Sequence[str]) -> list[str]:
    all_remaining = list(all_arguments)
    for each_index, each_token in enumerate(all_remaining[:-1]):
        if each_token == PRODUCT_ARGUMENT and all_remaining[each_index + 1] == CODEX_PRODUCT:
            del all_remaining[each_index : each_index + PRODUCT_OPTION_TOKEN_COUNT]
            break
    return all_remaining


def _jobs_cli(all_arguments: Sequence[str]) -> int:
    try:
        jobs_module = importlib.import_module(POOL_JOBS_MODULE_NAME)
    except ModuleNotFoundError as error:
        if error.name != POOL_JOBS_MODULE_NAME:
            raise
        print(POOL_JOBS_MISSING_MESSAGE, file=sys.stderr)
        return CONFIGURATION_ERROR_EXIT_CODE
    return jobs_module.main(_without_product_option(all_arguments))


def main(all_arguments: Sequence[str]) -> int:
    """Run one pool verb.

    ``job`` and the tokens after it go to ``codex_pool_jobs.main``, with the
    first ``--product codex`` pair among them dropped. ``select``,
    ``heartbeat``, ``release`` and ``status`` run here.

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
