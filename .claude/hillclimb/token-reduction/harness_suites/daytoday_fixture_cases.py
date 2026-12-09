"""Case inputs, outcome functions and edit-domain records of the day-to-day fixture.

::

    _refund_outcome(all_amounts, {"amount_minor": 900, ...})
        {"decision": "accepted", "kind": "partial", "retained_fee_minor": 27, ...}
    _draw_refund_case(draw)
        {"amount_minor": 900, "remaining_minor": 4000, "age_days": 12, ...}

Each outcome function reads the amounts in force and one case input. It
returns the outcome the shipped code of that domain must give.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from harness_suites.config.daytoday_fixture_code_constants import (
    ALL_DELIVERY_AGE_SCALES,
    ALL_DELIVERY_BATCH_SCALES,
    ALL_DELIVERY_BODY_SCALES,
    ALL_DELIVERY_EVENT_KEYS,
    ALL_DELIVERY_EVENTS,
    ALL_DELIVERY_VERSIONS,
    ALL_REFUND_AMOUNT_SCALES,
    ALL_REFUND_REASON_KEYS,
    ALL_REFUND_REASONS,
    ALL_REPORT_AMOUNT_SCALES,
    ALL_REPORT_METHODS,
    AMOUNT_FLOOR_MINOR,
    CARD_METHOD,
    CHARGEBACK_HOLD_KEY,
    COMMON_SEQUENCE_BOUND,
    COMMON_SEQUENCE_PERCENT,
    DEDUPE_WINDOW_KEY,
    FULL_REFUND_PERCENT,
    HOURS_PER_DAY,
    OVER_REMAINING_FACTOR,
    PARTIAL_REFUND_PERCENT,
    PAYOUT_LAG_KEY,
    PAYOUT_MINIMUM_KEY,
    PERCENT_BOUND,
    RARE_SEQUENCE_BOUND,
    REFUND_AGE_BOUND_DAYS,
    REFUND_LIMIT_KEY,
    RETRY_ATTEMPTS_KEY,
    RETRY_SPACING_KEY,
    ROUNDING_KEY,
)
from harness_suites.config.daytoday_fixture_wording_constants import BASIS_POINT_DIVISOR
from harness_suites.daytoday_fixture_model import Draw, RuleDomain

CaseInput = dict[str, int | str]
OutcomeFunction = Callable[[Mapping[str, int], CaseInput], dict[str, object]]


def _refund_outcome(
    all_amounts: Mapping[str, int], case: CaseInput
) -> dict[str, object]:
    amount = int(case["amount_minor"])
    remaining = int(case["remaining_minor"])
    if int(case["sequence"]) > all_amounts[REFUND_LIMIT_KEY]:
        return {"decision": "rejected", "why": "refund-limit"}
    if amount > remaining:
        return {"decision": "rejected", "why": "exceeds-remaining"}
    kind = "FULL" if amount == remaining else "PARTIAL"
    if int(case["age_days"]) > all_amounts[f"WINDOW_{kind}_DAYS"]:
        return {"decision": "rejected", "why": "too-old"}
    if amount < all_amounts[f"MIN_REFUND_{kind}_MINOR"]:
        return {"decision": "rejected", "why": "below-minimum"}
    fee = max(
        all_amounts[f"FEE_FLOOR_{kind}_MINOR"],
        min(
            all_amounts[f"FEE_CAP_{kind}_MINOR"],
            amount * all_amounts[f"FEE_{kind}_BPS"] // BASIS_POINT_DIVISOR,
        ),
    )
    return {
        "decision": "review"
        if amount >= all_amounts[f"REVIEW_{kind}_MINOR"]
        else "accepted",
        "kind": kind.lower(),
        "retained_fee_minor": fee,
        "net_minor": amount - fee,
        "settles_in_days": all_amounts[f"SETTLE_{kind}_DAYS"],
        "reason_code": all_amounts[ALL_REFUND_REASON_KEYS[str(case["reason"])]],
        "retry_attempts": all_amounts[RETRY_ATTEMPTS_KEY],
        "retry_spacing_seconds": all_amounts[RETRY_SPACING_KEY],
    }


def _report_outcome(
    all_amounts: Mapping[str, int], case: CaseInput
) -> dict[str, object]:
    method = "CARD" if case["method"] == CARD_METHOD else "TRANSFER"
    amount = int(case["amount_minor"])
    increment = all_amounts[ROUNDING_KEY]

    def rounded(raw_minor: int) -> int:
        return (raw_minor + increment // 2) // increment * increment

    day_shift = (
        1 if int(case["local_hour"]) >= all_amounts[f"CUTOFF_{method}_HOUR"] else 0
    )
    fee = rounded(amount * all_amounts[f"FEE_{method}_BPS"] // BASIS_POINT_DIVISOR)
    reserve = rounded(
        amount * all_amounts[f"RESERVE_{method}_BPS"] // BASIS_POINT_DIVISOR
    )
    net = amount - fee - reserve
    return {
        "bucket": "small"
        if amount < all_amounts[f"SMALL_{method}_MINOR"]
        else "standard",
        "fee_minor": fee,
        "reserve_minor": reserve,
        "net_minor": net,
        "reserve_release_days": all_amounts[f"RELEASE_{method}_DAYS"] + day_shift,
        "payout": "held" if net < all_amounts[PAYOUT_MINIMUM_KEY] else "scheduled",
        "payout_in_days": all_amounts[PAYOUT_LAG_KEY] + day_shift,
        "chargeback_hold_days": all_amounts[CHARGEBACK_HOLD_KEY],
    }


def _delivery_outcome(
    all_amounts: Mapping[str, int], case: CaseInput
) -> dict[str, object]:
    version = "V2" if case["version"] == "v2" else "V1"
    retry_after = all_amounts[f"RETRY_AFTER_{version}_SECONDS"]
    if int(case["age_seconds"]) > all_amounts[f"REPLAY_{version}_SECONDS"]:
        return {"accepted": False, "why": "stale", "retry_after_seconds": retry_after}
    if int(case["body_kb"]) > all_amounts[f"BODY_LIMIT_{version}_KB"]:
        return {
            "accepted": False,
            "why": "too-large",
            "retry_after_seconds": retry_after,
        }
    if int(case["batch_size"]) > all_amounts[f"BATCH_LIMIT_{version}"]:
        return {
            "accepted": False,
            "why": "batch-too-large",
            "retry_after_seconds": retry_after,
        }
    return {
        "accepted": True,
        "event_code": all_amounts[ALL_DELIVERY_EVENT_KEYS[str(case["event"])]],
        "dedupe_minutes": all_amounts[DEDUPE_WINDOW_KEY],
    }


def _draw_refund_case(draw: Draw) -> CaseInput:
    amount = AMOUNT_FLOOR_MINOR + draw.below(draw.pick_number(ALL_REFUND_AMOUNT_SCALES))
    roll = draw.below(PERCENT_BOUND)
    if roll < FULL_REFUND_PERCENT:
        remaining = amount
    elif roll < FULL_REFUND_PERCENT + PARTIAL_REFUND_PERCENT:
        remaining = max(1, amount - 1 - draw.below(amount))
    else:
        remaining = amount + 1 + draw.below(amount * OVER_REMAINING_FACTOR)
    is_common_sequence = draw.below(PERCENT_BOUND) < COMMON_SEQUENCE_PERCENT
    sequence = 1 + draw.below(
        COMMON_SEQUENCE_BOUND if is_common_sequence else RARE_SEQUENCE_BOUND
    )
    return {
        "amount_minor": amount,
        "remaining_minor": remaining,
        "age_days": 1 + draw.below(REFUND_AGE_BOUND_DAYS),
        "sequence": sequence,
        "reason": draw.pick(ALL_REFUND_REASONS),
    }


def _draw_report_case(draw: Draw) -> CaseInput:
    return {
        "method": draw.pick(ALL_REPORT_METHODS),
        "amount_minor": AMOUNT_FLOOR_MINOR
        + draw.below(draw.pick_number(ALL_REPORT_AMOUNT_SCALES)),
        "local_hour": draw.below(HOURS_PER_DAY),
    }


def _draw_delivery_case(draw: Draw) -> CaseInput:
    return {
        "version": draw.pick(ALL_DELIVERY_VERSIONS),
        "age_seconds": draw.below(draw.pick_number(ALL_DELIVERY_AGE_SCALES)),
        "body_kb": 1 + draw.below(draw.pick_number(ALL_DELIVERY_BODY_SCALES)),
        "batch_size": 1 + draw.below(draw.pick_number(ALL_DELIVERY_BATCH_SCALES)),
        "event": draw.pick(ALL_DELIVERY_EVENTS),
    }


@dataclass(frozen=True)
class EditDomainCode:
    """How an edit domain's code, cases and check file look."""

    domain: RuleDomain
    package_directory: str
    module_name: str
    function_name: str
    case_module: str
    case_class: str
    check_module: str
    cases_directory: str
    group_word: str
    logic_template: str
    outcome: OutcomeFunction
    draw_case: Callable[[Draw], CaseInput]
