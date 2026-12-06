"""Floors, outcome shape, and time helpers for the account broker."""

from __future__ import annotations

import dataclasses
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import codex_plan_rules
from dev_env_scripts_constants import account_broker_constants as broker_constants
from dev_env_scripts_constants import claude_account_constants, codex_account_constants, shared_tree_constants
from dev_env_scripts_constants.account_broker_constants import (
    ALL_ACCOUNT_ENVIRONMENT_VARIABLES,
    ALL_BATCH_FILE_EXTENSIONS,
    ALL_CLAUDE_FLOORS,
    ALL_CODEX_FLOORS,
    ALL_PARENT_CLAUDE_SESSION_VARIABLES,
    CMD_SHELL_METACHARACTERS,
    Account,
    JobOutcome,
    Product,
)
from dev_env_scripts_constants.claude_account_constants import (
    MAIN_SESSION_USED_CEILING_PERCENT,
    MAIN_WEEKLY_USED_CEILING_PERCENT,
    SECOND_SESSION_USED_CEILING_PERCENT,
    SECOND_WEEKLY_USED_CEILING_PERCENT,
)
from dev_env_scripts_constants.codex_account_constants import (
    LUNA_TIER_SHORT_WINDOW_MINIMUM_PERCENT_LEFT,
    LUNA_TIER_STOP_PERCENT_LEFT,
    NORMAL_TIER_MINIMUM_PERCENT_LEFT,
)

FLOOR_TEST_PLAN_TYPE = "team"


def test_should_give_each_run_failure_its_own_exit_code() -> None:
    all_failure_codes = (
        broker_constants.CONFIGURATION_ERROR_EXIT_CODE,
        broker_constants.WAIT_EXIT_CODE,
        broker_constants.NO_USABLE_ACCOUNT_EXIT_CODE,
        broker_constants.COMMAND_FAILED_EXIT_CODE,
        broker_constants.UNKNOWN_ACCOUNT_DIGEST_EXIT_CODE,
        broker_constants.TIMEOUT_EXIT_CODE,
        broker_constants.COMMAND_MISSING_EXIT_CODE,
    )

    assert len(set(all_failure_codes)) == len(all_failure_codes)
    assert 0 not in all_failure_codes


def test_should_digest_an_account_name_to_twelve_hex_digits() -> None:
    digest = broker_constants.account_digest("main")

    assert broker_constants.ACCOUNT_DIGEST_PATTERN.fullmatch(digest)
    assert digest != broker_constants.account_digest("second")


def test_should_report_only_a_named_claude_launcher() -> None:
    assert Account(Product.CLAUDE, "main", Path(".claude"), command="claude").launcher is None
    assert Account(Product.CLAUDE, "mel", Path("mel"), profile="mel").launcher == "claude-mel"
    assert Account(Product.CODEX, "mel", Path("mel"), profile="mel").launcher is None


def test_should_keep_claude_floors_tied_to_the_account_ceilings() -> None:
    assert ALL_CLAUDE_FLOORS == {
        "main_weekly_used_ceiling": MAIN_WEEKLY_USED_CEILING_PERCENT,
        "main_session_used_ceiling": MAIN_SESSION_USED_CEILING_PERCENT,
        "extra_weekly_used_ceiling": SECOND_WEEKLY_USED_CEILING_PERCENT,
        "extra_session_used_ceiling": SECOND_SESSION_USED_CEILING_PERCENT,
    }


def test_should_keep_codex_floors_tied_to_the_tier_limits() -> None:
    assert ALL_CODEX_FLOORS == {
        "normal_minimum_left": NORMAL_TIER_MINIMUM_PERCENT_LEFT,
        "luna_stop_left": LUNA_TIER_STOP_PERCENT_LEFT,
        "luna_short_minimum_left": LUNA_TIER_SHORT_WINDOW_MINIMUM_PERCENT_LEFT,
    }


def test_should_list_every_account_environment_variable() -> None:
    all_declared_variables = {
        each_value
        for each_module in (claude_account_constants, codex_account_constants, shared_tree_constants)
        for each_name, each_value in vars(each_module).items()
        if each_name.endswith(("_ENVIRONMENT_VARIABLE", "_ENV_VAR"))
    }
    assert all_declared_variables == set(ALL_ACCOUNT_ENVIRONMENT_VARIABLES)


def test_batch_command_boundaries_include_shell_metacharacters() -> None:
    assert ALL_BATCH_FILE_EXTENSIONS == frozenset({".bat", ".cmd"})
    assert set(CMD_SHELL_METACHARACTERS) == set('&|<>^%!"\r\n')


def test_should_freeze_job_outcome() -> None:
    outcome = JobOutcome(0, "", "", None, (), "served", None, None)
    with pytest.raises(dataclasses.FrozenInstanceError):
        outcome.status = "wait"


@pytest.mark.parametrize(
    "message",
    (
        "You've hit your usage limit. Upgrade to Plus to continue using Codex (https://chatgpt.com/explore/plus).",
        "You're out of credits. Your workspace is out of credits. Add credits to continue using Codex.",
        "Quota exceeded. Check your plan and billing details.",
    ),
)
def test_codex_usage_limit_signatures_should_open_each_codex_quota_message(message: str) -> None:
    folded_message = message.casefold()

    assert any(folded_message.startswith(each_opening) for each_opening in broker_constants.codex_usage_limit_signatures())


