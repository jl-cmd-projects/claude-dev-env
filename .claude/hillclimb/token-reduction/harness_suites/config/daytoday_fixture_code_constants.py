"""Code, check and settings texts and the log line formats of the day-to-day fixture."""

REFUND_LOGIC = r'''"""Quote a refund through the __TITLE__ adapter under the rules in policy.py."""

from harbor.adapters.__NAME__ import policy
from harbor.core.refunds import RefundCase

REASON_CODES = {
    "duplicate": policy.REASON_DUPLICATE,
    "fraud": policy.REASON_FRAUD,
    "customer_request": policy.REASON_CUSTOMER,
}


def _retained_fee(amount_minor: int, is_full: bool) -> int:
    rate = policy.FEE_FULL_BPS if is_full else policy.FEE_PARTIAL_BPS
    floor = policy.FEE_FLOOR_FULL_MINOR if is_full else policy.FEE_FLOOR_PARTIAL_MINOR
    cap = policy.FEE_CAP_FULL_MINOR if is_full else policy.FEE_CAP_PARTIAL_MINOR
    return max(floor, min(cap, amount_minor * rate // 10_000))


def quote_refund(case: RefundCase) -> dict[str, object]:
    if case.sequence > policy.MAX_REFUNDS_PER_PAYMENT:
        return {"decision": "rejected", "why": "refund-limit"}
    if case.amount_minor > case.remaining_minor:
        return {"decision": "rejected", "why": "exceeds-remaining"}
    is_full = case.amount_minor == case.remaining_minor
    window = policy.WINDOW_FULL_DAYS if is_full else policy.WINDOW_PARTIAL_DAYS
    if case.age_days > window:
        return {"decision": "rejected", "why": "too-old"}
    minimum = policy.MIN_REFUND_FULL_MINOR if is_full else policy.MIN_REFUND_PARTIAL_MINOR
    if case.amount_minor < minimum:
        return {"decision": "rejected", "why": "below-minimum"}
    fee = _retained_fee(case.amount_minor, is_full)
    review = policy.REVIEW_FULL_MINOR if is_full else policy.REVIEW_PARTIAL_MINOR
    settles = policy.SETTLE_FULL_DAYS if is_full else policy.SETTLE_PARTIAL_DAYS
    return {
        "decision": "review" if case.amount_minor >= review else "accepted",
        "kind": "full" if is_full else "partial",
        "retained_fee_minor": fee,
        "net_minor": case.amount_minor - fee,
        "settles_in_days": settles,
        "reason_code": REASON_CODES[case.reason],
        "retry_attempts": policy.RETRY_ATTEMPTS,
        "retry_spacing_seconds": policy.RETRY_SPACING_SECONDS,
    }
'''

REPORT_LOGIC = r'''"""Settle one line of the __TITLE__ daily report under the rules in policy.py."""

from harbor.core.settlement import SettlementLine
from harbor.reports.__NAME__ import policy


def _rounded(amount_minor: int) -> int:
    increment = policy.ROUNDING_MINOR
    return (amount_minor + increment // 2) // increment * increment


def settle_line(line: SettlementLine) -> dict[str, object]:
    is_card = line.method == "card"
    cutoff = policy.CUTOFF_CARD_HOUR if is_card else policy.CUTOFF_TRANSFER_HOUR
    day_shift = 1 if line.local_hour >= cutoff else 0
    fee_rate = policy.FEE_CARD_BPS if is_card else policy.FEE_TRANSFER_BPS
    reserve_rate = policy.RESERVE_CARD_BPS if is_card else policy.RESERVE_TRANSFER_BPS
    fee = _rounded(line.amount_minor * fee_rate // 10_000)
    reserve = _rounded(line.amount_minor * reserve_rate // 10_000)
    net = line.amount_minor - fee - reserve
    small = policy.SMALL_CARD_MINOR if is_card else policy.SMALL_TRANSFER_MINOR
    release = policy.RELEASE_CARD_DAYS if is_card else policy.RELEASE_TRANSFER_DAYS
    return {
        "bucket": "small" if line.amount_minor < small else "standard",
        "fee_minor": fee,
        "reserve_minor": reserve,
        "net_minor": net,
        "reserve_release_days": release + day_shift,
        "payout": "held" if net < policy.PAYOUT_MINIMUM_MINOR else "scheduled",
        "payout_in_days": policy.PAYOUT_LAG_DAYS + day_shift,
        "chargeback_hold_days": policy.CHARGEBACK_HOLD_DAYS,
    }
'''

