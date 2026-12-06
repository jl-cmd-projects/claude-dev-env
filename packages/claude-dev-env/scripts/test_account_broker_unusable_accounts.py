from __future__ import annotations

import json
import subprocess
import urllib.error
from datetime import datetime, timedelta, timezone
from email.message import Message
from pathlib import Path

import account_broker
import account_broker_support as support
import pytest
from account_broker_support import Account, Meters, Product, ProductAdapter
from dev_env_scripts_constants.account_broker_constants import account_digest

DOT = "·"
NOW = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
CODEX_SIGNED_OUT_REASON = "rate-limit read failed: {'code': -32600, 'message': 'codex account authentication required to read rate limits'}"
CHATGPT_SIGNED_OUT_REASON = "rate-limit read failed: {'code': -32600, 'message': 'chatgpt authentication required to read rate limits'}"


def _roomy_meters(_account: Account) -> Meters:
    return Meters(70.0, NOW + timedelta(hours=2), 60.0, NOW + timedelta(days=3))


def _claude_accounts(tmp_path: Path, *all_names: str) -> tuple[Account, ...]:
    return tuple(
        Account(Product.CLAUDE, each_name, tmp_path / each_name, command=each_name)
        for each_name in all_names
    )


def _use_claude_roster(
    monkeypatch: pytest.MonkeyPatch,
    all_accounts: tuple[Account, ...],
    read_meters: object,
) -> None:
    adapter = ProductAdapter(
        lambda: all_accounts,
        read_meters,
        "CLAUDE_CONFIG_DIR",
        support.all_product_adapters[Product.CLAUDE].usage_limit_signatures,
    )
    monkeypatch.setitem(account_broker.all_product_adapters, Product.CLAUDE, adapter)


def _use_codex_roster(
    monkeypatch: pytest.MonkeyPatch,
    all_accounts: tuple[Account, ...],
    read_meters: object,
) -> None:
    adapter = ProductAdapter(
        lambda: all_accounts,
        read_meters,
        "CODEX_HOME",
        support.codex_usage_limit_signatures(),
    )
    monkeypatch.setitem(account_broker.all_product_adapters, Product.CODEX, adapter)


def _error_result(message: str) -> str:
    return (
        json.dumps(
            {
                "type": "result",
                "subtype": "success",
                "is_error": True,
                "result": message,
            }
        )
        + "\n"
    )


class _Child:
    def __init__(self, *all_completions: tuple[int, str, str]) -> None:
        self.all_completions = list(all_completions)
        self.all_homes: list[str] = []

    def __call__(
        self, command: object, **options: object
    ) -> subprocess.CompletedProcess[str]:
        all_environment = options["env"]
        home = all_environment.get("CLAUDE_CONFIG_DIR") or all_environment.get(
            "CODEX_HOME"
        )
        self.all_homes.append(Path(home).name)
        returncode, stdout, stderr = self.all_completions.pop(0)
        return subprocess.CompletedProcess(command, returncode, stdout, stderr)


def _spent_marks() -> dict[str, object]:
    return account_broker._load_state(account_broker.broker_state_path())["spent"]


@pytest.mark.parametrize(
    "rejection",
    (
        "Your seat type doesn't include usage credits",
        f"Your group's usage limit is set to $0 {DOT} ask your admin for a higher limit",
        f"Your usage allocation has been disabled by your admin {DOT} ask your admin for a higher limit",
        "This service is disabled for your org",
    ),
)
def test_should_mark_an_account_block_spent_and_run_the_next_account(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, rejection: str
) -> None:
    all_accounts = _claude_accounts(tmp_path, "alpha", "beta")
    _use_claude_roster(monkeypatch, all_accounts, _roomy_meters)
    child = _Child((1, _error_result(rejection), ""), (0, "done\n", ""))

    with account_broker.override_subprocess_runner(child):
        outcome, _ = account_broker._execute(Product.CLAUDE, ("claude", "-p"), now=NOW)

    assert (outcome.status, outcome.returncode, child.all_homes) == (
        "served",
        0,
        ["alpha", "beta"],
    )
    assert list(_spent_marks()) == [account_broker._state_key(all_accounts[0])]