@pytest.mark.parametrize("transient_text", ("rate limit", "too many requests", "http 429", " (429)"))
def test_codex_usage_limit_signatures_should_leave_out_rate_limit_wording(transient_text: str) -> None:
    assert not any(transient_text in each_opening for each_opening in broker_constants.codex_usage_limit_signatures())


def test_utc_time_text_converts_an_offset_timestamp() -> None:
    moment = datetime(2026, 10, 3, 7, 30, tzinfo=timezone(timedelta(hours=-4)))

    assert broker_constants.utc_time_text(moment) == "2026-10-03T11:30:00+00:00"
    assert broker_constants.utc_time_text(None) is None


@pytest.mark.parametrize("timestamp", (None, 123, "not a timestamp", "2026-10-03T11:30:00"))
def test_parse_utc_time_rejects_values_without_a_timezone(timestamp: object) -> None:
    assert broker_constants.parse_utc_time(timestamp) is None


def test_tightest_percent_left_should_take_the_lower_known_window() -> None:
    reset = datetime(2026, 10, 3, tzinfo=timezone.utc)

    assert broker_constants.Meters(30.0, reset, 70.0, reset).tightest_percent_left == 30.0
    assert broker_constants.Meters(80.0, reset, 20.0, reset).tightest_percent_left == 20.0
    assert broker_constants.Meters(None, None, 45.0, reset).tightest_percent_left == 45.0
    assert broker_constants.Meters(None, None, None, None).tightest_percent_left is None


def test_parse_utc_time_converts_an_offset_timestamp() -> None:
    parsed = broker_constants.parse_utc_time("2026-10-03T07:30:00-04:00")

    assert parsed is not None
    assert parsed.isoformat() == "2026-10-03T11:30:00+00:00"


def test_parent_session_variables_name_the_session_link_and_leave_the_account_home() -> None:
    assert "CLAUDE_CODE_SESSION_ID" in ALL_PARENT_CLAUDE_SESSION_VARIABLES
    assert "CLAUDECODE" in ALL_PARENT_CLAUDE_SESSION_VARIABLES
    assert "CLAUDE_CONFIG_DIR" not in ALL_PARENT_CLAUDE_SESSION_VARIABLES


def test_should_treat_accounts_that_differ_only_in_profile_as_one_account() -> None:
    home = Path("/profiles/first")

    assert Account(Product.CLAUDE, "first", home, profile="first") == Account(Product.CLAUDE, "first", home)


def test_should_wait_until_a_rate_limited_meter_may_be_probed_again() -> None:
    now = datetime(2026, 10, 11, 19, 31, tzinfo=timezone.utc)
    probe_again_at = now + timedelta(minutes=5)
    account = Account(Product.CLAUDE, "second", Path("second"))
    reading = broker_constants.Reading(account, None, "usage probe failed: HTTP Error 429", None, probe_again_at)

    decision = broker_constants._wait_decision([reading], now, frozenset(), {})

    assert decision.resets_at == probe_again_at
    assert decision.reason == (
        "no account meter could be read (second (usage probe failed: HTTP Error 429)); "
        "next check at 2026-10-11T19:36:00+00:00"
    )


def _codex_reading(meters: broker_constants.Meters) -> broker_constants.Reading:
    return broker_constants.Reading(Account(Product.CODEX, "codex-1", Path("/profiles/codex-1")), meters)


def test_should_let_a_codex_account_at_the_short_window_floor_take_luna() -> None:
    weekly_reset = datetime(2026, 10, 4, tzinfo=timezone.utc)
    session_reset = weekly_reset + timedelta(hours=4)
    meters = broker_constants.Meters(
        LUNA_TIER_SHORT_WINDOW_MINIMUM_PERCENT_LEFT,
        session_reset,
        LUNA_TIER_STOP_PERCENT_LEFT / 2,
        weekly_reset,
        FLOOR_TEST_PLAN_TYPE,
    )

    assert codex_plan_rules.codex_tier(
        dataclasses.replace(meters, weekly_percent_left=NORMAL_TIER_MINIMUM_PERCENT_LEFT)
    ) == "luna"
    assert broker_constants._account_reset(_codex_reading(meters)) == weekly_reset


def test_should_name_no_codex_reset_when_a_blocking_window_has_none() -> None:
    session_reset = datetime(2026, 10, 3, 2, tzinfo=timezone.utc)
    meters = broker_constants.Meters(
        LUNA_TIER_SHORT_WINDOW_MINIMUM_PERCENT_LEFT / 2, session_reset, LUNA_TIER_STOP_PERCENT_LEFT / 2, None
    )

    assert broker_constants._account_reset(_codex_reading(meters)) is None


def test_should_name_the_latest_codex_reset_when_every_blocking_window_has_one() -> None:
    session_reset = datetime(2026, 10, 3, 2, tzinfo=timezone.utc)
    weekly_reset = datetime(2026, 10, 4, tzinfo=timezone.utc)
    meters = broker_constants.Meters(
        LUNA_TIER_SHORT_WINDOW_MINIMUM_PERCENT_LEFT / 2, session_reset, LUNA_TIER_STOP_PERCENT_LEFT / 2, weekly_reset
    )

    assert broker_constants._account_reset(_codex_reading(meters)) == weekly_reset