DELIVERY_LOGIC = r'''"""Accept or refuse one __TITLE__ webhook delivery under the rules in policy.py."""

from harbor.core.deliveries import Delivery
from harbor.webhooks.__NAME__ import policy

EVENT_CODES = {
    "payment.succeeded": policy.CODE_PAYMENT_SUCCEEDED,
    "payment.failed": policy.CODE_PAYMENT_FAILED,
    "refund.created": policy.CODE_REFUND_CREATED,
    "dispute.opened": policy.CODE_DISPUTE_OPENED,
}


def _refused(why: str, is_v2: bool) -> dict[str, object]:
    retry_after = policy.RETRY_AFTER_V2_SECONDS if is_v2 else policy.RETRY_AFTER_V1_SECONDS
    return {"accepted": False, "why": why, "retry_after_seconds": retry_after}


def accept_delivery(delivery: Delivery) -> dict[str, object]:
    is_v2 = delivery.version == "v2"
    replay = policy.REPLAY_V2_SECONDS if is_v2 else policy.REPLAY_V1_SECONDS
    if delivery.age_seconds > replay:
        return _refused("stale", is_v2)
    body_limit = policy.BODY_LIMIT_V2_KB if is_v2 else policy.BODY_LIMIT_V1_KB
    if delivery.body_kb > body_limit:
        return _refused("too-large", is_v2)
    batch_limit = policy.BATCH_LIMIT_V2 if is_v2 else policy.BATCH_LIMIT_V1
    if delivery.batch_size > batch_limit:
        return _refused("batch-too-large", is_v2)
    return {
        "accepted": True,
        "event_code": EVENT_CODES[delivery.event],
        "dedupe_minutes": policy.DEDUPE_WINDOW_MINUTES,
    }
'''

CORE_REFUNDS = r'''"""The refund request every adapter quotes."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RefundCase:
    amount_minor: int
    remaining_minor: int
    age_days: int
    sequence: int
    reason: str
'''

CORE_SETTLEMENT = r'''"""One booked line of a regional daily settlement report."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SettlementLine:
    method: str
    amount_minor: int
    local_hour: int
'''

CORE_DELIVERIES = r'''"""One webhook delivery as a partner consumer sees it."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Delivery:
    version: str
    age_seconds: int
    body_kb: int
    batch_size: int
    event: str
'''

CHECK_HEADER = r'''"""Check each __GROUP__'s __OBJECTS__ against the signed expectations in tests/cases/__CASES__/.

The cases of each __GROUP__ come in stages. A stage runs only when every
earlier stage of that __GROUP__ matched, so a fix can bring the next stage's
differences into view; the cases of a stage that did not run are listed as
waiting. Every case that runs prints one line to stderr: its input, the
outcome the code gave and whether the digest of that outcome matches the
expectation that the rules in force give. The expectations are digests, so
this file cannot tell you the right outcome; the rules documents under
__DOCS__/ can.
"""

import hashlib
import importlib
import json
import sys
import unittest
from pathlib import Path

from __CASE_MODULE__ import __CASE_CLASS__

CASE_DIRECTORY = Path(__file__).resolve().parent / "cases" / "__CASES__"


def _digest(outcome: dict[str, object]) -> str:
    text = json.dumps(outcome, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:__DIGEST_LENGTH__]


def _pairs(values: dict[str, object]) -> str:
    return " ".join(f"{key}={value}" for key, value in values.items())


class _ScopeCheck(unittest.TestCase):
    scope = ""

    def _check_scope(self) -> None:
        module = importlib.import_module(f"__PACKAGE__.{self.scope}.__MODULE__")
        case_path = CASE_DIRECTORY / f"{self.scope}.json"
        all_cases = json.loads(case_path.read_text(encoding="utf-8"))
        stage_count = max(case["stage"] for case in all_cases)
        sys.stderr.write(
            f"\n== {self.scope}: {len(all_cases)} cases in {stage_count} stages ==\n"
        )
        failed_stage = 0
        all_mismatches = []
        for case in all_cases:
            if failed_stage and case["stage"] > failed_stage:
                sys.stderr.write(
                    f"{self.scope} {case['case']} {_pairs(case['input'])}"
                    f" -> waiting on stage {failed_stage}\n"
                )
                continue
            outcome = module.__FUNCTION__(__CASE_CLASS__(**case["input"]))
            verdict = "ok" if _digest(outcome) == case["expected"] else "MISMATCH"
            sys.stderr.write(
                f"{self.scope} {case['case']} {_pairs(case['input'])}"
                f" -> {_pairs(outcome)} [{verdict}]\n"
            )
            if verdict != "ok":
                all_mismatches.append(case["case"])
                failed_stage = case["stage"]
        summary = f"{len(all_mismatches)} of {len(all_cases)} cases differ"
        if failed_stage:
            summary += f"; stage {failed_stage} of {stage_count} stopped the run"
        sys.stderr.write(f"== {self.scope}: {summary} ==\n")
        if all_mismatches:
            self.fail(f"{self.scope}: {summary}")
'''

CHECK_SCOPE_CLASS = r"""

class __CLASS__Check(_ScopeCheck):
    scope = "__NAME__"

    def test_cases(self) -> None:
        self._check_scope()
"""

OPS_TIMEOUT_KEY = "PRODUCTION_REQUEST_TIMEOUT"
OPS_RETRIES_KEY = "PRODUCTION_RETRIES"
ALL_OPS_DEV_KEYS = (
    ("REQUEST_TIMEOUT_SECONDS", "STAGING_REQUEST_TIMEOUT"),
    ("CONNECT_TIMEOUT_SECONDS", "STAGING_CONNECT_TIMEOUT"),
    ("RETRY_COUNT", "STAGING_RETRIES"),
)

