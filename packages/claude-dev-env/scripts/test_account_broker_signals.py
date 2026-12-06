from __future__ import annotations

import ast
import json
import os
import subprocess
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import account_broker
import account_broker_support as support
import pytest
from account_broker_support import Account, Meters, Product, ProductAdapter, Reading
from dev_env_scripts_constants import account_broker_constants
from dev_env_scripts_constants.account_broker_constants import (
    account_digest,
    limit_message_reset,
    usage_limit_spent_until,
)
from dev_env_scripts_constants.claude_chain_constants import ALL_USAGE_LIMIT_SIGNATURES

DOT = "·"
CODEX_SIGNED_OUT_REASON = "rate-limit read failed: {'code': -32600, 'message': 'codex account authentication required to read rate limits'}"
START = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
DAYLIGHT_SAVING_ZONE_NAME = "America/New_York"
ALL_UNLISTED_CLI_LIMIT_NAMES = (
    "limit",
    "usage limit",
    "fast limit",
    "individual usage limit",
    "org's monthly usage limit",
    "channel's monthly usage limit",
    "individual spend limit",
    "org's monthly spend limit",
)
ALL_CREDIT_LIMIT_MESSAGES = (
    "You've hit your individual usage limit",
    "You've hit your org's monthly usage limit",
    "You've hit your channel's monthly usage limit",
    "You've hit your individual spend limit",
    "You've hit your org's monthly spend limit",
    "You're out of extra usage",
    f"Your org is out of usage {DOT} add funds to continue",
)
CONSTANTS_PATH = (
    Path(__file__).resolve().parent
    / "dev_env_scripts_constants"
    / "account_broker_constants.py"
)


def _recorded_sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    all_delays: list[float] = []
    monkeypatch.setattr(support.time, "sleep", all_delays.append)
    return all_delays


def _codex_account(name: str, tmp_path: Path) -> Account:
    return Account(Product.CODEX, name, tmp_path / name)


def _pro_meters(percent_left: float, now: datetime) -> Meters:
    return Meters(
        percent_left,
        now + timedelta(hours=2),
        percent_left,
        now + timedelta(days=3),
        plan_type="pro",
    )


def _signed_out_codex_read(_account: Account) -> Meters:
    raise support.codex_account_meters.CodexMeterUnreadError(CODEX_SIGNED_OUT_REASON)


def _codex_adapter(read_meters: object) -> ProductAdapter:
    return ProductAdapter(lambda: (), read_meters, "CODEX_HOME", ())