WEEKLY_FLOOR_SESSION_RESET = datetime(2026, 10, 3, 2, tzinfo=timezone.utc)
WEEKLY_FLOOR_WEEKLY_RESET = datetime(2026, 10, 4, tzinfo=timezone.utc)
ROOMY_SESSION_PERCENT_LEFT = LUNA_TIER_SHORT_WINDOW_MINIMUM_PERCENT_LEFT * 2


def _weekly_floor_meters(session_percent_left: float | None) -> broker_constants.Meters:
    return broker_constants.Meters(
        session_percent_left,
        WEEKLY_FLOOR_SESSION_RESET if session_percent_left is not None else None,
        LUNA_TIER_STOP_PERCENT_LEFT / 2,
        WEEKLY_FLOOR_WEEKLY_RESET,
        FLOOR_TEST_PLAN_TYPE,
    )


def _disable_codex_weekly_floor(monkeypatch: pytest.MonkeyPatch, setting: str = "1") -> None:
    monkeypatch.setenv(codex_account_constants.CODEX_WEEKLY_FLOOR_DISABLED_ENVIRONMENT_VARIABLE, setting)


def test_should_block_a_codex_account_at_the_weekly_floor_by_default() -> None:
    meters = _weekly_floor_meters(ROOMY_SESSION_PERCENT_LEFT)

    assert codex_plan_rules.codex_tier(meters) is None
    assert broker_constants._account_reset(_codex_reading(meters)) == WEEKLY_FLOOR_WEEKLY_RESET


def test_should_let_a_codex_account_at_the_weekly_floor_take_luna_when_the_floor_is_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _disable_codex_weekly_floor(monkeypatch)
    meters = _weekly_floor_meters(ROOMY_SESSION_PERCENT_LEFT)

    assert codex_plan_rules.codex_tier(meters) == "luna"
    assert broker_constants._account_reset(_codex_reading(meters)) is None


def test_should_let_a_codex_account_with_only_a_weekly_window_take_luna_when_the_floor_is_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _disable_codex_weekly_floor(monkeypatch)
    meters = _weekly_floor_meters(None)

    assert codex_plan_rules.codex_tier(meters) == "luna"
    assert broker_constants._account_reset(_codex_reading(meters)) is None


def test_should_keep_the_session_floor_when_the_weekly_floor_is_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    _disable_codex_weekly_floor(monkeypatch)
    meters = _weekly_floor_meters(LUNA_TIER_SHORT_WINDOW_MINIMUM_PERCENT_LEFT / 2)

    assert codex_plan_rules.codex_tier(meters) is None
    assert broker_constants._account_reset(_codex_reading(meters)) == WEEKLY_FLOOR_SESSION_RESET


@pytest.mark.parametrize("setting", ("1", "true", "TRUE", " yes ", "on"))
def test_should_disable_the_codex_weekly_floor_for_every_truthy_setting(
    monkeypatch: pytest.MonkeyPatch, setting: str
) -> None:
    _disable_codex_weekly_floor(monkeypatch, setting)

    assert codex_plan_rules.codex_tier(_weekly_floor_meters(ROOMY_SESSION_PERCENT_LEFT)) == "luna"


@pytest.mark.parametrize("setting", ("", "0", "false", "off", "no", "disabled"))
def test_should_keep_the_codex_weekly_floor_for_every_other_setting(
    monkeypatch: pytest.MonkeyPatch, setting: str
) -> None:
    _disable_codex_weekly_floor(monkeypatch, setting)

    assert codex_plan_rules.codex_tier(_weekly_floor_meters(ROOMY_SESSION_PERCENT_LEFT)) is None


CREDIT_BALANCE = 12.5
PRO_PLAN_TYPE = "prolite"
FREE_PLAN_TYPE = "free"
TEAM_PLAN_TYPE = "team"
UNKNOWN_PLAN_TYPE = "unknown"
WAIT_NOW = datetime(2026, 10, 3, tzinfo=timezone.utc)


def _credit_meters(
    session_percent_left: float | None,
    *,
    plan_type: str | None = PRO_PLAN_TYPE,
    weekly_percent_left: float = LUNA_TIER_STOP_PERCENT_LEFT / 2,
    has_credits: bool = True,
    is_credits_unlimited: bool = False,
    credit_balance: float | None = CREDIT_BALANCE,
) -> broker_constants.Meters:
    return dataclasses.replace(
        _weekly_floor_meters(session_percent_left),
        weekly_percent_left=weekly_percent_left,
        plan_type=plan_type,
        has_credits=has_credits,
        is_credits_unlimited=is_credits_unlimited,
        credit_balance=credit_balance,
    )


@pytest.mark.parametrize(
    ("has_credits", "is_unlimited", "balance", "is_spendable"),
    (
        (True, False, CREDIT_BALANCE, True),
        (True, False, 0.0, False),
        (True, False, -1.0, False),
        (True, False, None, False),
        (False, False, CREDIT_BALANCE, False),
        (False, False, None, False),
        (False, True, None, True),
        (True, True, 0.0, True),
    ),
)
def test_should_count_credits_as_spendable_only_with_a_balance_or_unlimited_use(
    has_credits: bool, is_unlimited: bool, balance: float | None, is_spendable: bool
) -> None:
    meters = _credit_meters(None, has_credits=has_credits, is_credits_unlimited=is_unlimited, credit_balance=balance)

    assert meters.has_spendable_credits is is_spendable