def test_should_skip_an_account_whose_model_needs_usage_credits_without_a_spent_mark(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    all_accounts = _claude_accounts(tmp_path, "alpha", "beta")
    _use_claude_roster(monkeypatch, all_accounts, _roomy_meters)
    child = _Child(
        (1, _error_result("Opus 4.7 requires usage credits."), ""), (0, "done\n", "")
    )

    with account_broker.override_subprocess_runner(child):
        outcome, report = account_broker._execute(
            Product.CLAUDE, ("claude", "-p"), now=NOW
        )

    assert (outcome.status, outcome.returncode, child.all_homes) == (
        "served",
        0,
        ["alpha", "beta"],
    )
    assert _spent_marks() == {}
    assert [
        each_event["status"]
        for each_event in report.events
        if each_event["type"] == "attempt"
    ] == [
        "model_blocked",
        "served",
    ]


def test_should_exit_with_no_usable_account_when_every_account_needs_usage_credits_for_the_model(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    all_accounts = _claude_accounts(tmp_path, "alpha")
    _use_claude_roster(monkeypatch, all_accounts, _roomy_meters)
    child = _Child((1, "", "Opus 4.7 requires usage credits.\n"))

    with account_broker.override_subprocess_runner(child):
        outcome, _ = account_broker._execute(Product.CLAUDE, ("claude", "-p"), now=NOW)

    assert (outcome.status, outcome.returncode) == (
        "no_usable_account",
        account_broker.NO_USABLE_ACCOUNT_EXIT_CODE,
    )
    assert "alpha: Opus 4.7 requires usage credits." in outcome.stderr
    assert _spent_marks() == {}


def _signed_out_codex_read(reason_by_name: dict[str, str]) -> object:
    def read_meters(account: Account) -> Meters:
        reason = reason_by_name.get(account.name)
        if reason is None:
            return Meters(
                60.0,
                NOW + timedelta(hours=2),
                60.0,
                NOW + timedelta(days=3),
                plan_type="pro",
            )
        raise support.codex_account_meters.CodexMeterUnreadError(reason)

    return read_meters


def test_should_exit_with_no_usable_account_when_the_pinned_codex_home_is_signed_out(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(support.time, "sleep", lambda _seconds: None)
    all_accounts = (
        Account(Product.CODEX, "signedout", tmp_path / "signedout"),
        Account(Product.CODEX, "healthy", tmp_path / "healthy"),
    )
    _use_codex_roster(
        monkeypatch,
        all_accounts,
        _signed_out_codex_read({"signedout": CODEX_SIGNED_OUT_REASON}),
    )
    child = _Child()

    with account_broker.override_subprocess_runner(child):
        outcome, _ = account_broker._execute(
            Product.CODEX,
            ("codex", "exec"),
            now=NOW,
            pinned_account_digest=account_digest("signedout"),
        )

    assert (outcome.status, outcome.returncode, child.all_homes) == (
        "no_usable_account",
        account_broker.NO_USABLE_ACCOUNT_EXIT_CODE,
        [],
    )


def test_should_exit_with_no_usable_account_when_every_codex_home_is_signed_out(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(support.time, "sleep", lambda _seconds: None)
    all_accounts = (
        Account(Product.CODEX, "a", tmp_path / "a"),
        Account(Product.CODEX, "b", tmp_path / "b"),
    )
    _use_codex_roster(
        monkeypatch,
        all_accounts,
        _signed_out_codex_read(
            {"a": CODEX_SIGNED_OUT_REASON, "b": CHATGPT_SIGNED_OUT_REASON}
        ),
    )

    with account_broker.override_subprocess_runner(_Child()):
        outcome, _ = account_broker._execute(Product.CODEX, ("codex", "exec"), now=NOW)

    assert (outcome.status, outcome.returncode) == (
        "no_usable_account",
        account_broker.NO_USABLE_ACCOUNT_EXIT_CODE,
    )


def test_should_date_a_clock_reset_from_the_time_the_limit_was_hit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    all_accounts = _claude_accounts(tmp_path, "alpha")
    _use_claude_roster(
        monkeypatch, all_accounts, lambda _account: Meters(70.0, None, 60.0, None)
    )
    all_clock_readings = iter((1000.0, 1000.0 + 5 * 3600.0))
    monkeypatch.setattr(
        account_broker, "monotonic_clock", lambda: next(all_clock_readings)
    )
    child = _Child((1, "", f"You've hit your weekly limit {DOT} resets 9:30am (UTC)\n"))

    with account_broker.override_subprocess_runner(child):
        outcome, _ = account_broker._execute(Product.CLAUDE, ("claude", "-p"), now=NOW)

    spent_until = datetime.fromtimestamp(
        _spent_marks()[account_broker._state_key(all_accounts[0])], timezone.utc
    )
    assert outcome.status == "exhausted"
    assert spent_until == datetime(2026, 12, 6, 9, 31, tzinfo=timezone.utc)


def _rejected_usage_read(status: int, retry_after: str | None = None) -> object:
    def read_meters(_account: Account) -> Meters:
        headers = Message()
        if retry_after is not None:
            headers["Retry-After"] = retry_after
        http_error = urllib.error.HTTPError(
            "https://usage.invalid", status, "refused", headers, None
        )
        error = support.WeeklyUtilizationProbeError(f"usage probe failed: {http_error}")
        error.__cause__ = http_error
        raise error

    return read_meters


@pytest.mark.parametrize(
    ("status", "retry_after", "expected_retry_at", "is_signed_out"),
    (
        pytest.param(
            429, "900", NOW + timedelta(seconds=900), False, id="rate-limited"
        ),
        pytest.param(401, None, None, True, id="token-refused"),
        pytest.param(403, None, None, True, id="forbidden"),
    ),
)
def test_should_name_the_http_status_and_hold_end_of_each_unread_account_in_the_decision(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    status: int,
    retry_after: str | None,
    expected_retry_at: datetime | None,
    is_signed_out: bool,
) -> None:
    monkeypatch.setattr(support.time, "sleep", lambda _seconds: None)
    all_accounts = _claude_accounts(tmp_path, "alpha")
    _use_claude_roster(
        monkeypatch, all_accounts, _rejected_usage_read(status, retry_after)
    )

    with account_broker.override_subprocess_runner(_Child()):
        _, report = account_broker._execute(Product.CLAUDE, ("claude", "-p"), now=NOW)

    payload = account_broker.decision_payload(
        report.final_decision, report.all_readings
    )
    expected_retry_text = expected_retry_at.isoformat() if expected_retry_at else None
    assert payload["meter_unread"] == ["alpha"]
    assert payload["retry_at"] == expected_retry_text
    assert payload["meter_unread_details"] == [
        {
            "account": "alpha",
            "unread_reason": report.all_readings[0].unread_reason,
            "http_status": status,
            "retry_at": expected_retry_text,
            "signed_out": is_signed_out,
        }
    ]


def test_should_mark_a_signed_out_codex_home_in_the_decision_details(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(support.time, "sleep", lambda _seconds: None)
    all_accounts = (Account(Product.CODEX, "signedout", tmp_path / "signedout"),)
    _use_codex_roster(
        monkeypatch,
        all_accounts,
        _signed_out_codex_read({"signedout": CODEX_SIGNED_OUT_REASON}),
    )

    with account_broker.override_subprocess_runner(_Child()):
        _, report = account_broker._execute(Product.CODEX, ("codex", "exec"), now=NOW)

    payload = account_broker.decision_payload(
        report.final_decision, report.all_readings
    )
    assert payload["retry_at"] is None
    assert payload["meter_unread_details"] == [
        {
            "account": "signedout",
            "unread_reason": CODEX_SIGNED_OUT_REASON,
            "http_status": None,
            "retry_at": None,
            "signed_out": True,
        }
    ]


def test_should_report_no_unread_details_for_a_run_decision(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    all_accounts = _claude_accounts(tmp_path, "alpha")
    _use_claude_roster(monkeypatch, all_accounts, _roomy_meters)

    with account_broker.override_subprocess_runner(_Child((0, "done\n", ""))):
        _, report = account_broker._execute(Product.CLAUDE, ("claude", "-p"), now=NOW)

    payload = account_broker.decision_payload(
        report.final_decision, report.all_readings
    )
    assert (payload["meter_unread_details"], payload["retry_at"]) == ([], None)


def _stream_error_result(message: str) -> str:
    all_events = (
        {"type": "system", "subtype": "init"},
        {"type": "assistant", "message": {"content": []}},
        {"type": "result", "subtype": "success", "is_error": True, "result": message},
    )
    return "\n".join(json.dumps(each_event) for each_event in all_events) + "\n"


@pytest.mark.parametrize(
    "block",
    (
        "Opus 4.7 (1M context) requires usage credits.",
        "Sonnet 5.5 [1m] requires usage credits.",
        "claude-fable-5-2 requires usage credits.",
        "Claude stopped here because Fable 5 now requires usage credits. Switch models with /model, or send a message to choose again.",
    ),
)
def test_should_exit_with_no_usable_account_for_each_model_block_form_on_the_pinned_account(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, block: str
) -> None:
    all_accounts = _claude_accounts(tmp_path, "alpha", "beta")
    _use_claude_roster(monkeypatch, all_accounts, _roomy_meters)
    child = _Child((1, _stream_error_result(block), ""))

    with account_broker.override_subprocess_runner(child):
        outcome, _ = account_broker._execute(
            Product.CLAUDE, ("claude", "-p"), now=NOW, pinned_account_digest=account_digest("alpha")
        )

    assert (outcome.status, outcome.returncode, child.all_homes) == (
        "no_usable_account",
        account_broker.NO_USABLE_ACCOUNT_EXIT_CODE,
        ["alpha"],
    )
    assert _spent_marks() == {}


@pytest.mark.parametrize(
    "rejection",
    (
        f"Your organization is out of usage credits for Claude Code {DOT} Add credits",
        f"Out of usage credits for Claude Code {DOT} Whoever manages billing can add credits",
        "Your organization's usage credit cap is reached for this period. Contact your admin to raise it.",
    ),
)
def test_should_mark_the_pinned_account_spent_when_its_organization_is_out_of_credits_and_not_launch_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, rejection: str
) -> None:
    all_accounts = _claude_accounts(tmp_path, "alpha", "beta")
    _use_claude_roster(monkeypatch, all_accounts, _roomy_meters)
    child = _Child((1, _stream_error_result(rejection), ""))
    pin = account_digest("alpha")

    with account_broker.override_subprocess_runner(child):
        first_outcome, _ = account_broker._execute(Product.CLAUDE, ("claude", "-p"), now=NOW, pinned_account_digest=pin)
        second_outcome, _ = account_broker._execute(Product.CLAUDE, ("claude", "-p"), now=NOW, pinned_account_digest=pin)

    assert (first_outcome.status, first_outcome.returncode) == ("exhausted", account_broker.WAIT_EXIT_CODE)
    assert (second_outcome.status, second_outcome.returncode) == ("wait", account_broker.WAIT_EXIT_CODE)
    assert child.all_homes == ["alpha"]
    assert list(_spent_marks()) == [account_broker._state_key(all_accounts[0])]


@pytest.mark.parametrize(
    "rate_limit_text",
    (
        f"You've hit your rate limit {DOT} try again in 1m",
        "API Error: Request rejected (429) " + DOT + " This request would exceed your account's rate limit. Please try again later.",
    ),
)
def test_should_not_mark_the_pinned_account_spent_for_a_rate_limit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, rate_limit_text: str
) -> None:
    all_accounts = _claude_accounts(tmp_path, "alpha")
    _use_claude_roster(monkeypatch, all_accounts, _roomy_meters)
    child = _Child((1, _stream_error_result(rate_limit_text), ""))

    with account_broker.override_subprocess_runner(child):
        outcome, _ = account_broker._execute(
            Product.CLAUDE, ("claude", "-p"), now=NOW, pinned_account_digest=account_digest("alpha")
        )

    assert (outcome.status, outcome.returncode) == (account_broker.ADVISOR_BLOCKED_STATUS, 1)
    assert _spent_marks() == {}


@pytest.mark.parametrize("status", (401, 403))
def test_should_exit_with_no_usable_account_when_the_usage_endpoint_refuses_the_pinned_accounts_token(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, status: int
) -> None:
    monkeypatch.setattr(support.time, "sleep", lambda _seconds: None)
    all_accounts = _claude_accounts(tmp_path, "alpha", "beta")
    _use_claude_roster(monkeypatch, all_accounts, _rejected_usage_read(status))
    child = _Child()

    with account_broker.override_subprocess_runner(child):
        outcome, report = account_broker._execute(
            Product.CLAUDE, ("claude", "-p"), now=NOW, pinned_account_digest=account_digest("alpha")
        )

    assert (outcome.status, outcome.returncode, child.all_homes) == (
        "no_usable_account",
        account_broker.NO_USABLE_ACCOUNT_EXIT_CODE,
        [],
    )
    assert f"HTTP Error {status}" in outcome.stderr
    assert account_broker.decision_payload(report.final_decision, report.all_readings)["meter_unread_details"][0]["signed_out"]


def test_should_run_on_the_next_account_when_the_usage_endpoint_refuses_one_token(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(support.time, "sleep", lambda _seconds: None)
    all_accounts = _claude_accounts(tmp_path, "alpha", "beta")
    refused_read = _rejected_usage_read(401)
    _use_claude_roster(
        monkeypatch,
        all_accounts,
        lambda account: refused_read(account) if account.name == "alpha" else _roomy_meters(account),
    )
    child = _Child((0, "done\n", ""))

    with account_broker.override_subprocess_runner(child):
        outcome, _ = account_broker._execute(Product.CLAUDE, ("claude", "-p"), now=NOW)

    assert (outcome.status, outcome.returncode, child.all_homes) == ("served", 0, ["beta"])