def test_should_drop_the_last_good_reading_of_a_codex_home_that_signs_out(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _recorded_sleeps(monkeypatch)
    signed_out = _codex_account("signedout", tmp_path)
    healthy = _codex_account("healthy", tmp_path)
    all_cache: dict[str, object] = {}
    support._read_one_account(
        signed_out,
        _codex_adapter(lambda _account: _pro_meters(90.0, START)),
        all_cache,
        START,
    )
    all_picks: list[str | None] = []
    all_signed_out_meters: list[Meters | None] = []
    for each_step in range(1, 6):
        now = START + timedelta(minutes=10 * each_step)
        signed_out_reading, _ = support._read_one_account(
            signed_out, _codex_adapter(_signed_out_codex_read), all_cache, now
        )
        healthy_reading, _ = support._read_one_account(
            healthy,
            _codex_adapter(lambda _account, moment=now: _pro_meters(50.0, moment)),
            all_cache,
            now,
        )
        decision = account_broker.choose_from_readings(
            Product.CODEX, [signed_out_reading, healthy_reading], now=now
        )
        all_picks.append(decision.account.name if decision.account else None)
        all_signed_out_meters.append(signed_out_reading.meters)

    assert all_picks == ["healthy"] * 5
    assert all_signed_out_meters == [None] * 5


def test_should_keep_the_last_good_codex_reading_through_a_transient_read_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _recorded_sleeps(monkeypatch)
    account = _codex_account("flaky", tmp_path)
    all_cache: dict[str, object] = {}
    support._read_one_account(
        account,
        _codex_adapter(lambda _account: _pro_meters(90.0, START)),
        all_cache,
        START,
    )

    def timed_out(_account: Account) -> Meters:
        raise support.codex_account_meters.CodexMeterUnreadError(
            "codex app-server failed: timed out"
        )

    reading, _ = support._read_one_account(
        account, _codex_adapter(timed_out), all_cache, START + timedelta(minutes=10)
    )

    assert reading.meters is not None
    assert reading.meters.weekly_percent_left == 90.0


def _claude_limit_line(stdout: str = "", stderr: str = "") -> str | None:
    return support.claude_usage_limit_message(
        stdout, stderr, ALL_USAGE_LIMIT_SIGNATURES
    )


def _error_result(message: str) -> str:
    return (
        json.dumps(
            {
                "type": "result",
                "subtype": "error_during_execution",
                "is_error": True,
                "result": message,
            }
        )
        + "\n"
    )


@pytest.mark.parametrize("limit_name", ALL_UNLISTED_CLI_LIMIT_NAMES)
def test_should_find_each_cli_limit_name_on_stderr_and_in_an_error_result(
    limit_name: str,
) -> None:
    message = f"You've hit your {limit_name} {DOT} resets 5pm (America/New_York) {DOT} progress saved"

    assert _claude_limit_line(stderr=message + "\n") == message
    assert _claude_limit_line(stdout=_error_result(message)) == message


@pytest.mark.parametrize(
    "message",
    (
        "You've reached your Fable limit",
        f"You've reached your weekly limit {DOT} resets Dec 9, 10am (UTC)",
        f"You're out of extra usage {DOT} resets 5pm (UTC)",
        f"Your org is out of usage {DOT} add funds to continue",
        f"Your org is out of usage {DOT} contact your admin",
        "You've hit your individual spend limit. It resets Jan 5, 10am (UTC).",
    ),
)
def test_should_find_each_cli_limit_opening(message: str) -> None:
    assert _claude_limit_line(stderr=message + "\n") == message


@pytest.mark.parametrize(
    "text",
    (
        "You've hit your session limit_tracker threshold in the test",
        "You've hit your weekly limit-free tier, congratulations",
        "You've hit your target limit in the tests",
        "You've hit your target: all 12 tests pass",
        "You've hit your weekly limits page",
        "You've hit your Opus limitation",
        "You've reached your goal",
        "Your org is out of usage policy review",
        "You're out of extra usage-based ideas",
        "note: You've hit your limit",
    ),
)
def test_should_not_count_ordinary_text_shaped_like_a_limit_message(text: str) -> None:
    assert _claude_limit_line(stderr=text + "\n") is None


@pytest.mark.parametrize(
    ("opening", "unit", "count", "ending"),
    (
        pytest.param("You've hit your ", "word ", 200_000, "", id="words"),
        pytest.param("You've hit your ", "a", 1_000_000, "", id="one-word"),
        pytest.param("You've hit your ", "x-'_ ", 200_000, "limit", id="name-characters"),
        pytest.param("Your org is out of usage", " ", 1_000_000, "x", id="spaces"),
    ),
)
def test_should_scan_a_megabyte_line_shaped_like_a_limit_message_in_under_a_second(
    opening: str, unit: str, count: int, ending: str
) -> None:
    line = opening + unit * count + ending
    started = time.perf_counter()
    found = _claude_limit_line(stderr=line + "\n")
    elapsed_seconds = time.perf_counter() - started

    assert found is None
    assert elapsed_seconds < 1.0


@pytest.mark.parametrize("message", ALL_CREDIT_LIMIT_MESSAGES)
def test_should_hold_a_credit_or_spend_limit_until_the_weekly_reset(
    message: str,
) -> None:
    now = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
    weekly_reset = now + timedelta(days=3)
    meters = Meters(40.0, now + timedelta(hours=2), 60.0, weekly_reset)
    reading = Reading(Account(Product.CLAUDE, "alpha", Path("/profiles/alpha")), meters)

    assert usage_limit_spent_until(message, reading, now) == weekly_reset


def _claude_adapter(account: Account, now: datetime) -> ProductAdapter:
    return ProductAdapter(
        lambda: (account,),
        lambda _account: Meters(
            70.0, now + timedelta(hours=2), 60.0, now + timedelta(days=3)
        ),
        "CLAUDE_CONFIG_DIR",
        support.all_product_adapters[Product.CLAUDE].usage_limit_signatures,
    )


def test_should_mark_a_pinned_account_spent_on_the_generic_cli_limit_message(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    account = Account(Product.CLAUDE, "alpha", tmp_path / "alpha")
    monkeypatch.setitem(
        account_broker.all_product_adapters,
        Product.CLAUDE,
        _claude_adapter(account, now),
    )
    message = f"You've hit your limit {DOT} resets 5pm (America/New_York) {DOT} progress saved"

    def limited(
        command: object, **_options: object
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 1, "", message + "\n")

    with account_broker.override_subprocess_runner(limited):
        outcome, _ = account_broker._execute(
            Product.CLAUDE,
            ("claude", "-p"),
            now=now,
            pinned_account_digest=account_digest("alpha"),
        )

    saved_marks = account_broker._load_state(account_broker.broker_state_path())[
        "spent"
    ]
    assert (outcome.status, outcome.returncode) == (
        "exhausted",
        account_broker.WAIT_EXIT_CODE,
    )
    assert list(saved_marks) == [account_broker._state_key(account)]


CODEX_QUOTA_MESSAGE = "You've hit your usage limit. Upgrade to Plus to continue using Codex (https://chatgpt.com/explore/plus)."


@pytest.mark.parametrize(
    "stderr",
    (
        CODEX_QUOTA_MESSAGE + "\n",
        "codex\nI checked the logs.\n" + CODEX_QUOTA_MESSAGE + "\n",
        "Quota exceeded. Check your plan and billing details.\n",
        "  You're out of credits. Add credits to continue.\n",
    ),
)
def test_should_not_count_a_codex_stderr_line_without_the_error_prefix(
    stderr: str,
) -> None:
    assert (
        support.codex_usage_limit_message(
            "", stderr, support.codex_usage_limit_signatures()
        )
        is None
    )


def test_should_count_a_codex_stderr_error_line_after_transcript_lines() -> None:
    stderr = "codex\nI checked the logs.\nERROR: " + CODEX_QUOTA_MESSAGE + "\n"

    assert (
        support.codex_usage_limit_message(
            "", stderr, support.codex_usage_limit_signatures()
        )
        == CODEX_QUOTA_MESSAGE
    )


MINUTE_START = datetime(2026, 12, 7, 14, 5, 14, tzinfo=timezone.utc)
NAMED_MINUTE = datetime(2026, 12, 7, 14, 5, tzinfo=timezone.utc)
RESET_IN_THAT_MINUTE = datetime(2026, 12, 7, 14, 5, 42, tzinfo=timezone.utc)
END_OF_THAT_MINUTE = datetime(2026, 12, 7, 14, 6, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("message", "meters"),
    (
        pytest.param(
            f"You've hit your 5-hour limit {DOT} resets 2:05pm (UTC) {DOT} progress saved",
            Meters(
                0.0,
                RESET_IN_THAT_MINUTE,
                70.0,
                datetime(2026, 12, 14, 9, tzinfo=timezone.utc),
            ),
            id="session",
        ),
        pytest.param(
            f"You've hit your weekly limit {DOT} resets 2:05pm (UTC)",
            Meters(
                60.0,
                datetime(2026, 12, 7, 16, tzinfo=timezone.utc),
                0.0,
                RESET_IN_THAT_MINUTE,
            ),
            id="weekly",
        ),
    ),
)
def test_should_end_a_spent_mark_with_the_minute_a_clock_reset_names_when_that_minute_has_begun(
    message: str, meters: Meters
) -> None:
    reading = Reading(Account(Product.CLAUDE, "alpha", Path("/profiles/alpha")), meters)

    assert limit_message_reset(message, MINUTE_START) == NAMED_MINUTE
    assert usage_limit_spent_until(message, reading, MINUTE_START) == RESET_IN_THAT_MINUTE


@pytest.mark.parametrize(
    ("meters", "expected_until"),
    (
        pytest.param(
            Meters(0.0, RESET_IN_THAT_MINUTE, 70.0, datetime(2026, 12, 14, 9, tzinfo=timezone.utc)),
            RESET_IN_THAT_MINUTE,
            id="reading-reset-in-the-named-minute",
        ),
        pytest.param(
            Meters(0.0, datetime(2026, 12, 7, 15, tzinfo=timezone.utc), 70.0, datetime(2026, 12, 14, 9, tzinfo=timezone.utc)),
            END_OF_THAT_MINUTE,
            id="no-reading-reset-in-the-named-minute",
        ),
        pytest.param(None, END_OF_THAT_MINUTE, id="no-reading"),
    ),
)
def test_should_hold_a_spent_mark_past_the_seconds_a_clock_reset_leaves_out(
    meters: Meters | None, expected_until: datetime
) -> None:
    message = f"You've hit your 5-hour limit {DOT} resets 2:05pm (UTC)"
    reading = Reading(Account(Product.CLAUDE, "alpha", Path("/profiles/alpha")), meters)
    now = datetime(2026, 12, 7, 14, 4, 50, tzinfo=timezone.utc)

    assert usage_limit_spent_until(message, reading, now) == expected_until


def test_should_hold_a_unix_reset_to_its_second() -> None:
    reset = datetime(2026, 12, 7, 14, 5, 42, tzinfo=timezone.utc)
    message = f"Claude AI usage limit reached|{int(reset.timestamp())}"
    reading = Reading(Account(Product.CLAUDE, "alpha", Path("/profiles/alpha")), None)

    assert usage_limit_spent_until(message, reading, MINUTE_START) == reset


def test_should_still_read_a_clock_reset_from_an_earlier_minute_as_the_next_day() -> (
    None
):
    message = f"You've hit your session limit {DOT} resets 1:55pm (UTC)"

    assert limit_message_reset(message, MINUTE_START) == datetime(
        2026, 12, 8, 13, 55, tzinfo=timezone.utc
    )


@contextmanager
def _process_zone(zone_name: str) -> Iterator[None]:
    previous_zone = os.environ.get("TZ")
    os.environ["TZ"] = zone_name
    time.tzset()
    try:
        yield
    finally:
        _restore_process_zone(previous_zone)


def _restore_process_zone(previous_zone: str | None) -> None:
    if previous_zone is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = previous_zone
    time.tzset()


def _host_changes_offset_within_the_year() -> bool:
    winter = datetime(2027, 1, 15, 12, tzinfo=timezone.utc).astimezone().utcoffset()
    summer = datetime(2027, 7, 15, 12, tzinfo=timezone.utc).astimezone().utcoffset()
    return winter != summer


@pytest.fixture
def host_zone_with_a_daylight_saving_change(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Callable[[datetime], datetime]]:
    if hasattr(time, "tzset"):
        with _process_zone(DAYLIGHT_SAVING_ZONE_NAME):
            yield _host_local_moment
        return
    if _host_changes_offset_within_the_year():
        yield _host_local_moment
        return
    zone = ZoneInfo(DAYLIGHT_SAVING_ZONE_NAME)
    _use_host_zone_rules_of(monkeypatch, DAYLIGHT_SAVING_ZONE_NAME)
    yield lambda instant: instant.astimezone(zone)


def _host_local_moment(instant: datetime) -> datetime:
    return instant.astimezone()


def _use_host_zone_rules_of(monkeypatch: pytest.MonkeyPatch, zone_name: str) -> None:
    zone = ZoneInfo(zone_name)
    monkeypatch.setattr(
        account_broker_constants,
        "host_wall_moment",
        lambda wall_time: wall_time.replace(tzinfo=zone),
    )
    monkeypatch.setattr(
        account_broker_constants,
        "host_moment_at",
        lambda instant: instant.astimezone(zone),
    )


def test_should_read_a_zone_less_reset_by_the_rules_of_the_zone_the_host_reports(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _use_host_zone_rules_of(monkeypatch, "Europe/London")
    message = f"You've hit your weekly limit {DOT} resets Mar 30, 10am"

    assert limit_message_reset(
        message, datetime(2027, 3, 26, 12, tzinfo=timezone.utc)
    ) == datetime(2027, 3, 30, 9, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("now", "reset"),
    (
        pytest.param(
            datetime(2027, 3, 13, 12, tzinfo=timezone.utc),
            datetime(2027, 3, 15, 14, tzinfo=timezone.utc),
            id="spring-forward",
        ),
        pytest.param(
            datetime(2026, 10, 31, 12, tzinfo=timezone.utc),
            datetime(2026, 11, 3, 15, tzinfo=timezone.utc),
            id="fall-back",
        ),
    ),
)
def test_should_read_a_reset_without_a_zone_by_the_host_zone_rules_on_its_own_date(
    host_zone_with_a_daylight_saving_change: Callable[[datetime], datetime],
    now: datetime,
    reset: datetime,
) -> None:
    host_moment_at = host_zone_with_a_daylight_saving_change
    local_reset = host_moment_at(reset)
    clock_text = (
        f"{local_reset.hour % 12 or 12}{'pm' if local_reset.hour >= 12 else 'am'}"
    )
    message = f"You've hit your weekly limit {DOT} resets {local_reset.strftime('%b')} {local_reset.day}, {clock_text}"

    assert host_moment_at(now).utcoffset() != local_reset.utcoffset()
    assert limit_message_reset(message, now) == reset


def _statement_after_each_constant(module: ast.Module) -> dict[str, ast.stmt | None]:
    all_statements = module.body
    all_following: dict[str, ast.stmt | None] = {}
    for each_index, each_statement in enumerate(all_statements):
        if isinstance(each_statement, ast.Assign) and isinstance(
            each_statement.targets[0], ast.Name
        ):
            following = (
                all_statements[each_index + 1]
                if each_index + 1 < len(all_statements)
                else None
            )
            all_following[each_statement.targets[0].id] = following
    return all_following


def _is_docstring(statement: ast.stmt | None) -> bool:
    return (
        isinstance(statement, ast.Expr)
        and isinstance(statement.value, ast.Constant)
        and isinstance(statement.value.value, str)
    )


def test_should_place_each_constant_docstring_right_after_its_constant() -> None:
    module = ast.parse(CONSTANTS_PATH.read_text(encoding="utf-8"))
    all_following = _statement_after_each_constant(module)
    all_back_to_back_lines = [
        each_statement.lineno
        for each_previous, each_statement in zip(module.body, module.body[1:])
        if _is_docstring(each_previous) and _is_docstring(each_statement)
    ]

    assert all_back_to_back_lines == []
    for each_name in (
        "ALL_CODEX_FAILURE_EVENT_TYPES",
        "CODEX_STREAM_OPENING_EVENT_TYPE",
        "ALL_TRANSCRIPT_EVENT_TYPES",
    ):
        assert _is_docstring(all_following[each_name]), each_name
    assert (
        "codex exec --json"
        in all_following["ALL_CODEX_FAILURE_EVENT_TYPES"].value.value
    )
    assert "Claude Code" in all_following["ALL_TRANSCRIPT_EVENT_TYPES"].value.value


def test_should_place_the_word_continuation_docstring_after_its_constant() -> None:
    all_following = _statement_after_each_constant(
        ast.parse(CONSTANTS_PATH.read_text(encoding="utf-8"))
    )

    assert _is_docstring(all_following["SIGNATURE_WORD_CONTINUATIONS"])


ALL_ACCOUNT_BLOCK_MESSAGES = (
    f"Your usage allocation has been disabled by your admin {DOT} ask your admin for a higher limit",
    f"Your group's usage limit is set to $0 {DOT} ask your admin for a higher limit",
    "Your seat type doesn't include usage",
    "Your seat type doesn't include extra usage",
    "Your seat type doesn't include usage credits",
    "This service is disabled for your org",
)


@pytest.mark.parametrize("message", ALL_ACCOUNT_BLOCK_MESSAGES)
def test_should_find_each_cli_account_block_on_stderr_and_in_an_error_result(
    message: str,
) -> None:
    assert _claude_limit_line(stderr=message + "\n") == message
    assert _claude_limit_line(stdout=_error_result(message)) == message


@pytest.mark.parametrize("message", ALL_ACCOUNT_BLOCK_MESSAGES)
def test_should_hold_an_account_block_until_the_weekly_reset(message: str) -> None:
    now = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
    weekly_reset = now + timedelta(days=3)
    meters = Meters(40.0, now + timedelta(hours=2), 60.0, weekly_reset)
    reading = Reading(Account(Product.CLAUDE, "alpha", Path("/profiles/alpha")), meters)

    assert usage_limit_spent_until(message, reading, now) == weekly_reset


@pytest.mark.parametrize(
    "message",
    (
        "Opus 4.7 requires usage credits.",
        "Fable 5 requires usage credits. Switch models to continue.",
        "Sonnet requires usage credits. Run /usage-credits to continue or switch models with /model.",
    ),
)
def test_should_read_a_model_credit_block_as_a_model_block_and_not_a_limit(
    message: str,
) -> None:
    assert support.claude_model_block_message("", message + "\n") == message
    assert support.claude_model_block_message(_error_result(message), "") == message
    assert _claude_limit_line(stderr=message + "\n") is None


@pytest.mark.parametrize(
    "text",
    (
        "The Opus model requires usage credits for this org",
        "note: Opus 4.7 requires usage credits.",
        "Opus 4.7 requires usage credits",
        f"Opus 4.7 {DOT} requires usage credits.",
    ),
)
def test_should_not_read_ordinary_text_as_a_model_block(text: str) -> None:
    assert support.claude_model_block_message("", text + "\n") is None


def test_should_read_a_model_block_on_stderr_by_the_cli_rule_and_not_as_the_last_text_line() -> None:
    text = "Opus is great; it requires usage credits."

    assert support.claude_model_block_message("", text + "\n") == text
    assert support.claude_model_block_message(f"partial answer\n{text}\n", "") is None


@pytest.mark.parametrize(
    "stdout",
    (
        pytest.param("Summary of the change.\nYou've hit your rate limit.\n", id="rate-limit"),
        pytest.param("Done.\nYou've reached your token budget.\n", id="token-budget"),
        pytest.param(
            "Here is an example event:\n"
            + json.dumps({"type": "result", "is_error": True, "result": f"You've hit your weekly limit {DOT} resets 5pm"})
            + "\nThat is all.\n",
            id="result-shaped-line-in-text",
        ),
    ),
)
def test_should_not_count_a_model_last_line_in_text_output(stdout: str) -> None:
    assert _claude_limit_line(stdout=stdout) is None


@pytest.mark.parametrize(
    "last_line",
    (
        pytest.param(f"You've hit your limit {DOT} resets 5pm (UTC)", id="generic-limit"),
        pytest.param("You've hit your org's monthly spend limit.", id="org-spend"),
        pytest.param("Your seat type doesn't include usage credits", id="seat"),
    ),
)
def test_should_count_a_cli_limit_name_as_the_last_line_of_text_output(last_line: str) -> None:
    assert _claude_limit_line(stdout=f"partial answer\n{last_line}\n") == last_line


@pytest.mark.parametrize(
    "separator",
    (
        pytest.param("\u2022", id="bullet"),
        pytest.param("\u22c5", id="dot-operator"),
        pytest.param("\u30fb", id="katakana-middle-dot"),
        pytest.param("\u00c2\u00b7", id="utf8-read-as-cp1252"),
        pytest.param("\ufffd", id="replacement-character"),
        pytest.param("\u2014", id="em-dash"),
        pytest.param("|", id="pipe"),
    ),
)
def test_should_count_a_limit_message_with_another_separator(separator: str) -> None:
    message = f"You've hit your limit {separator} resets 5pm (America/New_York)"
    compared_message = message.replace("\u00c2\u00b7", DOT)

    assert _claude_limit_line(stderr=message + "\n") == compared_message


def test_should_count_a_limit_message_with_a_no_break_space() -> None:
    assert _claude_limit_line(stderr="You've hit your\u00a0limit\n") == "You've hit your limit"


@pytest.mark.parametrize(
    "now",
    (
        pytest.param(datetime(2027, 11, 7, 5, 30, tzinfo=timezone.utc), id="first-pass"),
        pytest.param(datetime(2027, 11, 7, 6, 30, tzinfo=timezone.utc), id="second-pass"),
    ),
)
def test_should_read_a_clock_reset_in_the_repeated_fall_back_hour_on_the_pass_now_is_in(
    host_zone_with_a_daylight_saving_change: Callable[[datetime], datetime],
    now: datetime,
) -> None:
    reset = now + timedelta(minutes=15)
    local_reset = host_zone_with_a_daylight_saving_change(reset)
    clock_text = f"{local_reset.hour % 12 or 12}:{local_reset.minute:02d}{'pm' if local_reset.hour >= 12 else 'am'}"
    message = f"You've hit your session limit {DOT} resets {clock_text}"

    assert limit_message_reset(message, now) == reset


def test_should_take_the_day_of_a_clock_reset_from_the_reading_reset_at_that_clock_time() -> None:
    run_start = datetime(2026, 12, 5, 13, 0, tzinfo=timezone.utc)
    weekly_reset = datetime(2026, 12, 6, 13, 30, tzinfo=timezone.utc)
    meters = Meters(60.0, datetime(2026, 12, 5, 17, tzinfo=timezone.utc), 0.0, weekly_reset)
    reading = Reading(Account(Product.CLAUDE, "alpha", Path("/profiles/alpha")), meters)
    message = f"You've hit your weekly limit {DOT} resets 1:30pm (UTC)"

    assert usage_limit_spent_until(message, reading, run_start) == weekly_reset


def test_should_hold_a_reset_a_fast_host_clock_already_passed_for_one_minute() -> None:
    host_now = datetime(2026, 12, 5, 14, 6, 10, tzinfo=timezone.utc)
    meters = Meters(60.0, datetime(2026, 12, 5, 17, tzinfo=timezone.utc), 0.0, datetime(2026, 12, 12, 14, 5, tzinfo=timezone.utc))
    reading = Reading(Account(Product.CLAUDE, "alpha", Path("/profiles/alpha")), meters)
    message = f"You've hit your weekly limit {DOT} resets 2:05pm (UTC)"

    assert usage_limit_spent_until(message, reading, host_now) == host_now + timedelta(minutes=1)


def test_should_not_count_a_codex_error_line_a_command_echoed_before_the_turn_went_on() -> None:
    stderr = "exec\npytest -q\n succeeded in 1.2s:\nERROR: " + CODEX_QUOTA_MESSAGE + "\ncodex\nDone.\n"

    assert support.codex_usage_limit_message("", stderr, support.codex_usage_limit_signatures()) is None


@pytest.mark.parametrize(
    "last_line",
    (
        pytest.param("You've hit your limit, so I stopped.", id="limit-then-prose"),
        pytest.param("Opus 4.7 requires usage credits. I stopped there.", id="model-block-then-prose"),
    ),
)
def test_should_not_count_model_prose_that_opens_like_a_cli_message_as_the_last_text_line(last_line: str) -> None:
    stdout = f"partial answer\n{last_line}\n"

    assert _claude_limit_line(stdout=stdout) is None
    assert support.claude_model_block_message(stdout, "") is None


def test_should_read_a_cli_model_block_as_the_last_text_line() -> None:
    last_line = "Opus 4.7 requires usage credits. Switch to another model to continue."

    assert support.claude_model_block_message(f"partial answer\n{last_line}\n", "") == last_line


def test_should_not_read_result_lines_after_a_system_line_the_model_wrote_among_its_prose() -> None:
    stdout = (
        "Here is a sample transcript:\n"
        + json.dumps({"type": "system", "subtype": "init"})
        + "\nand its last event:\n"
        + json.dumps({"type": "result", "is_error": True, "result": f"You've hit your weekly limit {DOT} resets 5pm"})
        + "\nThat is all.\n"
    )

    assert _claude_limit_line(stdout=stdout) is None


ALL_CLI_MODEL_BLOCK_LINES = (
    "Opus 4.7 (1M context) requires usage credits.",
    "Sonnet 5.5 [1m] requires usage credits.",
    "claude-fable-5-2 requires usage credits.",
    "claude-opus-4-7[1m] requires usage credits. Switch models to continue.",
    "Claude stopped here because Fable 5 now requires usage credits. Switch models with /model, or send a message to choose again.",
    "Claude stopped here because Fable 5 now requires usage credits. To keep this agent going, switch models or continue with usage credits.",
)


@pytest.mark.parametrize("message", ALL_CLI_MODEL_BLOCK_LINES)
def test_should_read_each_cli_model_block_form_on_every_cli_channel(message: str) -> None:
    assert support.claude_model_block_message("", message + "\n") == message
    assert support.claude_model_block_message(_error_result(message), "") == message
    assert support.claude_model_block_message(f"partial answer\n{message}\n", "") == message
    assert _claude_limit_line(stderr=message + "\n", stdout=_error_result(message)) is None


ALL_ORGANIZATION_CREDIT_LINES = (
    f"Your organization is out of usage credits for Claude Code {DOT} Add credits",
    f"Your organization is out of usage credits for Claude Code {DOT} Ask your billing team to add credits",
    f"Out of usage credits for Claude Code {DOT} Whoever manages billing can add credits",
    "Your organization's usage credit cap is reached for this period. Contact your admin to raise it.",
)


@pytest.mark.parametrize("message", ALL_ORGANIZATION_CREDIT_LINES)
def test_should_read_each_organization_credit_line_as_a_credit_limit(message: str) -> None:
    now = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
    weekly_reset = now + timedelta(days=3)
    reading = Reading(
        Account(Product.CLAUDE, "alpha", Path("/profiles/alpha")),
        Meters(40.0, now + timedelta(hours=2), 60.0, weekly_reset),
    )

    assert _claude_limit_line(stderr=message + "\n") == message
    assert _claude_limit_line(stdout=_error_result(message)) == message
    assert usage_limit_spent_until(message, reading, now) == weekly_reset


ALL_CLI_PRINTED_LIMIT_NAMES = (
    "session limit",
    "5-hour limit",
    "weekly limit",
    "Opus limit",
    "Sonnet limit",
    "Fable limit",
    "usage credit limit",
    "monthly spend limit",
    "channel's monthly spend limit",
    "channel's monthly usage limit",
    "team's pooled group budget",
    "individual spend limit",
    "individual usage limit",
    "org's monthly spend limit",
    "org's monthly usage limit",
    "usage limit",
    "limit",
    "fast limit",
    "monthly limit",
)


@pytest.mark.parametrize("limit_name", ALL_CLI_PRINTED_LIMIT_NAMES)
def test_should_count_every_limit_name_the_cli_binary_prints(limit_name: str) -> None:
    message = f"You've hit your {limit_name} — resets 5pm (UTC)"

    assert _claude_limit_line(stderr=message + "\n") == message
    assert _claude_limit_line(stdout=_error_result(message)) == message


@pytest.mark.parametrize(
    "message",
    (
        f"You've hit your rate limit {DOT} try again in 1m",
        "You've hit your rate limit.",
        f"You've reached your request rate limit {DOT} retry later",
        f"You've hit your API rate limit {DOT} slow down",
        f"You've hit your daily limit {DOT} resets 5pm",
    ),
)
def test_should_not_count_a_limit_name_the_cli_never_prints(message: str) -> None:
    assert _claude_limit_line(stderr=message + "\n") is None
    assert _claude_limit_line(stdout=_error_result(message)) is None


def test_should_not_count_an_echoed_codex_quota_line_before_the_runs_own_error_line() -> None:
    stderr = "user\nfix it\nexec\nbash -lc 'cat log.txt'\nERROR: " + CODEX_QUOTA_MESSAGE + "\nERROR: stream disconnected before completion\n"

    assert support.codex_usage_limit_message("", stderr, support.codex_usage_limit_signatures()) is None


def test_should_count_a_codex_quota_line_that_is_the_runs_last_error_line() -> None:
    stderr = "user\nfix it\ncodex\nworking on it\nERROR: stream disconnected - retrying\nERROR: " + CODEX_QUOTA_MESSAGE + "\n"

    assert support.codex_usage_limit_message("", stderr, support.codex_usage_limit_signatures()) == CODEX_QUOTA_MESSAGE