def test_should_report_no_credits_for_meters_built_without_them() -> None:
    meters = broker_constants.Meters(80.0, None, 70.0, None, PRO_PLAN_TYPE)

    assert meters.has_credits is False
    assert meters.is_credits_unlimited is False
    assert meters.credit_balance is None
    assert meters.has_spendable_credits is False


@pytest.mark.parametrize(
    "session_percent_left", (ROOMY_SESSION_PERCENT_LEFT, LUNA_TIER_SHORT_WINDOW_MINIMUM_PERCENT_LEFT / 2, 0.0, None)
)
def test_should_let_a_codex_account_with_credits_run_under_both_floors(session_percent_left: float | None) -> None:
    meters = _credit_meters(session_percent_left)

    assert codex_plan_rules.codex_tier(meters) == codex_account_constants.TIER_NORMAL
    assert broker_constants._account_reset(_codex_reading(meters)) is None


def test_should_let_a_codex_account_with_unlimited_credits_run_under_both_floors() -> None:
    meters = _credit_meters(0.0, has_credits=False, is_credits_unlimited=True, credit_balance=None)

    assert codex_plan_rules.codex_tier(meters) == codex_account_constants.TIER_NORMAL
    assert broker_constants._account_reset(_codex_reading(meters)) is None


def test_should_let_a_team_account_with_credits_run_under_both_floors() -> None:
    meters = _credit_meters(0.0, plan_type=TEAM_PLAN_TYPE)

    assert codex_plan_rules.codex_tier(meters) == codex_account_constants.TIER_NORMAL


def test_should_keep_both_floors_for_a_non_pro_codex_account_with_a_zero_credit_balance() -> None:
    meters = _credit_meters(ROOMY_SESSION_PERCENT_LEFT, plan_type=TEAM_PLAN_TYPE, credit_balance=0.0)

    assert codex_plan_rules.codex_tier(meters) is None
    assert broker_constants._account_reset(_codex_reading(meters)) == WEEKLY_FLOOR_WEEKLY_RESET


def test_should_let_a_pro_codex_account_with_a_zero_credit_balance_and_plan_room_take_luna() -> None:
    meters = _credit_meters(ROOMY_SESSION_PERCENT_LEFT, credit_balance=0.0)

    assert codex_plan_rules.codex_tier(meters) == codex_account_constants.TIER_LUNA
    assert broker_constants._account_reset(_codex_reading(meters)) is None


@pytest.mark.parametrize("plan_type", (FREE_PLAN_TYPE, "Free", " FREE "))
def test_should_never_give_a_free_codex_account_a_tier(plan_type: str) -> None:
    roomy_meters = _credit_meters(
        ROOMY_SESSION_PERCENT_LEFT, plan_type=plan_type, weekly_percent_left=codex_account_constants.FULL_PERCENT, has_credits=False, credit_balance=None
    )

    assert codex_plan_rules.codex_tier(roomy_meters) is None
    assert codex_plan_rules.codex_tier(dataclasses.replace(roomy_meters, has_credits=True, credit_balance=CREDIT_BALANCE)) is None
    assert codex_plan_rules.codex_tier(dataclasses.replace(roomy_meters, is_credits_unlimited=True)) is None


def test_should_never_give_a_free_codex_account_a_tier_whatever_the_floors(monkeypatch: pytest.MonkeyPatch) -> None:
    _disable_codex_weekly_floor(monkeypatch)
    meters = _credit_meters(ROOMY_SESSION_PERCENT_LEFT, plan_type=FREE_PLAN_TYPE, has_credits=False, credit_balance=None)

    assert codex_plan_rules.codex_tier(meters) is None


@pytest.mark.parametrize("plan_type", (None, "unknown", "Unknown", " UNKNOWN ", ""))
def test_should_never_give_a_codex_account_with_no_known_plan_a_tier(plan_type: str | None) -> None:
    roomy_meters = _credit_meters(
        ROOMY_SESSION_PERCENT_LEFT, plan_type=plan_type, weekly_percent_left=codex_account_constants.FULL_PERCENT, has_credits=False, credit_balance=None
    )

    assert codex_plan_rules.codex_tier(roomy_meters) is None
    assert codex_plan_rules.codex_tier(dataclasses.replace(roomy_meters, has_credits=True, credit_balance=CREDIT_BALANCE)) is None
    assert codex_plan_rules.codex_tier(dataclasses.replace(roomy_meters, is_credits_unlimited=True)) is None


def test_should_never_give_a_codex_account_with_no_known_plan_a_tier_whatever_the_floors(monkeypatch: pytest.MonkeyPatch) -> None:
    _disable_codex_weekly_floor(monkeypatch)
    meters = _credit_meters(ROOMY_SESSION_PERCENT_LEFT, plan_type=UNKNOWN_PLAN_TYPE, has_credits=False, credit_balance=None)

    assert codex_plan_rules.codex_tier(meters) is None


UNRECOGNISED_PLAN_TYPES = ("free_works", "Free_Works", " free_works ", "free trial", "pro_trial", "teams", "freemium", "proo")


