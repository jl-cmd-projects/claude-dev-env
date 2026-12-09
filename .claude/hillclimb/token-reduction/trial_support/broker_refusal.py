"""Label one account broker refusal by its cause and say whether a wait can clear it.

The broker's exit code and its report's structured fields decide the cause;
the reason text is never parsed. ``classify_broker_exit`` reads, in order::

    last attempt status model_blocked        broker-model-blocked      runner exit 8
    last attempt status sign_in_failed       broker-sign-in-refused    runner exit 7
    last attempt status usage_limited        broker-usage-limited      runner exit 6
                                             (a usage limit, or an account block the broker records the same way)
    broker exit 3, wait_cause meter_unread, every meter_unread_details entry signed_out
                                             broker-sign-in-refused    runner exit 7
    broker exit 3, wait_cause meter_unread   broker-wait-meter-unread  waitable; runner exit 5 once the waits run out
    broker exit 3, wait_cause no_room or outside_roster_spent
                                             broker-wait-no-room or broker-wait-outside-roster-spent; runner exit 6
    broker exit 3, no known wait_cause       broker-wait               runner exit 5
    broker exit 4, last attempt advisor_blocked (a broker from before exit 5)
                                             advisor-blocked           no stop
    broker exit 4, every meter_unread_details entry signed_out
                                             broker-sign-in-refused    runner exit 7
    broker exit 4, otherwise                 broker-no-usable-account  runner exit 5
    broker exit 5, product codex, child exit 127
                                             codex-not-started         runner exit 5; codex never ran
    broker exit 5, product codex, otherwise  codex-command-failed      no stop; codex ran and exited non-zero
    broker exit 5, product claude            advisor-blocked           no stop
    (the exit 5 rows apply after the three attempt statuses above)
    broker exit 6                            broker-unknown-account-digest, broker-ambiguous-account-digest
                                             or broker-account-digest-refused; runner exit 5
    any other exit                           nonzero-exit              runner exit 5

The product is ``claude`` unless the caller names ``codex``. For Codex the
broker's exit 5 means the command it ran exited non-zero, and the report's
``child_exit_code`` 127 means the relay could not start ``codex`` at all.
``has_claude_run`` reads "the product's command ran": the report holds an
``attempt`` event whose status is not ``start_failed``. For the two Codex
exit 5 labels, ``child_exit_code`` decides it instead: ``codex-not-started``
reads as not run, and ``codex-command-failed`` reads as run. A refusal from a
launch where claude never ran always carries a runner exit: the one the table names, else runner exit 5.
After claude ran, only an attempt status the table names (runner exit 8, 7 or
6) carries one, so a broker exit 3 or 4 that follows another attempt status
carries none, and the runner records that trial and goes on.

``final_decision.meter_unread_details`` is a list of objects with
``http_status`` (an integer or null), ``retry_at`` (UTC ISO text or null) and
``signed_out`` (a boolean). A report without the list reads as an unknown
cause, and so does each value of the wrong JSON type: an entry that is not an
object, an ``http_status`` that is not an integer, a ``retry_at`` that is not
parseable text and a ``signed_out`` that is not ``true`` read as absent. So a
malformed report is never signed out and never rate limited, and its unread
meter waits on the plain backoff.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from trial_support.config.constants import (
    ADVISOR_BLOCKED_STATUS,
    ALL_BROKER_WAIT_CAUSES,
    ALL_QUOTA_WAIT_CAUSES,
    AMBIGUOUS_ACCOUNT_DIGEST_EVENT,
    ATTEMPT_EVENT_TYPE,
    ATTEMPT_EXIT_CODE_KEY,
    ATTEMPT_SPENT_UNTIL_KEY,
    ATTEMPT_STATUS_KEY,
    BROKER_ADVISOR_BLOCKED_EXIT_CODE,
    BROKER_NO_USABLE_ACCOUNT_EXIT_CODE,
    BROKER_UNKNOWN_ACCOUNT_DIGEST_EXIT_CODE,
    BROKER_WAIT_EXIT_CODE,
    DECISION_RETRY_AT_KEY,
    DETAIL_HTTP_STATUS_KEY,
    DETAIL_RETRY_AT_KEY,
    DETAIL_SIGNED_OUT_KEY,
    EVENT_TYPE_KEY,
    EVENTS_KEY,
    FAILURE_ADVISOR_BLOCKED,
    FAILURE_BROKER_ACCOUNT_DIGEST_REFUSED,
    FAILURE_BROKER_AMBIGUOUS_ACCOUNT_DIGEST,
    FAILURE_BROKER_MODEL_BLOCKED,
    FAILURE_BROKER_NO_USABLE_ACCOUNT,
    FAILURE_BROKER_SIGN_IN_REFUSED,
    FAILURE_BROKER_UNKNOWN_ACCOUNT_DIGEST,
    FAILURE_BROKER_USAGE_LIMITED,
    FAILURE_BROKER_WAIT,
    FAILURE_EXIT_CODE,
    FINAL_DECISION_KEY,
    HTTP_STATUS_SEPARATOR,
    LABEL_WORD_SEPARATOR,
    METER_PREFLIGHT_DELAY_FACTOR,
    METER_PREFLIGHT_FIRST_DELAY_SECONDS,
    METER_PREFLIGHT_MAX_DELAY_SECONDS,
    METER_PREFLIGHT_NEXT_CHECK_MARGIN_SECONDS,
    METER_UNREAD_DETAILS_KEY,
    METER_UNREAD_WAIT_CAUSE,
    MODEL_BLOCKED_STATUS,
    RATE_LIMITED_HTTP_STATUS,
    RUNNER_MODEL_BLOCKED_EXIT_CODE,
    RUNNER_NO_METER_READING_EXIT_CODE,
    RUNNER_QUOTA_SPENT_EXIT_CODE,
    RUNNER_SIGN_IN_REJECTED_EXIT_CODE,
    SIGN_IN_FAILED_STATUS,
    START_FAILED_STATUS,
    UNKNOWN_ACCOUNT_DIGEST_EVENT,
    USAGE_LIMITED_STATUS,
    WAIT_CAUSE_KEY,
    WAIT_CAUSE_WORD_SEPARATOR,
)
from trial_support.config.suite_constants import (
    BROKER_CHILD_EXIT_CODE_KEY,
    CHILD_NOT_STARTED_EXIT_CODE,
    CLAUDE_BROKER_PRODUCT,
    CODEX_BROKER_PRODUCT,
    FAILURE_CODEX_COMMAND_FAILED,
    FAILURE_CODEX_NOT_STARTED,
)
from trial_support.provenance import report_mapping, report_text


@dataclass(frozen=True)
class UnreadDetail:
    http_status: int | None
    retry_at: datetime | None
    is_signed_out: bool


@dataclass(frozen=True)
class BrokerRefusal:
    label: str
    detail: str
    runner_exit_code: int | None
    is_waitable: bool
    has_claude_run: bool
    all_decision_fields: dict[str, object] = field(default_factory=dict)


def parse_utc(time_text: object) -> datetime | None:
    """Return one report time as an aware datetime, or None when it is not parseable text.

    ::

        "2026-12-06T12:05:00+00:00"   ->  2026-12-06 12:05:00 UTC
        "2026-12-06T12:05:00"         ->  2026-12-06 12:05:00 UTC
        "soon", 7, None               ->  None

    Args:
        time_text: A report value, such as ``final_decision.retry_at``.

    Returns:
        The time, read as UTC when it carries no offset, or None.
    """
    if not isinstance(time_text, str):
        return None
    try:
        parsed = datetime.fromisoformat(time_text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def _unread_detail(entry: object) -> UnreadDetail:
    if not isinstance(entry, dict):
        return UnreadDetail(None, None, False)
    http_status = entry.get(DETAIL_HTTP_STATUS_KEY)
    return UnreadDetail(
        http_status if type(http_status) is int else None,
        parse_utc(entry.get(DETAIL_RETRY_AT_KEY)),
        entry.get(DETAIL_SIGNED_OUT_KEY) is True,
    )


def unread_details(all_decision_fields: dict[str, object]) -> tuple[UnreadDetail, ...]:
    """Return one entry per ``final_decision.meter_unread_details`` element, in report order.

    ::

        [{"http_status": 429, "retry_at": "<UTC>", "signed_out": false}]  ->  (UnreadDetail(429, <time>, False),)
        [7, {"http_status": "429", "signed_out": "yes"}]                   ->  (UnreadDetail(None, None, False),) * 2
        no list, or "x" in its place                                       ->  ()

    Args:
        all_decision_fields: The broker report's ``final_decision``.

    Returns:
        The entries, each value of the wrong type read as absent.
    """
    all_entries = all_decision_fields.get(METER_UNREAD_DETAILS_KEY)
    if not isinstance(all_entries, list):
        return ()
    return tuple(_unread_detail(each_entry) for each_entry in all_entries)


def is_signed_out(all_decision_fields: dict[str, object]) -> bool:
    """Return whether the broker reports every unread meter signed out.

    Args:
        all_decision_fields: The broker report's ``final_decision``.

    Returns:
        True when ``meter_unread_details`` has at least one entry and every
        entry's ``signed_out`` is ``true``.
    """
    all_details = unread_details(all_decision_fields)
    return bool(all_details) and all(
        each_detail.is_signed_out for each_detail in all_details
    )


def is_rate_limited(all_decision_fields: dict[str, object]) -> bool:
    """Return whether any unread meter read ended in HTTP 429.

    Args:
        all_decision_fields: The broker report's ``final_decision``.

    Returns:
        True when an entry's ``http_status`` is the integer 429.
    """
    return any(
        each_detail.http_status == RATE_LIMITED_HTTP_STATUS
        for each_detail in unread_details(all_decision_fields)
    )


def retry_at(all_decision_fields: dict[str, object]) -> datetime | None:
    """Return the end of the broker's soonest probe hold.

    Args:
        all_decision_fields: The broker report's ``final_decision``.

    Returns:
        ``final_decision.retry_at`` when it parses, else the soonest parseable
        ``retry_at`` among ``meter_unread_details``, else None.
    """
    decision_retry_at = parse_utc(all_decision_fields.get(DECISION_RETRY_AT_KEY))
    if decision_retry_at is not None:
        return decision_retry_at
    all_detail_times = [
        each_detail.retry_at
        for each_detail in unread_details(all_decision_fields)
        if each_detail.retry_at is not None
    ]
    return min(all_detail_times, default=None)


def signed_out_text(all_decision_fields: dict[str, object]) -> str:
    """Return what the broker reports about a signed-out account.

    ::

        entries with http_status 401 and 403   ->  "the usage endpoint rejected the sign-in (HTTP 401, 403)"
        entries with no http_status            ->  "no usable sign-in token"

    Args:
        all_decision_fields: The broker report's ``final_decision``.

    Returns:
        The text, naming each HTTP status in report order.
    """
    all_statuses = [
        str(each_detail.http_status)
        for each_detail in unread_details(all_decision_fields)
        if each_detail.http_status is not None
    ]
    if not all_statuses:
        return "no usable sign-in token"
    return f"the usage endpoint rejected the sign-in (HTTP {HTTP_STATUS_SEPARATOR.join(all_statuses)})"


def wait_seconds(
    wait_index: int, all_decision_fields: dict[str, object], now: datetime
) -> float:
    """Return how long to wait before the broker reads an unread meter again.

    ::

        wait 0, no rate limit                          ->  60 s
        wait 2, no rate limit                          ->  240 s
        wait 0, HTTP 429, retry_at in 300 s            ->  305 s
        wait 0, HTTP 429, retry_at in 2 hours          ->  1230 s
        wait 0, HTTP 429, no parseable retry_at        ->  60 s

    Args:
        wait_index: How many waits came before this one.
        all_decision_fields: The broker report's ``final_decision``.
        now: The current time.

    Returns:
        ``METER_PREFLIGHT_FIRST_DELAY_SECONDS`` times
        ``METER_PREFLIGHT_DELAY_FACTOR`` per earlier wait, raised after an
        HTTP 429 to the broker's ``retry_at`` plus
        ``METER_PREFLIGHT_NEXT_CHECK_MARGIN_SECONDS``, capped at
        ``METER_PREFLIGHT_MAX_DELAY_SECONDS``.
    """
    backoff_seconds = (
        METER_PREFLIGHT_FIRST_DELAY_SECONDS * METER_PREFLIGHT_DELAY_FACTOR**wait_index
    )
    hold_end = (
        retry_at(all_decision_fields) if is_rate_limited(all_decision_fields) else None
    )
    hold_seconds = (
        (hold_end - now).total_seconds() + METER_PREFLIGHT_NEXT_CHECK_MARGIN_SECONDS
        if hold_end is not None
        else 0.0
    )
    return min(max(backoff_seconds, hold_seconds), METER_PREFLIGHT_MAX_DELAY_SECONDS)


def _all_attempt_events(
    all_report_fields: dict[str, object],
) -> list[dict[str, object]]:
    all_events = all_report_fields.get(EVENTS_KEY)
    if not isinstance(all_events, list):
        return []
    return [
        each_event
        for each_event in all_events
        if isinstance(each_event, dict)
        and report_text(each_event, EVENT_TYPE_KEY) == ATTEMPT_EVENT_TYPE
    ]


def _digest_refusal(all_report_fields: dict[str, object]) -> tuple[str, str]:
    all_events = all_report_fields.get(EVENTS_KEY)
    all_event_types = (
        {
            report_text(each_event, EVENT_TYPE_KEY)
            for each_event in all_events
            if isinstance(each_event, dict)
        }
        if isinstance(all_events, list)
        else set()
    )
    if AMBIGUOUS_ACCOUNT_DIGEST_EVENT in all_event_types:
        return (
            FAILURE_BROKER_AMBIGUOUS_ACCOUNT_DIGEST,
            "two or more roster accounts have that digest",
        )
    if UNKNOWN_ACCOUNT_DIGEST_EVENT in all_event_types:
        return (
            FAILURE_BROKER_UNKNOWN_ACCOUNT_DIGEST,
            "no roster account has that digest",
        )
    return (
        FAILURE_BROKER_ACCOUNT_DIGEST_REFUSED,
        "the report names neither an unknown nor an ambiguous digest",
    )


def _attempt_cause(all_attempt_fields: dict[str, object]) -> tuple[str, str, int] | None:
    attempt_status = report_text(all_attempt_fields, ATTEMPT_STATUS_KEY)
    if attempt_status == MODEL_BLOCKED_STATUS:
        return (
            FAILURE_BROKER_MODEL_BLOCKED,
            "the account refused the arm's model without usage credits (model_blocked)",
            RUNNER_MODEL_BLOCKED_EXIT_CODE,
        )
    if attempt_status == SIGN_IN_FAILED_STATUS:
        return (
            FAILURE_BROKER_SIGN_IN_REFUSED,
            "claude reported a sign-in failure (sign_in_failed)",
            RUNNER_SIGN_IN_REJECTED_EXIT_CODE,
        )
    if attempt_status == USAGE_LIMITED_STATUS:
        spent_until = report_text(all_attempt_fields, ATTEMPT_SPENT_UNTIL_KEY)
        hold_text = (
            f"; the broker holds the account until {spent_until}"
            if spent_until is not None
            else ""
        )
        return (
            FAILURE_BROKER_USAGE_LIMITED,
            f"claude hit a usage limit or an account block (usage_limited){hold_text}",
            RUNNER_QUOTA_SPENT_EXIT_CODE,
        )
    return None


def _wait_cause(all_decision_fields: dict[str, object]) -> tuple[str, str, int, bool]:
    wait_cause = report_text(all_decision_fields, WAIT_CAUSE_KEY)
    if wait_cause == METER_UNREAD_WAIT_CAUSE and is_signed_out(all_decision_fields):
        return (
            FAILURE_BROKER_SIGN_IN_REFUSED,
            signed_out_text(all_decision_fields),
            RUNNER_SIGN_IN_REJECTED_EXIT_CODE,
            False,
        )
    if wait_cause not in ALL_BROKER_WAIT_CAUSES:
        return (
            FAILURE_BROKER_WAIT,
            "no known wait_cause in the broker report",
            RUNNER_NO_METER_READING_EXIT_CODE,
            False,
        )
    cause_words = wait_cause.replace(WAIT_CAUSE_WORD_SEPARATOR, LABEL_WORD_SEPARATOR)
    label = f"{FAILURE_BROKER_WAIT}{LABEL_WORD_SEPARATOR}{cause_words}"
    if wait_cause in ALL_QUOTA_WAIT_CAUSES:
        return label, f"wait_cause {wait_cause}", RUNNER_QUOTA_SPENT_EXIT_CODE, False
    rate_note = " (HTTP 429)" if is_rate_limited(all_decision_fields) else ""
    return (
        label,
        f"wait_cause {wait_cause}{rate_note}",
        RUNNER_NO_METER_READING_EXIT_CODE,
        True,
    )


def _exit_cause(
    exit_code: int,
    all_report_fields: dict[str, object],
    all_attempt_fields: dict[str, object],
) -> tuple[str, str, int | None, bool]:
    all_decision_fields = report_mapping(all_report_fields, FINAL_DECISION_KEY)
    claude_exit_detail = f"claude exited {all_attempt_fields.get(ATTEMPT_EXIT_CODE_KEY)}"
    is_advisor_blocked = (
        report_text(all_attempt_fields, ATTEMPT_STATUS_KEY) == ADVISOR_BLOCKED_STATUS
    )
    if exit_code == BROKER_WAIT_EXIT_CODE:
        return _wait_cause(all_decision_fields)
    if exit_code == BROKER_ADVISOR_BLOCKED_EXIT_CODE or (
        exit_code == BROKER_NO_USABLE_ACCOUNT_EXIT_CODE and is_advisor_blocked
    ):
        return FAILURE_ADVISOR_BLOCKED, claude_exit_detail, None, False
    if exit_code == BROKER_NO_USABLE_ACCOUNT_EXIT_CODE and is_signed_out(
        all_decision_fields
    ):
        return (
            FAILURE_BROKER_SIGN_IN_REFUSED,
            signed_out_text(all_decision_fields),
            RUNNER_SIGN_IN_REJECTED_EXIT_CODE,
            False,
        )
    if exit_code == BROKER_NO_USABLE_ACCOUNT_EXIT_CODE:
        return (
            FAILURE_BROKER_NO_USABLE_ACCOUNT,
            "every account was unusable and the report names no cause",
            RUNNER_NO_METER_READING_EXIT_CODE,
            False,
        )
    if exit_code == BROKER_UNKNOWN_ACCOUNT_DIGEST_EXIT_CODE:
        digest_label, digest_detail = _digest_refusal(all_report_fields)
        return digest_label, digest_detail, RUNNER_NO_METER_READING_EXIT_CODE, False
    return FAILURE_EXIT_CODE, "", RUNNER_NO_METER_READING_EXIT_CODE, False


def _codex_command_exit(all_report_fields: dict[str, object]) -> BrokerRefusal:
    all_decision_fields = report_mapping(all_report_fields, FINAL_DECISION_KEY)
    child_exit_code = all_report_fields.get(BROKER_CHILD_EXIT_CODE_KEY)
    if child_exit_code == CHILD_NOT_STARTED_EXIT_CODE:
        return BrokerRefusal(
            FAILURE_CODEX_NOT_STARTED,
            f"account broker exited {BROKER_ADVISOR_BLOCKED_EXIT_CODE}; the relay could not start codex",
            RUNNER_NO_METER_READING_EXIT_CODE,
            False,
            False,
            all_decision_fields,
        )
    return BrokerRefusal(
        FAILURE_CODEX_COMMAND_FAILED,
        f"account broker exited {BROKER_ADVISOR_BLOCKED_EXIT_CODE}; codex exited {child_exit_code}",
        None,
        False,
        True,
        all_decision_fields,
    )


def classify_broker_exit(
    exit_code: int, all_report_fields: dict[str, object], product: str = CLAUDE_BROKER_PRODUCT
) -> BrokerRefusal:
    """Return the cause of one brokered launch's non-zero exit, as the module docstring's table lists it.

    Args:
        exit_code: The account broker's exit code.
        all_report_fields: The decoded broker report, ``{}`` when unreadable.
        product: The broker product the launch ran, ``claude`` or ``codex``.

    Returns:
        The label; a detail that opens with ``account broker exited N``, or is
        ``session exited N`` for ``nonzero-exit``; the runner exit that stops
        the run, or None to record the trial and go on; whether a wait can
        clear it; whether claude ran; and the report's ``final_decision``.
    """
    all_attempts = _all_attempt_events(all_report_fields)
    all_attempt_fields = all_attempts[-1] if all_attempts else {}
    has_claude_run = any(
        report_text(each, ATTEMPT_STATUS_KEY) != START_FAILED_STATUS
        for each in all_attempts
    )
    all_decision_fields = report_mapping(all_report_fields, FINAL_DECISION_KEY)
    attempt_cause = _attempt_cause(all_attempt_fields)
    if attempt_cause is not None:
        label, cause_detail, runner_exit_code = attempt_cause
        return BrokerRefusal(
            label,
            f"account broker exited {exit_code}; {cause_detail}",
            runner_exit_code,
            False,
            has_claude_run,
            all_decision_fields,
        )
    if product == CODEX_BROKER_PRODUCT and exit_code == BROKER_ADVISOR_BLOCKED_EXIT_CODE:
        return _codex_command_exit(all_report_fields)
    label, cause_detail, cause_exit_code, is_waitable = _exit_cause(
        exit_code, all_report_fields, all_attempt_fields
    )
    detail = (
        f"session exited {exit_code}"
        if label == FAILURE_EXIT_CODE
        else f"account broker exited {exit_code}; {cause_detail}"
    )
    if has_claude_run:
        return BrokerRefusal(label, detail, None, False, True, all_decision_fields)
    return BrokerRefusal(
        label,
        detail,
        cause_exit_code
        if cause_exit_code is not None
        else RUNNER_NO_METER_READING_EXIT_CODE,
        is_waitable,
        False,
        all_decision_fields,
    )