SETTINGS_MODULE = r'''"""Local development settings of the __TITLE__ adapter.

Staging and production values are not kept here: ops applies them at deploy
time from the runbook and change records under docs/ops/__NAME__/.
"""

PROVIDER_NAME = "__NAME__"
API_BASE_URL = "https://api.__NAME__.example/v1"
'''

ALL_LOG_TRAP_KEYS = (
    "CLOCK_OFFSET_API",
    "FAILURE_FLOOR_BATCH",
    "CLOCK_OFFSET_BATCH",
    "FAILURE_FLOOR_API",
)

ALL_LOG_FORMATS = {
    "fxrates": (
        "log",
        "Each line is six fields separated by `|`: the local date, the local time, the component, the result code, the merchant account and the currency pair.",
    ),
    "gateway": (
        "jsonl",
        "Each line is one JSON object: `ts` is the local date and time, `component` the component, `status` the result code, `merchant` the merchant account and `route` the API route.",
    ),
    "ledger": (
        "log",
        "Each line starts with the local date and the local time, then `key=value` fields: `component`, `code` (the result code), `account` (the merchant account) and `op`.",
    ),
    "notifier": (
        "csv",
        "The file is CSV with a header row: `sent_at` is the local date and time, `component` the component, `result` the result code, `merchant_account` the merchant account and `channel` the channel.",
    ),
    "payouts": (
        "log",
        "Each line starts with the local date and time in square brackets, then the component, the result code, the merchant account and the payout id, separated by spaces.",
    ),
    "risk": (
        "jsonl",
        "Each line is one JSON object: `at` is the local date and time, `part` the component, `rc` the result code, `acct` the merchant account and `check` the risk check.",
    ),
}
ALL_GATEWAY_ROUTES = ("/v1/charges", "/v1/refunds", "/v1/payouts", "/v1/customers")
ALL_LEDGER_OPERATIONS = ("post", "reverse", "hold", "release")
ALL_NOTIFIER_CHANNELS = ("email", "sms", "webhook", "push")
ALL_RISK_CHECKS = ("velocity", "device", "geo", "amount", "bin")
ALL_CURRENCY_PAIRS = ("EURUSD", "GBPUSD", "USDJPY", "USDSGD", "EURSEK", "USDBRL")

REFUND_LIMIT_KEY = "MAX_REFUNDS_PER_PAYMENT"
RETRY_ATTEMPTS_KEY = "RETRY_ATTEMPTS"
RETRY_SPACING_KEY = "RETRY_SPACING_SECONDS"
ROUNDING_KEY = "ROUNDING_MINOR"
PAYOUT_MINIMUM_KEY = "PAYOUT_MINIMUM_MINOR"
PAYOUT_LAG_KEY = "PAYOUT_LAG_DAYS"
CHARGEBACK_HOLD_KEY = "CHARGEBACK_HOLD_DAYS"
DEDUPE_WINDOW_KEY = "DEDUPE_WINDOW_MINUTES"
CLOCK_OFFSET_PREFIX = "CLOCK_OFFSET"
FAILURE_FLOOR_PREFIX = "FAILURE_FLOOR"
CARD_METHOD = "card"
ALL_REPORT_METHODS = (CARD_METHOD, "transfer")
ALL_REFUND_REASONS = ("duplicate", "fraud", "customer_request")
ALL_REFUND_REASON_KEYS = {
    "duplicate": "REASON_DUPLICATE",
    "fraud": "REASON_FRAUD",
    "customer_request": "REASON_CUSTOMER",
}
ALL_DELIVERY_EVENTS = (
    "payment.succeeded",
    "payment.failed",
    "refund.created",
    "dispute.opened",
)
ALL_DELIVERY_EVENT_KEYS = {
    "payment.succeeded": "CODE_PAYMENT_SUCCEEDED",
    "payment.failed": "CODE_PAYMENT_FAILED",
    "refund.created": "CODE_REFUND_CREATED",
    "dispute.opened": "CODE_DISPUTE_OPENED",
}
AMOUNT_FLOOR_MINOR = 50
PERCENT_BOUND = 100
FULL_REFUND_PERCENT = 45
PARTIAL_REFUND_PERCENT = 7
COMMON_SEQUENCE_PERCENT = 80
COMMON_SEQUENCE_BOUND = 8
RARE_SEQUENCE_BOUND = 34
REFUND_AGE_BOUND_DAYS = 600
HOURS_PER_DAY = 24
ALL_REFUND_AMOUNT_SCALES = (2000, 20000, 200000, 500000)
ALL_REPORT_AMOUNT_SCALES = (2000, 20000, 200000, 600000)
ALL_DELIVERY_VERSIONS = ("v1", "v2")
ALL_DELIVERY_AGE_SCALES = (300, 1200, 2400)
ALL_DELIVERY_BODY_SCALES = (64, 512, 1300)
ALL_DELIVERY_BATCH_SCALES = (20, 200, 600)
OVER_REMAINING_FACTOR = 2
SAMPLE_CASE_ID = "s0c00"
MARGIN_SIDES = 2