@pytest.mark.parametrize("plan_type", UNRECOGNISED_PLAN_TYPES)
def test_should_never_give_a_codex_account_on_an_unrecognised_plan_a_tier(plan_type: str) -> None:
    roomy_meters = _credit_meters(
        ROOMY_SESSION_PERCENT_LEFT, plan_type=plan_type, weekly_percent_left=codex_account_constants.FULL_PERCENT, has_credits=False, credit_balance=None
    )

    assert codex_plan_rules.codex_tier(roomy_meters) is None
    assert codex_plan_rules.codex_tier(dataclasses.replace(roomy_meters, has_credits=True, credit_balance=CREDIT_BALANCE)) is None
    assert codex_plan_rules.codex_tier(dataclasses.replace(roomy_meters, is_credits_unlimited=True)) is None


@pytest.mark.parametrize("plan_type", UNRECOGNISED_PLAN_TYPES)
def test_should_never_give_a_codex_account_on_an_unrecognised_plan_a_tier_whatever_the_floors_or_credits(
    monkeypatch: pytest.MonkeyPatch, plan_type: str
) -> None:
    _disable_codex_weekly_floor(monkeypatch)
    meters = _credit_meters(0.0, plan_type=plan_type, weekly_percent_left=0.0, is_credits_unlimited=True)

    assert codex_plan_rules.codex_tier(meters) is None


@pytest.mark.parametrize("plan_type", UNRECOGNISED_PLAN_TYPES)
def test_should_name_the_missing_plan_when_a_codex_account_is_on_an_unrecognised_plan(plan_type: str) -> None:
    meters = _credit_meters(ROOMY_SESSION_PERCENT_LEFT, plan_type=plan_type)

    assert codex_plan_rules.is_refused_plan(meters) is True
    assert codex_plan_rules.refusal_text("editor", meters) == "editor reports no known plan and is never chosen"


@pytest.mark.parametrize(
    "plan_type", ("pro", "prolite", "promax", "team", "plus", "business", "enterprise", "edu", "Team", " PRO ")
)
def test_should_not_refuse_a_codex_account_on_a_listed_paid_plan(plan_type: str) -> None:
    meters = _credit_meters(ROOMY_SESSION_PERCENT_LEFT, plan_type=plan_type)

    assert codex_plan_rules.is_refused_plan(meters) is False
    assert codex_plan_rules.refusal_text("editor", meters) is None
    assert codex_plan_rules.codex_tier(meters) == codex_account_constants.TIER_NORMAL


def test_should_not_refuse_a_codex_account_whose_meters_could_not_be_read() -> None:
    assert codex_plan_rules.refusal_text("unread", None) is None


@pytest.mark.parametrize(
    ("plan_type", "expected_text"),
    (
        (FREE_PLAN_TYPE, "editor is on a free plan and is never chosen"),
        (None, "editor reports no known plan and is never chosen"),
        (UNKNOWN_PLAN_TYPE, "editor reports no known plan and is never chosen"),
        (TEAM_PLAN_TYPE, None),
        (PRO_PLAN_TYPE, None),
    ),
)
def test_should_name_why_a_codex_plan_is_refused(plan_type: str | None, expected_text: str | None) -> None:
    meters = _credit_meters(ROOMY_SESSION_PERCENT_LEFT, plan_type=plan_type)

    assert codex_plan_rules.refusal_text("editor", meters) == expected_text


def test_should_name_the_free_plan_when_a_free_codex_account_is_the_only_account() -> None:
    meters = _credit_meters(
        ROOMY_SESSION_PERCENT_LEFT, plan_type=FREE_PLAN_TYPE, weekly_percent_left=codex_account_constants.FULL_PERCENT, has_credits=False, credit_balance=None
    )
    reading = broker_constants.Reading(Account(Product.CODEX, "editor", Path("/profiles/editor")), meters)

    decision = broker_constants._wait_decision([reading], WAIT_NOW, frozenset(), {})

    assert decision.action == "wait"
    assert decision.reason == (
        "no account has room (editor is on a free plan and is never chosen); "
        "next check at 2026-10-03T01:00:00+00:00"
    )


def test_should_not_wait_for_a_free_codex_account_to_reset() -> None:
    free_meters = _credit_meters(
        ROOMY_SESSION_PERCENT_LEFT, plan_type=FREE_PLAN_TYPE, weekly_percent_left=codex_account_constants.FULL_PERCENT, has_credits=False, credit_balance=None
    )
    team_meters = _credit_meters(None, plan_type=TEAM_PLAN_TYPE, has_credits=False, credit_balance=None)
    all_readings = [
        broker_constants.Reading(Account(Product.CODEX, "editor", Path("/profiles/editor")), free_meters),
        broker_constants.Reading(Account(Product.CODEX, "team", Path("/profiles/team")), team_meters),
    ]

    decision = broker_constants._wait_decision(all_readings, WAIT_NOW, frozenset(), {})

    assert decision.resets_at == WEEKLY_FLOOR_WEEKLY_RESET
    assert decision.reason == (
        "no account has room (editor is on a free plan and is never chosen, team 0.5% left); "
        "next reset at 2026-10-04T00:00:00+00:00"
    )


@pytest.mark.parametrize(
    ("session_percent_left", "weekly_percent_left"),
    (
        (LUNA_TIER_SHORT_WINDOW_MINIMUM_PERCENT_LEFT / 4, ROOMY_SESSION_PERCENT_LEFT * 2),
        (None, LUNA_TIER_STOP_PERCENT_LEFT / 2),
        (LUNA_TIER_STOP_PERCENT_LEFT, LUNA_TIER_STOP_PERCENT_LEFT),
    ),
)
def test_should_let_a_pro_codex_account_with_plan_room_in_both_windows_take_luna(
    session_percent_left: float | None, weekly_percent_left: float
) -> None:
    meters = _credit_meters(
        session_percent_left, weekly_percent_left=weekly_percent_left, has_credits=False, credit_balance=None
    )

    assert codex_plan_rules.codex_blocking_flags(meters) == (False, False)
    assert codex_plan_rules.codex_tier(meters) == codex_account_constants.TIER_LUNA
    assert broker_constants._account_reset(_codex_reading(meters)) is None


@pytest.mark.parametrize(
    ("session_percent_left", "weekly_percent_left", "expected_flags"),
    (
        (codex_account_constants.PRO_PLAN_STOP_PERCENT_LEFT, ROOMY_SESSION_PERCENT_LEFT, (True, False)),
        (ROOMY_SESSION_PERCENT_LEFT, codex_account_constants.PRO_PLAN_STOP_PERCENT_LEFT, (False, True)),
        (codex_account_constants.PRO_PLAN_STOP_PERCENT_LEFT, codex_account_constants.PRO_PLAN_STOP_PERCENT_LEFT, (True, True)),
    ),
)
def test_should_block_a_pro_codex_account_only_when_a_window_has_no_room_left(
    session_percent_left: float, weekly_percent_left: float, expected_flags: tuple[bool, bool]
) -> None:
    meters = _credit_meters(
        session_percent_left, weekly_percent_left=weekly_percent_left, has_credits=False, credit_balance=None
    )

    assert codex_plan_rules.codex_blocking_flags(meters) == expected_flags
    assert codex_plan_rules.codex_tier(meters) is None


def test_should_keep_the_short_window_and_weekly_floors_for_a_team_codex_account_with_pro_room() -> None:
    meters = _credit_meters(
        LUNA_TIER_SHORT_WINDOW_MINIMUM_PERCENT_LEFT / 4,
        plan_type=TEAM_PLAN_TYPE,
        weekly_percent_left=ROOMY_SESSION_PERCENT_LEFT * 2,
        has_credits=False,
        credit_balance=None,
    )

    assert codex_plan_rules.codex_blocking_flags(meters) == (True, False)
    assert codex_plan_rules.codex_tier(meters) is None


def test_should_double_the_meter_read_delay_up_to_its_cap() -> None:
    all_delays = [broker_constants.meter_read_delay_seconds(each_attempt) for each_attempt in range(1, 6)]

    assert all_delays == [1.0, 2.0, 4.0, 8.0, 8.0]


def test_should_choose_the_cloud_session_account_though_its_meter_is_unread() -> None:
    session_account = Account(Product.CLAUDE, "main", Path("/home/.claude"), True, "claude")
    session_reading = broker_constants.Reading(
        session_account, None, broker_constants.CLOUD_SESSION_UNREAD_REASON, is_cloud_session_account=True
    )

    decision = broker_constants._choose_claude([session_reading], None)

    assert decision == broker_constants.Decision(
        "run", session_account, None, broker_constants.CLOUD_SESSION_RUN_REASON, "normal"
    )


def test_should_choose_no_claude_account_with_an_unread_meter_outside_a_cloud_session() -> None:
    main_account = Account(Product.CLAUDE, "main", Path("/home/.claude"), True, "claude")
    unread_reading = broker_constants.Reading(main_account, None, "usage probe failed: HTTP Error 403: Forbidden")

    assert broker_constants._choose_claude([unread_reading], None) is None


LIMIT_CHECK_TIME = datetime(2026, 10, 3, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("limit_message", "now", "expected_reset"),
    (
        pytest.param(
            "You've hit your session limit \u00b7 resets 5am (UTC)",
            LIMIT_CHECK_TIME,
            datetime(2026, 10, 3, 5, tzinfo=timezone.utc),
            id="clock-time-later-today",
        ),
        pytest.param(
            "You've hit your session limit \u00b7 resets 5:30pm (UTC)",
            datetime(2026, 10, 3, 20, tzinfo=timezone.utc),
            datetime(2026, 10, 4, 17, 30, tzinfo=timezone.utc),
            id="clock-time-passed-today-means-tomorrow",
        ),
        pytest.param(
            "You've hit your weekly limit \u00b7 resets Dec 9, 10am (UTC)",
            datetime(2026, 12, 5, 17, tzinfo=timezone.utc),
            datetime(2026, 12, 9, 10, tzinfo=timezone.utc),
            id="month-and-day",
        ),
        pytest.param(
            "You've hit your Opus limit \u00b7 resets Jan 2, 2027, 12am (UTC) \u00b7 progress saved",
            datetime(2026, 12, 30, tzinfo=timezone.utc),
            datetime(2027, 1, 2, tzinfo=timezone.utc),
            id="year-and-trailing-note",
        ),
        pytest.param(
            "You've hit your weekly limit \u00b7 resets Dec 9, 10am (America/Los_Angeles)",
            datetime(2026, 12, 5, 17, tzinfo=timezone.utc),
            datetime(2026, 12, 9, 18, tzinfo=timezone.utc),
            id="named-zone",
        ),
        pytest.param(
            "Claude AI usage limit reached|1790000000",
            LIMIT_CHECK_TIME,
            datetime.fromtimestamp(1790000000, timezone.utc),
            id="earlier-cli-unix-reset",
        ),
        pytest.param(
            "You've hit your usage credit limit. It resets Jan 5, 10am (UTC).",
            datetime(2026, 12, 30, tzinfo=timezone.utc),
            datetime(2027, 1, 5, 10, tzinfo=timezone.utc),
            id="reset-sentence-ending-in-a-period-across-the-new-year",
        ),
        pytest.param(
            "You've hit your weekly limit \u00b7 resets Jan 2, 10am (UTC)",
            datetime(2026, 12, 31, 12, tzinfo=timezone.utc),
            datetime(2027, 1, 2, 10, tzinfo=timezone.utc),
            id="month-and-day-early-next-year",
        ),
        pytest.param(
            "You've hit your weekly limit \u00b7 resets Dec 1, 10am (UTC)",
            datetime(2026, 12, 5, 12, tzinfo=timezone.utc),
            datetime(2026, 12, 1, 10, tzinfo=timezone.utc),
            id="month-and-day-past-and-a-year-out-stays-past",
        ),
        pytest.param(
            "You've hit your session limit \u00b7 resets 10am (PST)",
            datetime(2026, 12, 5, 12, tzinfo=timezone.utc),
            datetime(2026, 12, 5, 18, tzinfo=timezone.utc),
            id="us-zone-abbreviation",
        ),
        pytest.param("You've hit your weekly limit", LIMIT_CHECK_TIME, None, id="no-reset"),
        pytest.param("You've hit your weekly limit \u00b7 resets soon", LIMIT_CHECK_TIME, None, id="unparsed-reset"),
    ),
)
def test_should_read_the_reset_a_usage_limit_message_names(
    limit_message: str, now: datetime, expected_reset: datetime | None
) -> None:
    assert broker_constants.limit_message_reset(limit_message, now) == expected_reset


def test_should_read_a_reset_without_a_zone_in_the_local_zone() -> None:
    local_zone = LIMIT_CHECK_TIME.astimezone().tzinfo
    local_now = LIMIT_CHECK_TIME.astimezone(local_zone)
    expected = local_now.replace(hour=5, minute=0, second=0, microsecond=0)
    if expected <= local_now:
        expected += timedelta(days=1)

    reset = broker_constants.limit_message_reset("You've hit your session limit, resets 5am", LIMIT_CHECK_TIME)

    assert reset == expected


def _claude_reading(meters: broker_constants.Meters | None) -> broker_constants.Reading:
    return broker_constants.Reading(Account(Product.CLAUDE, "held", Path("/profiles/held")), meters)


WEEKLY_ONLY_METERS = broker_constants.Meters(None, None, 87.0, LIMIT_CHECK_TIME + timedelta(days=6))


@pytest.mark.parametrize(
    ("limit_message", "meters", "expected_until"),
    (
        pytest.param(
            "You've hit your session limit",
            WEEKLY_ONLY_METERS,
            LIMIT_CHECK_TIME + timedelta(hours=5),
            id="session-limit-on-a-weekly-only-reading-is-bounded-by-the-session-window",
        ),
        pytest.param(
            "You've hit your session limit, resets 9pm (UTC)",
            WEEKLY_ONLY_METERS,
            LIMIT_CHECK_TIME + timedelta(hours=5),
            id="session-reset-beyond-the-session-window-is-bounded",
        ),
        pytest.param(
            "You've hit your session limit \u00b7 resets 2am (UTC)",
            WEEKLY_ONLY_METERS,
            LIMIT_CHECK_TIME + timedelta(hours=2, minutes=1),
            id="session-reset-from-the-message",
        ),
        pytest.param(
            "You've hit your session limit",
            broker_constants.Meters(40.0, LIMIT_CHECK_TIME + timedelta(hours=3), 87.0, LIMIT_CHECK_TIME + timedelta(days=6)),
            LIMIT_CHECK_TIME + timedelta(hours=3),
            id="session-reset-from-the-reading",
        ),
        pytest.param(
            "You've hit your weekly limit \u00b7 resets Oct 5, 10am (UTC)",
            broker_constants.Meters(40.0, LIMIT_CHECK_TIME + timedelta(hours=3), 87.0, LIMIT_CHECK_TIME + timedelta(days=6)),
            datetime(2026, 10, 5, 10, 1, tzinfo=timezone.utc),
            id="weekly-reset-from-the-message-over-the-soonest-reset",
        ),
        pytest.param(
            "You've hit your Sonnet limit",
            broker_constants.Meters(40.0, LIMIT_CHECK_TIME + timedelta(hours=3), 87.0, LIMIT_CHECK_TIME + timedelta(days=4)),
            LIMIT_CHECK_TIME + timedelta(days=4),
            id="model-limit-uses-the-weekly-reset-of-the-reading",
        ),
        pytest.param(
            "You've hit your usage credit limit",
            broker_constants.Meters(40.0, LIMIT_CHECK_TIME + timedelta(hours=3), 87.0, LIMIT_CHECK_TIME + timedelta(days=4)),
            LIMIT_CHECK_TIME + timedelta(days=4),
            id="credit-limit-holds-until-the-weekly-reset",
        ),
        pytest.param(
            "You've hit your monthly spend limit \u00b7 /usage-credits to raise it",
            broker_constants.Meters(40.0, LIMIT_CHECK_TIME + timedelta(hours=3), 87.0, LIMIT_CHECK_TIME + timedelta(days=3)),
            LIMIT_CHECK_TIME + timedelta(days=3),
            id="spend-limit-holds-until-the-weekly-reset",
        ),
        pytest.param(
            "You're out of usage credits. Switch to another model to continue.",
            None,
            LIMIT_CHECK_TIME + timedelta(hours=24),
            id="out-of-credits-without-a-reading-holds-a-day",
        ),
        pytest.param(
            "You've hit your usage credit limit \u00b7 resets Dec 9, 2031, 10am (UTC)",
            None,
            LIMIT_CHECK_TIME + timedelta(days=7),
            id="credit-reset-years-out-is-capped-at-seven-days",
        ),
        pytest.param(
            "Claude AI usage limit reached|9999999999",
            None,
            LIMIT_CHECK_TIME + timedelta(days=7),
            id="unix-reset-centuries-out-is-capped-at-seven-days",
        ),
        pytest.param(
            "Claude AI usage limit reached|1000000000",
            broker_constants.Meters(40.0, LIMIT_CHECK_TIME + timedelta(hours=3), 87.0, LIMIT_CHECK_TIME + timedelta(days=4)),
            LIMIT_CHECK_TIME + timedelta(hours=3),
            id="unix-reset-in-the-past-falls-back-to-the-soonest-reset",
        ),
        pytest.param(
            "You've hit your weekly limit \u00b7 resets Sep 30, 10am (UTC)",
            broker_constants.Meters(40.0, LIMIT_CHECK_TIME + timedelta(hours=3), 87.0, LIMIT_CHECK_TIME + timedelta(days=4)),
            LIMIT_CHECK_TIME + timedelta(days=4),
            id="past-reset-a-year-out-falls-back-to-the-weekly-reset",
        ),
        pytest.param(
            "usage quota exceeded",
            None,
            LIMIT_CHECK_TIME + timedelta(hours=1),
            id="no-reset-known-holds-one-hour",
        ),
    ),
)
def test_should_hold_a_usage_limited_account_until_the_reset_of_the_window_the_message_names(
    limit_message: str, meters: broker_constants.Meters | None, expected_until: datetime
) -> None:
    until = broker_constants.usage_limit_spent_until(limit_message, _claude_reading(meters), LIMIT_CHECK_TIME)

    assert until == expected_until


def test_normalize_account_digest_should_strip_padding_and_lower_the_digit_case() -> None:
    assert broker_constants.normalize_account_digest(" 0A1B2C3D4E5F\n") == "0a1b2c3d4e5f"


def test_should_read_a_limit_line_padded_with_spaces_before_an_open_parenthesis_in_linear_time() -> None:
    padded_message = "You've hit your weekly limit \u00b7 resets " + " " * 5000 + "("

    started = time.perf_counter()
    reset = broker_constants.limit_message_reset(padded_message, LIMIT_CHECK_TIME)

    assert reset is None
    assert time.perf_counter() - started < 1.0


@pytest.mark.parametrize(
    ("unread_reason", "is_signed_out"),
    (
        ("rate-limit read failed: {'code': -32600, 'message': 'codex account authentication required to read rate limits'}", True),
        ("RATE-LIMIT READ FAILED: CHATGPT AUTHENTICATION REQUIRED TO READ RATE LIMITS", True),
        ("codex app-server failed: timed out", False),
        (None, False),
    ),
)
def test_should_read_a_signed_out_meter_read_from_its_failure_text(unread_reason: str | None, is_signed_out: bool) -> None:
    assert broker_constants.is_signed_out_meter_read(unread_reason) is is_signed_out


def test_should_compare_a_no_break_space_and_a_cp1252_middle_dot_as_plain_text() -> None:
    line = "You\u2019ve hit your\u00a0limit \u00c2\u00b7 resets 5pm"

    assert broker_constants.limit_line_text(line) == "You've hit your limit \u00b7 resets 5pm"


@pytest.mark.parametrize(
    ("line_text", "is_limit"),
    (
        ("You've hit your org's monthly usage limit · resets 5pm", True),
        ("You've hit your usage limit · resets 5pm", True),
        ("You've hit your rate limit · try again in 1m", False),
        ("You've reached your rate limit.", False),
    ),
)
def test_should_read_only_a_limit_name_the_cli_prints_as_a_limit_line(line_text: str, is_limit: bool) -> None:
    assert broker_constants.is_claude_limit_line(line_text, ()) is is_limit


@pytest.mark.parametrize(
    ("line_text", "is_whole_line_only", "is_block"),
    (
        ("Opus 4.7 (1M context) requires usage credits.", False, True),
        ("Opus 4.7 (1M context) requires usage credits. Switch models to continue.", True, True),
        ("Opus is great; it requires usage credits.", False, True),
        ("Opus is great; it requires usage credits.", True, False),
        ("Claude stopped here because claude-fable-5-2 now requires usage credits.", True, True),
        ("Opus 4.7 · requires usage credits.", False, False),
    ),
)
def test_should_read_a_model_block_by_the_cli_rule_and_a_whole_line_by_model_name_words(
    line_text: str, is_whole_line_only: bool, is_block: bool
) -> None:
    assert broker_constants.is_claude_model_block_line(line_text, is_whole_line_only) is is_block
