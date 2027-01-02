from __future__ import annotations

import errno
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
from datetime import datetime, timedelta, timezone
from collections.abc import Callable
from email.message import Message
from email.utils import format_datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

import account_broker_support as support
import claude_chain_usage
from account_broker_support import Account, Meters, Product, ProductAdapter
from codex_account_meters import CodexAccountMeters, UsageWindow
from dev_env_scripts_constants.claude_chain_constants import ALL_USAGE_LIMIT_SIGNATURES


def test_session_claude_account_should_identify_the_active_config(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    home = isolated_home / ".claude-profiles" / "ev"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home))

    account = support.session_claude_account()

    assert account.home == home.resolve()
    assert account.launcher == "claude-ev"


@pytest.mark.parametrize(
    ("status_json", "expected_email"),
    (
        ('{"loggedIn": true, "email": "mel@example.test"}', "mel@example.test"),
        ('{"loggedIn": true}', None),
        ('{"loggedIn": false, "email": "stale@example.test"}', None),
        ("unavailable", None),
    ),
)
def test_claude_auth_email_should_read_a_signed_in_status(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, status_json: str, expected_email: str | None
) -> None:
    launcher = tmp_path / "claude"
    all_environment = {"CLAUDE_CONFIG_DIR": str(tmp_path / "mel")}

    def run(command: list[str], **options: object) -> subprocess.CompletedProcess[bytes]:
        assert command == [str(launcher), "auth", "status", "--json"]
        assert options["env"] == all_environment
        assert options["cwd"] == tmp_path
        return subprocess.CompletedProcess(command, 0, status_json.encode(), b"")

    monkeypatch.setattr(support, "resolve_claude_path", lambda: launcher)
    monkeypatch.setattr(support.subprocess, "run", run)

    assert support.claude_auth_email(all_environment, tmp_path) == expected_email


def test_should_load_claude_roster_from_both_lists(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(support, "default_profile_home", lambda name="extra": tmp_path / "profiles" / name)
    main_home = tmp_path / ".claude"
    main_home.mkdir()
    (main_home / "claude-chain.json").write_text(
        json.dumps({"chain": [{"command": "claude"}, {"command": "alternate", "credentials_path": str(tmp_path / "alternate" / ".credentials.json") }]}),
        encoding="utf-8",
    )
    (main_home / "extra-profiles.json").write_text('["extra"]', encoding="utf-8")

    accounts = support.load_claude_accounts()

    assert [each_account.name for each_account in accounts] == ["main", "alternate", "extra"]
    assert accounts[1].home == (tmp_path / "alternate").resolve()


def _claude_home_with_extras(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, extras: list[str]) -> Path:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(support, "default_profile_home", lambda name="extra": tmp_path / "profiles" / name)
    main_home = tmp_path / ".claude"
    main_home.mkdir()
    (main_home / "extra-profiles.json").write_text(json.dumps(extras), encoding="utf-8")
    return main_home


def test_should_name_a_chain_account_profile_from_its_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("LLM_SETTINGS_PROFILES_ROOT", raising=False)
    main_home = tmp_path / ".claude"
    main_home.mkdir()
    profiles_root = tmp_path / ".claude-profiles"
    launcher = "C:\\bin\\claude-editor.cmd"
    (main_home / "claude-chain.json").write_text(
        json.dumps(
            {
                "chain": [
                    {"command": launcher, "credentials_path": str(profiles_root / "editor" / ".credentials.json")},
                    {"command": "C:\\bin\\other.cmd", "credentials_path": str(tmp_path / "elsewhere" / ".credentials.json")},
                    {"command": "C:\\bin\\reserved.cmd", "credentials_path": str(profiles_root / "main" / ".credentials.json")},
                ]
            }
        ),
        encoding="utf-8",
    )
    (main_home / "extra-profiles.json").write_text('["extra"]', encoding="utf-8")

    accounts = support.load_claude_accounts()

    assert [(each_account.name, each_account.profile) for each_account in accounts] == [
        ("main", None),
        (launcher, "editor"),
        ("C:\\bin\\other.cmd", None),
        ("C:\\bin\\reserved.cmd", None),
        ("extra", "extra"),
    ]


@pytest.mark.parametrize(
    ("target_parts", "expected_profile"),
    [(("claude-profiles-link-target", "target"), None), ((".claude-profiles", "target"), "target")],
)
def test_should_name_an_extra_account_profile_from_its_resolved_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, create_directory_link: Callable[..., None], target_parts: tuple[str, str], expected_profile: str | None
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("LLM_SETTINGS_PROFILES_ROOT", raising=False)
    main_home = tmp_path / ".claude"
    main_home.mkdir()
    profiles_root = tmp_path / ".claude-profiles"
    profiles_root.mkdir()
    target = tmp_path.joinpath(*target_parts)
    target.mkdir(parents=True)
    create_directory_link(from_link=profiles_root / "alias", to_target=target)
    (main_home / "extra-profiles.json").write_text('["alias"]', encoding="utf-8")

    accounts = support.load_claude_accounts()

    assert [(each_account.name, each_account.profile) for each_account in accounts[1:]] == [("target", expected_profile)]


def test_should_leave_claude_priorities_unset_without_an_order_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _claude_home_with_extras(monkeypatch, tmp_path, ["first", "second"])

    accounts = support.load_claude_accounts()

    assert [each_account.priority for each_account in accounts] == [None, None, None]


def test_should_assign_claude_priorities_from_the_order_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    main_home = _claude_home_with_extras(monkeypatch, tmp_path, ["first", "second", "unlisted"])
    (main_home / "claude-account-order.json").write_text(
        json.dumps(["claude-second", "missing", "claude", "FIRST"]), encoding="utf-8"
    )

    accounts = support.load_claude_accounts()

    assert {each_account.name: each_account.priority for each_account in accounts} == {
        "main": 2,
        "first": 3,
        "second": 0,
        "unlisted": None,
    }


@pytest.mark.parametrize("deactivated_profile_name", ("org-jon", "org-mel"))
def test_should_leave_each_deactivated_profile_out_while_live_accounts_keep_their_order_slots(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, deactivated_profile_name: str
) -> None:
    main_home = _claude_home_with_extras(monkeypatch, tmp_path, [deactivated_profile_name, "ev", "mel"])
    (main_home / "claude-account-order.json").write_text(
        json.dumps([f"claude-{deactivated_profile_name}", "claude-mel", "claude", "claude-ev"]), encoding="utf-8"
    )

    accounts = support.load_claude_accounts()

    assert [(each_account.name, each_account.priority) for each_account in accounts] == [
        ("main", 2),
        ("ev", 3),
        ("mel", 1),
    ]


def test_should_leave_a_deactivated_chain_account_out_of_the_claude_roster(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    main_home = _claude_home_with_extras(monkeypatch, tmp_path, ["ev"])
    (main_home / "claude-chain.json").write_text(
        json.dumps(
            {
                "chain": [
                    {"command": "C:\\bin\\claude-ORG-MEL.cmd", "credentials_path": str(tmp_path / "dead" / ".credentials.json")},
                    {"command": "C:\\bin\\other.cmd", "credentials_path": str(tmp_path / "other" / ".credentials.json")},
                ]
            }
        ),
        encoding="utf-8",
    )

    accounts = support.load_claude_accounts()

    assert [each_account.name for each_account in accounts] == ["main", "C:\\bin\\other.cmd", "ev"]


def test_should_keep_the_account_that_only_shares_a_prefix_with_a_deactivated_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _claude_home_with_extras(monkeypatch, tmp_path, ["mel", "org-mel-two"])

    accounts = support.load_claude_accounts()

    assert [each_account.name for each_account in accounts] == ["main", "mel", "org-mel-two"]


def test_should_leave_out_a_chain_account_whose_credentials_sit_in_a_deactivated_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    main_home = _claude_home_with_extras(monkeypatch, tmp_path, ["ev"])
    (main_home / "claude-chain.json").write_text(
        json.dumps({"chain": [{"command": "C:\\bin\\work.cmd", "credentials_path": str(tmp_path / "org-mel" / ".credentials.json")}]}),
        encoding="utf-8",
    )

    accounts = support.load_claude_accounts()

    assert [each_account.name for each_account in accounts] == ["main", "ev"]


def test_should_keep_a_live_extra_account_when_a_deactivated_chain_entry_points_at_its_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    main_home = _claude_home_with_extras(monkeypatch, tmp_path, ["ev"])
    (main_home / "claude-chain.json").write_text(
        json.dumps({"chain": [{"command": "claude-org-mel.cmd", "credentials_path": str(tmp_path / "profiles" / "ev" / ".credentials.json")}]}),
        encoding="utf-8",
    )

    accounts = support.load_claude_accounts()

    assert [each_account.name for each_account in accounts] == ["main", "ev"]


def test_should_keep_the_main_command_when_a_deactivated_chain_entry_names_the_main_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    main_home = _claude_home_with_extras(monkeypatch, tmp_path, ["ev"])
    (main_home / "claude-chain.json").write_text(json.dumps({"chain": [{"command": "claude-org-mel.cmd"}]}), encoding="utf-8")

    accounts = support.load_claude_accounts()

    assert [(each_account.name, each_account.command) for each_account in accounts] == [("main", "claude"), ("ev", "ev")]


def test_should_name_each_deactivated_account_by_its_profile_and_launcher() -> None:
    assert support.ALL_DEACTIVATED_ACCOUNT_NAMES == {"org-jon", "claude-org-jon", "org-mel", "claude-org-mel"}


def test_should_read_an_order_file_saved_with_a_byte_order_mark(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    main_home = _claude_home_with_extras(monkeypatch, tmp_path, ["first"])
    (main_home / "claude-account-order.json").write_text('["first"]', encoding="utf-8-sig")

    accounts = support.load_claude_accounts()

    assert {each_account.name: each_account.priority for each_account in accounts} == {"main": None, "first": 0}


def test_should_reject_an_order_file_that_is_not_a_list_of_names(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    main_home = _claude_home_with_extras(monkeypatch, tmp_path, ["first"])
    (main_home / "claude-account-order.json").write_text('{"order": ["first"]}', encoding="utf-8")

    with pytest.raises(support.BrokerConfigurationError, match="claude-account-order.json"):
        support.load_claude_accounts()


def test_should_load_codex_roster_without_meter_reads(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(support.codex_account_choice, "default_profiles_root", lambda: tmp_path)
    monkeypatch.setattr(support.codex_account_choice, "codex_account_names", lambda _: ("one",))
    monkeypatch.delenv("CODEX_ACCOUNT_PROFILES", raising=False)
    (tmp_path / "account-launchers.json").write_text('["one"]', encoding="utf-8")

    assert [each_account.name for each_account in support.load_codex_accounts()] == ["one"]


def _write_published_reading(folder: Path, profile_name: str, read_at: datetime) -> None:
    folder.mkdir(exist_ok=True)
    reading = {
        "read_at": read_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "accounts": [
            {
                "name": profile_name,
                "meters": {
                    "session_percent_left": None,
                    "session_resets_at": None,
                    "weekly_percent_left": 45.0,
                    "weekly_resets_at": "2026-10-10T06:00:00Z",
                },
            }
        ],
    }
    (folder / f"meters-{profile_name.upper()}.json").write_text(json.dumps(reading), encoding="utf-8")


def test_should_read_claude_meters_from_a_fresh_published_reading_without_a_probe(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    readings_folder = tmp_path / "readings"
    _write_published_reading(readings_folder, "alpha", datetime.now(timezone.utc))
    monkeypatch.setenv("CLAUDE_USAGE_READINGS_DIR", str(readings_folder))
    all_probed_paths: list[object] = []
    monkeypatch.setattr(support, "probe_account_meters", lambda path, _: all_probed_paths.append(path))

    meters = support.read_claude_meters(Account(Product.CLAUDE, "one", tmp_path / "Alpha"))

    assert all_probed_paths == []
    assert meters.weekly_percent_left == 45.0
    assert meters.session_percent_left is None
    assert meters.weekly_resets_at == datetime(2026, 10, 10, 6, tzinfo=timezone.utc)


def _read_published_account(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, published_at: datetime, now: datetime
) -> tuple[object, dict[str, object]]:
    readings_folder = tmp_path / "readings"
    _write_published_reading(readings_folder, "alpha", published_at)
    monkeypatch.setenv("CLAUDE_USAGE_READINGS_DIR", str(readings_folder))
    monkeypatch.setattr(support, "probe_account_meters", lambda *_: pytest.fail("probe despite a fresh published reading"))
    account = Account(Product.CLAUDE, "one", tmp_path / "alpha")
    adapter = ProductAdapter(lambda: (account,), support.read_claude_meters, "CLAUDE_CONFIG_DIR", ())
    state = support._load_state(support.broker_state_path())
    reading = support.read_accounts(Product.CLAUDE, adapter, all_state=state, now=now)[0]
    return reading, state["meters"][support._state_key(account)]


def test_should_report_a_published_reading_with_its_own_read_time(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    published_at = now - timedelta(minutes=29)

    reading, saved_entry = _read_published_account(monkeypatch, tmp_path, published_at, now)

    assert reading.meters.weekly_percent_left == 45.0
    assert reading.measured_at == published_at
    assert saved_entry["measured_at"] == published_at.timestamp()
    assert saved_entry["read_at"] == now.timestamp()


def test_should_not_date_a_published_reading_after_the_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    now = datetime.now(timezone.utc).replace(microsecond=0)

    reading, saved_entry = _read_published_account(monkeypatch, tmp_path, now + timedelta(minutes=2), now)

    assert reading.meters.weekly_percent_left == 45.0
    assert reading.measured_at == now
    assert saved_entry["measured_at"] == now.timestamp()


def test_should_use_the_newest_of_two_published_readings_for_one_account(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    readings_folder = tmp_path / "readings"
    _write_published_reading(readings_folder, "alpha", datetime.now(timezone.utc) - timedelta(minutes=20))
    newer = json.loads((readings_folder / "meters-ALPHA.json").read_text(encoding="utf-8"))
    newer_read_at = datetime.now(timezone.utc).replace(microsecond=0)
    newer["read_at"] = newer_read_at.strftime("%Y-%m-%dT%H:%M:%SZ")
    newer["accounts"][0]["meters"]["weekly_percent_left"] = 12.0
    (readings_folder / "meters-ZULU.json").write_text(json.dumps(newer), encoding="utf-8")
    monkeypatch.setenv("CLAUDE_USAGE_READINGS_DIR", str(readings_folder))

    meters = support.read_published_meters(Account(Product.CLAUDE, "one", tmp_path / "alpha"))

    assert meters.weekly_percent_left == 12.0
    assert meters.measured_at == newer_read_at


def test_should_read_the_main_account_from_a_published_reading_named_for_the_account(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    readings_folder = tmp_path / "readings"
    _write_published_reading(readings_folder, "main", datetime.now(timezone.utc))
    monkeypatch.setenv("CLAUDE_USAGE_READINGS_DIR", str(readings_folder))
    monkeypatch.setattr(support, "probe_account_meters", lambda *_: pytest.fail("probe despite a fresh published reading"))
    main_account = Account(Product.CLAUDE, "main", tmp_path / ".claude", True, "claude")

    meters = support.read_claude_meters(main_account)

    assert meters.weekly_percent_left == 45.0


def test_should_not_match_a_published_reading_on_the_name_of_an_account_other_than_main(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    readings_folder = tmp_path / "readings"
    _write_published_reading(readings_folder, "beta", datetime.now(timezone.utc))
    monkeypatch.setenv("CLAUDE_USAGE_READINGS_DIR", str(readings_folder))

    assert support.read_published_meters(Account(Product.CLAUDE, "beta", tmp_path / "alpha")) is None


@pytest.mark.parametrize(
    ("stdout", "stderr", "expected_report"),
    (
        pytest.param(
            '{"type": "assistant", "message": {"content": [{"type": "text", "text": "usage limit reached"}]}}'
            + "\n"
            + '{"type": "result", "subtype": "error_max_turns", "result": "done", "errors": ["max turns"]}'
            + "\n",
            "warning",
            "warning" + "\n" + "done" + "\n" + "max turns",
            id="stream-json-keeps-only-the-result-event",
        ),
        pytest.param(
            '{"type": "result", "result": "Claude AI usage limit reached|1790000000"}',
            "",
            "\n" + "Claude AI usage limit reached|1790000000",
            id="json-output",
        ),
        pytest.param(
            '[{"type": "assistant", "text": "out of usage"}, {"type": "result", "result": "ok"}]',
            "",
            "\n" + "ok",
            id="verbose-json-array",
        ),
        pytest.param(
            "line one" + "\n" + "out of usage in the log" + "\n" + "last line" + "\n",
            "",
            "\n" + "last line",
            id="text-output-last-line",
        ),
        pytest.param("", "Claude AI usage limit reached", "Claude AI usage limit reached", id="stderr-only"),
        pytest.param(
            "Here is the config:" + "\n" + '{"retries": 3}' + "\n" + "Claude AI usage limit reached|1790000000" + "\n",
            "",
            "\n" + "Claude AI usage limit reached|1790000000",
            id="text-output-with-a-json-object-line",
        ),
        pytest.param(
            '{"retries": 3}',
            "",
            "\n" + '{"retries": 3}',
            id="text-output-that-is-one-json-object",
        ),
        pytest.param(
            '{"type": ["answer"]}' + "\n" + "plain last line" + "\n",
            "",
            "\n" + "plain last line",
            id="text-output-whose-first-line-has-a-list-type",
        ),
        pytest.param(
            "��" + '{"type": "system", "subtype": "init"}' + "\n" + '{"type": "result", "result": "done"}' + "\n",
            "",
            "\n" + "done",
            id="stream-json-after-undecodable-bytes",
        ),
    ),
)
def test_should_keep_only_stderr_and_the_final_result_for_the_usage_limit_scan(
    stdout: str, stderr: str, expected_report: str
) -> None:
    assert support.claude_usage_limit_report_text(stdout, stderr) == expected_report


def _result_event(result: str, *, is_error: bool) -> str:
    return json.dumps({"type": "result", "subtype": "success", "is_error": is_error, "result": result}) + "\n"


@pytest.mark.parametrize(
    "limit_name",
    (
        "session limit",
        "5-hour limit",
        "weekly limit",
        "Opus limit",
        "Sonnet limit",
        "Fable limit",
        "usage credit limit",
        "monthly spend limit",
        "channel's monthly spend limit",
        "team's pooled group budget",
    ),
)
def test_should_find_each_cli_limit_message_on_stderr_and_in_an_error_result(limit_name: str) -> None:
    message = f"You've hit your {limit_name} · resets Dec 9, 10am (UTC)"

    from_stderr = support.claude_usage_limit_message("", message, ALL_USAGE_LIMIT_SIGNATURES)
    from_result = support.claude_usage_limit_message(_result_event(message, is_error=True), "", ALL_USAGE_LIMIT_SIGNATURES)

    assert from_stderr == message
    assert from_result == message


@pytest.mark.parametrize(
    ("stdout", "stderr", "expected_message"),
    (
        pytest.param("", "You’ve hit your weekly limit", "You've hit your weekly limit", id="typographic-apostrophe"),
        pytest.param(
            "You've hit your session limit · resets 5am (UTC)\n/upgrade to increase your usage limit.\n",
            "",
            "You've hit your session limit · resets 5am (UTC)",
            id="text-limit-line-before-a-hint-line",
        ),
        pytest.param(
            _result_event("You've hit your session limit", is_error=False),
            "",
            None,
            id="success-result-that-opens-with-a-limit-message",
        ),
        pytest.param(
            "Summary of the logs:\nthe service printed usage limit reached\n",
            "Error: Reached max turns (5)",
            None,
            id="text-final-line-quotes-a-phrase-mid-line",
        ),
        pytest.param(
            json.dumps(
                {"type": "result", "subtype": "error_max_turns", "is_error": True, "errors": ["tool output: usage limit reached"]}
            ),
            "",
            None,
            id="max-turns-error-quotes-a-phrase-mid-line",
        ),
        pytest.param(
            "partial answer\nClaude AI usage limit reached|1790000000\n",
            "",
            "Claude AI usage limit reached|1790000000",
            id="earlier-cli-text-output",
        ),
    ),
)
def test_should_find_a_usage_limit_only_at_the_start_of_an_anchored_line(
    stdout: str, stderr: str, expected_message: str | None
) -> None:
    assert support.claude_usage_limit_message(stdout, stderr, ALL_USAGE_LIMIT_SIGNATURES) == expected_message


WEEKLY_LIMIT_MESSAGE = "You've hit your weekly limit · resets Dec 9, 10am (UTC)"
STREAM_INIT_LINE = json.dumps({"type": "system", "subtype": "init", "session_id": "s1"})


@pytest.mark.parametrize(
    ("stdout", "stderr", "expected_message"),
    (
        pytest.param("You've hit your target: all 12 tests pass\n", "", None, id="other-text-after-the-opening"),
        pytest.param("", "You've hit your weekly limits page\n", None, id="limit-name-runs-into-a-word"),
        pytest.param("", "Error: " + WEEKLY_LIMIT_MESSAGE + "\n", None, id="message-after-other-text"),
        pytest.param("", "\x1b[31m" + WEEKLY_LIMIT_MESSAGE + "\x1b[0m\n", WEEKLY_LIMIT_MESSAGE, id="ansi-color"),
        pytest.param("", "\ufeff" + WEEKLY_LIMIT_MESSAGE + "\n", WEEKLY_LIMIT_MESSAGE, id="byte-order-mark"),
        pytest.param(
            "",
            "You're out of usage credits. Switch to another model to continue.\n",
            "You're out of usage credits. Switch to another model to continue.",
            id="out-of-credits",
        ),
        pytest.param(
            "Warning: hook output\n" + STREAM_INIT_LINE + "\n" + _result_event(WEEKLY_LIMIT_MESSAGE, is_error=True),
            "",
            WEEKLY_LIMIT_MESSAGE,
            id="warning-line-before-a-stream-json-transcript",
        ),
        pytest.param(
            '{"type": "user", "note": "model printed this"}\n' + WEEKLY_LIMIT_MESSAGE + "\n",
            "",
            WEEKLY_LIMIT_MESSAGE,
            id="text-output-whose-first-line-is-a-user-event",
        ),
        pytest.param(
            STREAM_INIT_LINE + "\n" + json.dumps({"type": "result", "result": WEEKLY_LIMIT_MESSAGE, "is_error": True})[:70],
            "",
            WEEKLY_LIMIT_MESSAGE[:35],
            id="final-result-line-cut-off",
        ),
        pytest.param(
            STREAM_INIT_LINE + "\n" + json.dumps({"type": "result", "is_error": False, "result": WEEKLY_LIMIT_MESSAGE})[:80],
            "",
            None,
            id="cut-off-result-that-reports-success",
        ),
    ),
)
def test_should_match_only_a_whole_cli_limit_message_at_the_start_of_a_reported_line(
    stdout: str, stderr: str, expected_message: str | None
) -> None:
    assert support.claude_usage_limit_message(stdout, stderr, ALL_USAGE_LIMIT_SIGNATURES) == expected_message


CODEX_QUOTA_MESSAGE = "You've hit your usage limit. Upgrade to Plus to continue using Codex (https://chatgpt.com/explore/plus)."
CODEX_STREAM_START = json.dumps({"type": "thread.started", "thread_id": "t1"}) + "\n"


@pytest.mark.parametrize(
    ("stdout", "stderr", "expected_message"),
    (
        pytest.param("", "ERROR: " + CODEX_QUOTA_MESSAGE + "\n", CODEX_QUOTA_MESSAGE, id="stderr-error-line"),
        pytest.param(
            CODEX_STREAM_START
            + json.dumps({"type": "turn.failed", "error": {"message": "You're out of credits. Add credits to continue."}})
            + "\n",
            "",
            "You're out of credits. Add credits to continue.",
            id="turn-failed-event",
        ),
        pytest.param(
            CODEX_STREAM_START
            + json.dumps({"type": "error", "message": "Quota exceeded. Check your plan and billing details."})
            + "\n",
            "",
            "Quota exceeded. Check your plan and billing details.",
            id="error-event",
        ),
        pytest.param("", "ERROR: exceeded retry limit, last status: 429 Too Many Requests\n", None, id="transient-429"),
        pytest.param("", "stream error: 429 Too Many Requests; retrying later\n", None, id="retrying-429"),
        pytest.param("I added a rate limit to the API handler.\n" + CODEX_QUOTA_MESSAGE + "\n", "tests failed\n", None, id="model-text-on-stdout"),
        pytest.param(
            CODEX_STREAM_START
            + json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": CODEX_QUOTA_MESSAGE}})
            + "\n",
            "",
            None,
            id="agent-message-event",
        ),
        pytest.param(
            "Done.\n" + json.dumps({"type": "error", "message": CODEX_QUOTA_MESSAGE}) + "\n",
            "",
            None,
            id="event-shaped-line-in-the-final-message",
        ),
    ),
)
def test_should_find_a_codex_quota_refusal_only_in_its_error_lines_and_failure_events(
    stdout: str, stderr: str, expected_message: str | None
) -> None:
    signatures = support.codex_usage_limit_signatures()

    assert support.codex_usage_limit_message(stdout, stderr, signatures) == expected_message


DEEPLY_NESTED_LINE = "[" * 200000


def test_should_find_no_usage_limit_in_a_deeply_nested_stdout_line() -> None:
    codex_stdout = CODEX_STREAM_START + DEEPLY_NESTED_LINE + "\n"

    assert support.claude_usage_limit_message(DEEPLY_NESTED_LINE + "\n", "", ALL_USAGE_LIMIT_SIGNATURES) is None
    assert support.codex_usage_limit_message(codex_stdout, "", support.codex_usage_limit_signatures()) is None


def test_should_find_no_published_meters_when_no_readings_folder_is_named(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    readings_folder = tmp_path / "readings"
    _write_published_reading(readings_folder, "alpha", datetime.now(timezone.utc))
    account = Account(Product.CLAUDE, "one", tmp_path / "alpha")
    monkeypatch.delenv("CLAUDE_USAGE_READINGS_DIR", raising=False)
    assert support.read_published_meters(account) is None
    monkeypatch.setenv("CLAUDE_USAGE_READINGS_DIR", str(readings_folder))
    assert support.read_published_meters(account).weekly_percent_left == 45.0


@pytest.mark.parametrize(
    ("profile_name", "age_minutes"),
    [("alpha", 45), ("beta", 1), ("alpha", -60)],
)
def test_should_probe_when_the_published_reading_is_old_or_for_another_account(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, profile_name: str, age_minutes: int
) -> None:
    readings_folder = tmp_path / "readings"
    _write_published_reading(
        readings_folder, profile_name, datetime.now(timezone.utc) - timedelta(minutes=age_minutes)
    )
    monkeypatch.setenv("CLAUDE_USAGE_READINGS_DIR", str(readings_folder))
    usage = SimpleNamespace(session_utilization=None, session_resets_at=None, weekly_utilization=30.0, weekly_resets_at=None)
    monkeypatch.setattr(support, "probe_account_meters", lambda _, refresh_login: usage)

    meters = support.read_claude_meters(Account(Product.CLAUDE, "one", tmp_path / "alpha"))

    assert meters.weekly_percent_left == 70.0


def test_should_read_claude_meters_through_injected_probe(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    usage = SimpleNamespace(
        session_utilization=20.0,
        session_resets_at=datetime(2026, 10, 3, tzinfo=timezone.utc),
        weekly_utilization=30.0,
        weekly_resets_at=None,
    )
    all_refresh_helpers: list[object] = []
    monkeypatch.setattr(support, "probe_account_meters", lambda _, refresh_login: all_refresh_helpers.append(refresh_login) or usage)

    meters = support.read_claude_meters(Account(Product.CLAUDE, "one", tmp_path))

    assert all_refresh_helpers == [support.refresh_claude_login]

    assert meters.session_percent_left == 80.0
    assert meters.weekly_percent_left == 70.0


def test_should_read_codex_meters_through_injected_reader(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    short_reset = datetime(2026, 10, 3, 5, tzinfo=timezone.utc)
    unknown_length_reset = datetime(2026, 10, 9, tzinfo=timezone.utc)
    usage = CodexAccountMeters(
        (
            UsageWindow(300, 20.0, short_reset),
            UsageWindow(10080, 30.0, None),
            UsageWindow(None, 50.0, unknown_length_reset),
        ),
        plan_type="promax",
    )
    monkeypatch.setattr(support.codex_account_meters, "resolve_codex_path", lambda _: tmp_path / "codex")
    monkeypatch.setattr(support.codex_account_meters, "read_codex_meters", lambda *_: usage)

    meters = support.read_codex_account_meters(Account(Product.CODEX, "one", tmp_path))

    assert meters.session_percent_left == 80.0
    assert meters.session_resets_at == short_reset
    assert meters.weekly_percent_left == 50.0
    assert meters.weekly_resets_at == unknown_length_reset
    assert meters.plan_type == "promax"


def test_should_carry_the_codex_credits_into_the_meters(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    usage = CodexAccountMeters(
        (UsageWindow(None, 99.0, None),),
        plan_type="prolite",
        has_credits=True,
        is_credits_unlimited=False,
        credit_balance=83600.8856485,
    )
    monkeypatch.setattr(support.codex_account_meters, "resolve_codex_path", lambda _: tmp_path / "codex")
    monkeypatch.setattr(support.codex_account_meters, "read_codex_meters", lambda *_: usage)

    meters = support.read_codex_account_meters(Account(Product.CODEX, "personal", tmp_path))

    assert meters.plan_type == "prolite"
    assert meters.has_credits is True
    assert meters.is_credits_unlimited is False
    assert meters.credit_balance == 83600.8856485
    assert meters.has_spendable_credits is True


def test_should_keep_the_plan_through_the_cached_meter_payload() -> None:
    meters = Meters(80.0, None, 70.0, None, "pro")

    assert support._meters_from_payload(support._meter_payload(meters)) == meters


def test_should_keep_the_credits_through_the_cached_meter_payload() -> None:
    meters = Meters(None, None, 1.0, None, "prolite", True, False, 83600.8856485)
    unlimited_meters = Meters(None, None, 1.0, None, "pro", False, True, None)

    assert support._meters_from_payload(support._meter_payload(meters)) == meters
    assert support._meters_from_payload(support._meter_payload(unlimited_meters)) == unlimited_meters


def test_should_report_the_credits_in_the_meter_payload() -> None:
    payload = support._meter_payload(Meters(None, None, 1.0, None, "prolite", True, False, 12.5))

    assert payload["has_credits"] is True
    assert payload["is_credits_unlimited"] is False
    assert payload["credit_balance"] == 12.5


def test_should_read_a_cached_meter_payload_with_bad_credit_fields_as_no_credits() -> None:
    bad_payload = {
        "session_percent_left": 80.0,
        "session_resets_at": None,
        "weekly_percent_left": 70.0,
        "weekly_resets_at": None,
        "plan_type": "pro",
        "has_credits": "yes",
        "is_credits_unlimited": 1,
        "credit_balance": "12.5",
    }

    assert support._meters_from_payload(bad_payload) == Meters(80.0, None, 70.0, None, "pro")


def test_should_load_a_cached_meter_payload_saved_without_a_plan() -> None:
    old_payload = {"session_percent_left": 80.0, "session_resets_at": None, "weekly_percent_left": 70.0, "weekly_resets_at": None}

    assert support._meters_from_payload(old_payload) == Meters(80.0, None, 70.0, None, None)


def _codex_meter_reads(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, all_outcomes: list[object]
) -> list[Path]:
    all_homes_read: list[Path] = []

    def read_codex_meters(_codex_path: Path, codex_home: Path) -> object:
        all_homes_read.append(codex_home)
        outcome = all_outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(support.codex_account_meters, "resolve_codex_path", lambda _: tmp_path / "codex")
    monkeypatch.setattr(support.codex_account_meters, "read_codex_meters", read_codex_meters)
    return all_homes_read


def _claude_meter_reads(monkeypatch: pytest.MonkeyPatch, all_outcomes: list[object]) -> list[Path]:
    all_paths_read: list[Path] = []

    def probe_account_meters(credentials_path: Path, refresh_login: object) -> object:
        all_paths_read.append(credentials_path)
        outcome = all_outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(support, "probe_account_meters", probe_account_meters)
    return all_paths_read


def _recorded_sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    all_delays: list[float] = []
    monkeypatch.setattr(support.time, "sleep", all_delays.append)
    return all_delays


def _first_reading(account: Account, read_meters: object) -> object:
    adapter = ProductAdapter(lambda: (account,), read_meters, "HOME", ())
    state = support._load_state(support.broker_state_path())
    now = datetime(2026, 10, 3, tzinfo=timezone.utc)
    return support.read_accounts(account.product, adapter, all_state=state, now=now)[0], adapter, state, now


def test_should_read_claude_meters_after_transient_failures_with_growing_delays(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    usage = SimpleNamespace(session_utilization=20.0, session_resets_at=None, weekly_utilization=30.0, weekly_resets_at=None)
    unread = support.WeeklyUtilizationProbeError("usage endpoint timed out")
    all_paths_read = _claude_meter_reads(monkeypatch, [unread, unread, usage])
    all_delays = _recorded_sleeps(monkeypatch)

    reading = _first_reading(Account(Product.CLAUDE, "editor", tmp_path), support.read_claude_meters)[0]

    assert reading.meters is not None
    assert reading.meters.weekly_percent_left == 70.0
    assert reading.unread_reason is None
    assert len(all_paths_read) == 3
    assert all_delays == [1.0, 2.0]


def test_should_read_codex_meters_after_transient_failures_with_growing_delays(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    usage = CodexAccountMeters((UsageWindow(10080, 30.0, None),))
    unread = support.codex_account_meters.CodexMeterUnreadError("codex app-server sent no rate-limit reply")
    all_homes_read = _codex_meter_reads(monkeypatch, tmp_path, [unread, unread, usage])
    all_delays = _recorded_sleeps(monkeypatch)

    reading = _first_reading(Account(Product.CODEX, "one", tmp_path), support.read_codex_account_meters)[0]

    assert reading.meters is not None
    assert reading.meters.weekly_percent_left == 70.0
    assert all_homes_read == [tmp_path, tmp_path, tmp_path]
    assert all_delays == [1.0, 2.0]


def test_should_stop_at_once_when_no_codex_executable_is_found(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    unpatched_resolve_codex_path = support.codex_account_meters.resolve_codex_path
    all_homes_read = _codex_meter_reads(monkeypatch, tmp_path, [])
    monkeypatch.setattr(support.codex_account_meters, "resolve_codex_path", unpatched_resolve_codex_path)
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    all_delays = _recorded_sleeps(monkeypatch)

    reading = _first_reading(Account(Product.CODEX, "one", tmp_path), support.read_codex_account_meters)[0]

    assert reading.meters is None
    assert reading.unread_reason == "no codex executable on PATH or at its install path"
    assert all_homes_read == []
    assert all_delays == []


def test_should_keep_the_unread_reason_after_every_claude_read_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    all_failures = [support.WeeklyUtilizationProbeError(f"usage endpoint failed {each_number}") for each_number in range(3)]
    all_paths_read = _claude_meter_reads(monkeypatch, all_failures)
    all_delays = _recorded_sleeps(monkeypatch)

    reading, adapter, state, now = _first_reading(Account(Product.CLAUDE, "editor", tmp_path), support.read_claude_meters)
    cached_reading = support.read_accounts(Product.CLAUDE, adapter, all_state=state, now=now)[0]

    assert reading.meters is None
    assert reading.unread_reason == "usage endpoint failed 2"
    assert cached_reading.unread_reason == "usage endpoint failed 2"
    assert len(all_paths_read) == 3
    assert all_delays == [1.0, 2.0]


def test_should_keep_the_unread_reason_after_every_codex_read_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    first_unread = support.codex_account_meters.CodexMeterUnreadError("codex app-server failed: timed out")
    last_unread = support.codex_account_meters.CodexMeterUnreadError("codex app-server sent no rate-limit reply")
    all_homes_read = _codex_meter_reads(monkeypatch, tmp_path, [first_unread, first_unread, last_unread])
    _recorded_sleeps(monkeypatch)

    reading, adapter, state, now = _first_reading(Account(Product.CODEX, "codex-3", tmp_path), support.read_codex_account_meters)
    cached_reading = support.read_accounts(Product.CODEX, adapter, all_state=state, now=now)[0]

    assert reading.meters is None
    assert reading.unread_reason == "codex app-server sent no rate-limit reply"
    assert cached_reading.unread_reason == "codex app-server sent no rate-limit reply"
    assert all_homes_read == [tmp_path, tmp_path, tmp_path]


def test_should_cap_the_meter_read_delay(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(support, "METER_READ_ATTEMPTS", 6)
    all_delays = _recorded_sleeps(monkeypatch)
    all_failures = [support.WeeklyUtilizationProbeError("down") for _ in range(6)]
    _claude_meter_reads(monkeypatch, all_failures)

    meter_read = support.read_meters_with_backoff(support.read_claude_meters, Account(Product.CLAUDE, "one", tmp_path))

    assert meter_read == support.MeterRead(None, "down", None, is_transient=True)
    assert all_delays == [1.0, 2.0, 4.0, 8.0, 8.0]


def test_should_read_a_signed_out_claude_account_once(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    all_delays = _recorded_sleeps(monkeypatch)
    all_reads: list[Account] = []

    def signed_out_reader(account: Account) -> Meters:
        all_reads.append(account)
        raise support.ClaudeSignedOutError("no usable bearer token")

    meter_read = support.read_meters_with_backoff(signed_out_reader, Account(Product.CLAUDE, "main", tmp_path))

    assert meter_read == support.MeterRead(None, "no usable bearer token")
    assert len(all_reads) == 1
    assert all_delays == []


@pytest.mark.parametrize(
    "unread_reason",
    (
        "rate-limit read failed: {'code': -32600, 'message': 'codex account authentication required to read rate limits'}",
        "rate-limit read failed: {'code': -32600, 'message': 'chatgpt authentication required to read rate limits'}",
    ),
)
def test_should_read_a_signed_out_codex_home_once_and_keep_no_room(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, unread_reason: str
) -> None:
    all_delays = _recorded_sleeps(monkeypatch)
    all_reads: list[Account] = []

    def signed_out_reader(account: Account) -> Meters:
        all_reads.append(account)
        raise support.codex_account_meters.CodexMeterUnreadError(unread_reason)

    meter_read = support.read_meters_with_backoff(signed_out_reader, Account(Product.CODEX, "signedout", tmp_path))

    assert meter_read == support.MeterRead(None, unread_reason)
    assert len(all_reads) == 1
    assert all_delays == []


def test_should_cache_account_reading_under_injected_state_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(support, "broker_state_path", lambda: tmp_path / "broker" / "state.json")
    account = Account(Product.CODEX, "one", tmp_path / "one")
    seen: list[str] = []

    def reader(selected: Account) -> Meters:
        seen.append(selected.name)
        return Meters(80.0, None, 80.0, None)

    adapter = ProductAdapter(lambda: (account,), reader, "CODEX_HOME", ())
    state = support._load_state(support.broker_state_path())
    now = datetime(2026, 10, 3, tzinfo=timezone.utc)

    assert support.read_accounts(Product.CODEX, adapter, all_state=state, now=now)[0].meters is not None
    assert support.read_accounts(Product.CODEX, adapter, all_state=state, now=now)[0].meters is not None
    assert seen == ["one"]
    assert support.broker_state_path().is_file()


def test_should_read_every_account_at_the_same_time_in_roster_order(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(support, "broker_state_path", lambda: tmp_path / "broker" / "state.json")
    percent_left_by_name = {"one": 80.0, "two": 60.0, "three": 40.0}
    all_accounts = tuple(Account(Product.CODEX, each_name, tmp_path / each_name) for each_name in percent_left_by_name)
    all_reads_are_open = threading.Barrier(len(all_accounts), timeout=10)

    def reader(selected: Account) -> Meters:
        all_reads_are_open.wait()
        percent_left = percent_left_by_name[selected.name]
        return Meters(percent_left, None, percent_left, None)

    state = support._load_state(support.broker_state_path())
    readings = support.read_accounts(
        Product.CODEX,
        ProductAdapter(lambda: all_accounts, reader, "CODEX_HOME", ()),
        all_state=state,
        now=datetime(2026, 10, 3, tzinfo=timezone.utc),
    )

    assert [(each.account.name, each.meters.weekly_percent_left) for each in readings] == list(percent_left_by_name.items())
    assert len(support._load_state(support.broker_state_path())["meters"]) == len(all_accounts)


def _read_twice(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, all_results: list[object], gap: timedelta) -> object:
    monkeypatch.setattr(support, "broker_state_path", lambda: tmp_path / "broker" / "state.json")
    _recorded_sleeps(monkeypatch)
    account = Account(Product.CLAUDE, "second", tmp_path)
    pending = list(all_results)

    def reader(_selected: Account) -> Meters:
        next_outcome = pending.pop(0)
        if isinstance(next_outcome, Exception):
            raise next_outcome
        return next_outcome

    adapter = ProductAdapter(lambda: (account,), reader, "CLAUDE_CONFIG_DIR", ())
    state = support._load_state(support.broker_state_path())
    first_read_at = datetime(2026, 10, 11, 19, 20, tzinfo=timezone.utc)
    support.read_accounts(Product.CLAUDE, adapter, all_state=state, now=first_read_at)
    return support.read_accounts(Product.CLAUDE, adapter, all_state=state, now=first_read_at + gap)[0]


def test_should_keep_the_last_good_meters_when_the_usage_endpoint_rate_limits(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    rate_limited = support.WeeklyUtilizationProbeError("usage probe failed: HTTP Error 429: Too Many Requests")
    reading = _read_twice(monkeypatch, tmp_path, [Meters(74.0, None, 81.0, None), rate_limited], timedelta(minutes=5))

    assert reading.meters == Meters(74.0, None, 81.0, None)
    assert reading.unread_reason == str(rate_limited)
    assert reading.measured_at == datetime(2026, 10, 11, 19, 20, tzinfo=timezone.utc)


RATE_LIMITED_AT = datetime(2026, 10, 11, 19, 20, tzinfo=timezone.utc)


def _rate_limited_resolver(retry_after: str | None) -> object:
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after

    class Resolver:
        def read_oauth_access_token(self, credentials_path: Path, now: datetime) -> str:
            return "fixture-token"

        def _fetch_usage_payload(self, access_token: str) -> dict[str, object]:
            raise urllib.error.HTTPError(
                "https://usage.invalid", 429, "Too Many Requests", headers, None
            )

    return Resolver()


@pytest.mark.parametrize(
    ("retry_after", "expected_hold"),
    (
        pytest.param("900", timedelta(seconds=900), id="seconds-inside-the-bounds"),
        pytest.param("30", timedelta(seconds=300), id="seconds-below-the-floor"),
        pytest.param("7200", timedelta(seconds=1200), id="seconds-above-the-ceiling"),
        pytest.param(
            format_datetime(RATE_LIMITED_AT + timedelta(seconds=600), usegmt=True),
            timedelta(seconds=600),
            id="http-date",
        ),
        pytest.param("soon", timedelta(seconds=300), id="unparsable"),
        pytest.param(None, timedelta(seconds=300), id="no-header"),
    ),
)
def test_should_hold_the_probe_for_the_retry_after_of_a_rate_limit(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    retry_after: str | None,
    expected_hold: timedelta,
) -> None:
    monkeypatch.setattr(
        support, "broker_state_path", lambda: tmp_path / "broker" / "state.json"
    )
    monkeypatch.setenv("CLAUDE_USAGE_READINGS_DIR", str(tmp_path / "no-readings"))
    monkeypatch.setattr(
        claude_chain_usage,
        "_load_resolve_usage_window_module",
        lambda: _rate_limited_resolver(retry_after),
    )
    _recorded_sleeps(monkeypatch)
    account = Account(Product.CLAUDE, "main", tmp_path)
    adapter = ProductAdapter(
        lambda: (account,), support.read_claude_meters, "CLAUDE_CONFIG_DIR", ()
    )
    state = support._load_state(support.broker_state_path())

    reading = support.read_accounts(
        Product.CLAUDE, adapter, all_state=state, now=RATE_LIMITED_AT
    )[0]

    assert reading.meters is None
    assert "HTTP Error 429" in reading.unread_reason
    assert reading.retry_at == RATE_LIMITED_AT + expected_hold


def test_should_choose_on_a_forty_minute_old_reading_after_a_rate_limit_and_keep_it_in_the_state_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    rate_limited = support.WeeklyUtilizationProbeError(
        "usage probe failed: HTTP Error 429: Too Many Requests"
    )
    reading = _read_twice(
        monkeypatch,
        tmp_path,
        [Meters(74.0, None, 81.0, None), rate_limited],
        timedelta(minutes=40),
    )

    saved_entry = next(
        iter(support._load_state(support.broker_state_path())["meters"].values())
    )
    assert reading.meters == Meters(74.0, None, 81.0, None)
    assert saved_entry["meters"]["session_percent_left"] == 74.0
    assert (
        saved_entry["measured_at"]
        == datetime(2026, 10, 11, 19, 20, tzinfo=timezone.utc).timestamp()
    )
    assert saved_entry["unread_reason"] == str(rate_limited)


@pytest.mark.parametrize(
    ("gap", "expected_session_left"),
    (
        pytest.param(timedelta(hours=4, minutes=59), 74.0, id="inside-the-session-span"),
        pytest.param(timedelta(hours=5), 100.0, id="at-the-session-span"),
    ),
)
def test_should_read_a_used_window_without_a_reset_as_full_once_its_window_span_passes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, gap: timedelta, expected_session_left: float
) -> None:
    rate_limited = support.WeeklyUtilizationProbeError("usage probe failed: HTTP Error 429: Too Many Requests")
    reading = _read_twice(monkeypatch, tmp_path, [Meters(74.0, None, 81.0, None), rate_limited], gap)

    assert reading.meters == Meters(expected_session_left, None, 81.0, None)
    assert reading.unread_reason == "usage probe failed: HTTP Error 429: Too Many Requests"


def test_should_keep_the_last_good_meters_when_every_read_attempt_times_out(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    weekly_reset = RATE_LIMITED_AT + timedelta(days=4)
    timed_out = support.WeeklyUtilizationProbeError("usage probe failed: <urlopen error timed out>")
    reading = _read_twice(
        monkeypatch, tmp_path,
        [Meters(60.0, RATE_LIMITED_AT + timedelta(hours=3), 70.0, weekly_reset), timed_out, timed_out, timed_out],
        timedelta(minutes=2),
    )

    assert reading.meters == Meters(60.0, RATE_LIMITED_AT + timedelta(hours=3), 70.0, weekly_reset)
    assert reading.unread_reason == str(timed_out)
    assert reading.measured_at == RATE_LIMITED_AT
    assert reading.retry_at is None


def _usage_endpoint_refusal(status: int) -> support.WeeklyUtilizationProbeError:
    http_error = urllib.error.HTTPError("https://usage.invalid", status, "Refused", Message(), None)
    error = support.WeeklyUtilizationProbeError(f"usage probe failed: {http_error}")
    error.__cause__ = http_error
    return error


@pytest.mark.parametrize("status", (401, 403))
def test_should_keep_no_reading_when_the_usage_endpoint_refuses_the_token(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, status: int
) -> None:
    refused = _usage_endpoint_refusal(status)
    reading = _read_twice(
        monkeypatch, tmp_path,
        [Meters(60.0, RATE_LIMITED_AT + timedelta(hours=3), 70.0, RATE_LIMITED_AT + timedelta(days=4)), refused, refused, refused],
        timedelta(minutes=2),
    )

    assert reading.meters is None
    assert reading.unread_reason == str(refused)


def test_should_keep_the_good_reading_when_a_rate_limit_follows_a_timeout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(support, "broker_state_path", lambda: tmp_path / "broker" / "state.json")
    _recorded_sleeps(monkeypatch)
    account = Account(Product.CLAUDE, "second", tmp_path)
    good = Meters(60.0, RATE_LIMITED_AT + timedelta(hours=3), 70.0, RATE_LIMITED_AT + timedelta(days=4))
    timed_out = support.WeeklyUtilizationProbeError("usage probe failed: <urlopen error timed out>")
    rate_limited = support.WeeklyUtilizationProbeError("usage probe failed: HTTP Error 429: Too Many Requests")
    pending: list[object] = [good, timed_out, timed_out, timed_out, rate_limited]

    def reader(_selected: Account) -> Meters:
        outcome = pending.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    adapter = ProductAdapter(lambda: (account,), reader, "CLAUDE_CONFIG_DIR", ())
    state = support._load_state(support.broker_state_path())
    for each_gap in (timedelta(0), timedelta(minutes=2), timedelta(minutes=4)):
        last = support.read_accounts(Product.CLAUDE, adapter, all_state=state, now=RATE_LIMITED_AT + each_gap)[0]

    assert pending == []
    assert last.meters == good
    assert last.measured_at == RATE_LIMITED_AT
    assert last.retry_at == RATE_LIMITED_AT + timedelta(minutes=4, seconds=300)


def test_should_keep_last_good_meters_past_the_fallback_window_until_a_window_resets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    weekly_reset = RATE_LIMITED_AT + timedelta(days=6)
    rate_limited = support.WeeklyUtilizationProbeError("usage probe failed: HTTP Error 429: Too Many Requests")
    reading = _read_twice(
        monkeypatch, tmp_path,
        [Meters(None, None, 87.0, weekly_reset), rate_limited], timedelta(minutes=31),
    )

    assert reading.meters == Meters(None, None, 87.0, weekly_reset)
    assert reading.unread_reason == str(rate_limited)
    assert reading.measured_at == RATE_LIMITED_AT


def test_should_keep_last_good_meters_past_the_fallback_window_when_the_window_without_a_reset_is_idle(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    idle_session = Meters(100.0, None, 87.0, RATE_LIMITED_AT + timedelta(days=6))
    rate_limited = support.WeeklyUtilizationProbeError("usage probe failed: HTTP Error 429: Too Many Requests")
    reading = _read_twice(monkeypatch, tmp_path, [idle_session, rate_limited], timedelta(hours=4))

    assert reading.meters == idle_session
    assert reading.measured_at == RATE_LIMITED_AT


def test_should_read_a_kept_window_as_full_once_the_reset_it_reports_passes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    weekly_reset = RATE_LIMITED_AT + timedelta(hours=3)
    rate_limited = support.WeeklyUtilizationProbeError("usage probe failed: HTTP Error 429: Too Many Requests")
    reading = _read_twice(
        monkeypatch, tmp_path,
        [Meters(None, None, 87.0, weekly_reset), rate_limited], timedelta(hours=4),
    )

    assert reading.meters == Meters(None, None, 100.0, None)


def test_should_keep_last_good_meters_at_the_fallback_boundary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    rate_limited = support.WeeklyUtilizationProbeError("usage probe failed: HTTP Error 429")
    reading = _read_twice(
        monkeypatch, tmp_path,
        [Meters(74.0, None, 81.0, None), rate_limited], timedelta(minutes=30),
    )

    assert reading.meters == Meters(74.0, None, 81.0, None)


def test_should_restore_a_spent_session_window_once_its_reset_passes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    first_read = datetime(2026, 10, 11, 19, 20, tzinfo=timezone.utc)
    rate_limited = support.WeeklyUtilizationProbeError("usage probe failed: HTTP Error 429")
    reading = _read_twice(
        monkeypatch, tmp_path,
        [Meters(3.0, first_read + timedelta(minutes=10), 81.0, None), rate_limited],
        timedelta(minutes=25),
    )

    assert reading.meters == Meters(100.0, None, 81.0, None)
    assert reading.unread_reason == str(rate_limited)


def test_should_restore_held_meters_when_a_window_resets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(support, "broker_state_path", lambda: tmp_path / "broker" / "state.json")
    account = Account(Product.CLAUDE, "second", tmp_path)
    start = datetime(2026, 10, 11, 19, 20, tzinfo=timezone.utc)
    state = support._load_state(support.broker_state_path())
    state["meters"][support._state_key(account)] = {
        "read_at": start.timestamp(),
        "measured_at": (start - timedelta(minutes=5)).timestamp(),
        "meters": support._meter_payload(Meters(3.0, start + timedelta(minutes=1), 81.0, None)),
        "unread_reason": "usage probe failed: HTTP Error 429",
        "retry_at": (start + timedelta(minutes=5)).timestamp(),
    }
    adapter = ProductAdapter(lambda: (account,), lambda _: pytest.fail("probe during cooldown"), "CLAUDE_CONFIG_DIR", ())

    reading = support.read_accounts(Product.CLAUDE, adapter, all_state=state, now=start + timedelta(minutes=2))[0]

    assert reading.meters == Meters(100.0, None, 81.0, None)
    assert reading.retry_at == start + timedelta(minutes=5)


@pytest.mark.parametrize(
    ("measured_ahead", "is_kept"),
    ((timedelta(seconds=5), True), (timedelta(seconds=300), True), (timedelta(seconds=301), False)),
    ids=("five-seconds-ahead", "at-the-skew-bound", "past-the-skew-bound"),
)
def test_should_keep_last_good_meters_measured_within_the_clock_skew_ahead_of_now(
    measured_ahead: timedelta, is_kept: bool
) -> None:
    now = datetime(2026, 10, 11, 19, 20, tzinfo=timezone.utc)
    meters = Meters(None, None, 87.0, now + timedelta(days=6))
    entry = {
        "measured_at": (now + measured_ahead).timestamp(),
        "meters": support._meter_payload(meters),
        "unread_reason": "usage probe failed: HTTP Error 429: Too Many Requests",
    }

    kept = support._last_good_meters(entry, now)

    assert (kept is not None) is is_kept


def test_should_not_use_last_good_meters_after_a_file_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    reading = _read_twice(
        monkeypatch, tmp_path,
        [Meters(74.0, None, 81.0, None), *[OSError("credentials file missing") for _ in range(3)]],
        timedelta(minutes=5),
    )

    assert reading.meters is None
    assert reading.unread_reason == "credentials file missing"


def test_should_keep_first_measurement_time_across_rate_limit_fallbacks(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(support, "broker_state_path", lambda: tmp_path / "broker" / "state.json")
    _recorded_sleeps(monkeypatch)
    account = Account(Product.CLAUDE, "second", tmp_path)
    rate_limited = support.WeeklyUtilizationProbeError("usage probe failed: HTTP Error 429")
    pending = [Meters(74.0, None, 81.0, None), rate_limited, rate_limited]
    calls = []

    def reader(_selected: Account) -> Meters:
        calls.append(1)
        outcome = pending.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    adapter = ProductAdapter(lambda: (account,), reader, "CLAUDE_CONFIG_DIR", ())
    state = support._load_state(support.broker_state_path())
    first = datetime(2026, 10, 11, 19, 20, tzinfo=timezone.utc)
    support.read_accounts(Product.CLAUDE, adapter, all_state=state, now=first)
    second = support.read_accounts(Product.CLAUDE, adapter, all_state=state, now=first + timedelta(minutes=5))[0]
    held = support.read_accounts(Product.CLAUDE, adapter, all_state=state, now=first + timedelta(minutes=6))[0]
    third = support.read_accounts(Product.CLAUDE, adapter, all_state=state, now=first + timedelta(minutes=10))[0]

    assert second.measured_at == first
    assert held.measured_at == first
    assert third.measured_at == first
    assert len(calls) == 3


def test_should_keep_newer_measurement_when_stale_fallback_saves_last(tmp_path: Path) -> None:
    state_path = tmp_path / "broker" / "state.json"
    account = Account(Product.CLAUDE, "second", tmp_path)
    key = support._state_key(account)
    old = {"meters": {key: {"read_at": 40.0, "measured_at": 10.0, "meters": support._meter_payload(Meters(74.0, None, 81.0, None)), "unread_reason": "HTTP Error 429"}}, "spent": {}, "affinity": {}}
    newer = {"meters": {key: {"read_at": 30.0, "measured_at": 30.0, "meters": support._meter_payload(Meters(5.0, None, 81.0, None)), "unread_reason": None}}, "spent": {}, "affinity": {}}
    support._save_state(state_path, newer)
    support._save_state(state_path, old)

    assert support._load_state(state_path)["meters"][key]["meters"]["session_percent_left"] == 5.0


def test_should_extract_session_id_and_restore_runner() -> None:
    original = support.subprocess_runner

    def runner(argv: object, **options: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(argv, 0, "", "")

    with support.override_subprocess_runner(runner):
        assert support.subprocess_runner is runner
    assert support.subprocess_runner is original
    assert support.extract_session_id_from_stdout('{"session_id":"one"}') == "one"


def test_should_keep_every_concurrent_spent_mark_and_newest_meter_reading(tmp_path: Path) -> None:
    state_path = tmp_path / "broker" / "state.json"
    first_worker = support._load_state(state_path)
    second_worker = support._load_state(state_path)
    first_worker["spent"]["codex:one"] = 2000.0
    first_worker["meters"]["codex:one"] = {"read_at": 500.0, "meters": None}
    support._save_state(state_path, first_worker)
    second_worker["spent"]["codex:two"] = 3000.0
    second_worker["meters"]["codex:one"] = {"read_at": 100.0, "meters": None}
    support._save_state(state_path, second_worker)
    stale_worker = {"meters": {}, "spent": {"codex:one": 1000.0}, "affinity": {"session": "one"}}
    support._save_state(state_path, stale_worker)

    saved = support._load_state(state_path)

    assert saved["spent"] == {"codex:one": 2000.0, "codex:two": 3000.0}
    assert saved["meters"]["codex:one"]["read_at"] == 500.0
    assert saved["affinity"] == {"session": "one"}


def test_should_replace_a_stored_spent_mark_years_out_with_a_bounded_one(tmp_path: Path) -> None:
    state_path = tmp_path / "broker" / "state.json"
    support._save_state(state_path, {"meters": {}, "spent": {"claude:first": 9999999999.0, "claude:second": 2000.0}, "affinity": {}})
    bounded_reset = (datetime.now(timezone.utc) + timedelta(hours=1)).timestamp()

    support._save_state(state_path, {"meters": {}, "spent": {"claude:first": bounded_reset}, "affinity": {}})

    assert support._load_state(state_path)["spent"] == {"claude:first": bounded_reset, "claude:second": 2000.0}


def test_should_retry_windows_lock_until_contention_clears(tmp_path: Path) -> None:
    lock_descriptor = os.open(tmp_path / "state.json.lock", os.O_CREAT | os.O_RDWR)
    all_calls: list[tuple[int, int, int]] = []

    def locking(descriptor: int, mode: int, byte_count: int) -> None:
        all_calls.append((descriptor, mode, byte_count))
        if len(all_calls) < 3:
            raise OSError(errno.EDEADLOCK, "Resource deadlock avoided")

    try:
        support._acquire_windows_lock(lock_descriptor, locking, 7)
    finally:
        os.close(lock_descriptor)

    assert all_calls == [(lock_descriptor, 7, 1)] * 3


def test_should_raise_windows_lock_error_other_than_contention(tmp_path: Path) -> None:
    lock_descriptor = os.open(tmp_path / "state.json.lock", os.O_CREAT | os.O_RDWR)
    all_calls: list[int] = []

    def locking(descriptor: int, mode: int, byte_count: int) -> None:
        all_calls.append(descriptor)
        raise OSError(errno.EBADF, "Bad file descriptor")

    try:
        with pytest.raises(OSError):
            support._acquire_windows_lock(lock_descriptor, locking, 7)
    finally:
        os.close(lock_descriptor)

    assert all_calls == [lock_descriptor]


GRANDCHILD_HEARTBEAT_SCRIPT = (
    "import os, pathlib, sys, time\n"
    "heartbeat = pathlib.Path(sys.argv[1])\n"
    "staging = heartbeat.with_name(heartbeat.name + '.staging')\n"
    "for each_beat in range(300):\n"
    "    staging.write_text(str(each_beat), encoding='utf-8')\n"
    "    while True:\n"
    "        try:\n"
    "            os.replace(staging, heartbeat)\n"
    "            break\n"
    "        except PermissionError:\n"
    "            time.sleep(0.01)\n"
    "    time.sleep(0.1)\n"
)
TREE_END_SETTLE_SECONDS = 0.5
HEARTBEAT_WATCH_SECONDS = 0.5


def _beat_after_the_tree_ends(heartbeat_file: Path) -> str:
    time.sleep(TREE_END_SETTLE_SECONDS)
    return heartbeat_file.read_text(encoding="utf-8")

CHILD_SCRIPT = (
    "import subprocess, sys, time\n"
    "subprocess.Popen([sys.executable, '-c', sys.argv[1], sys.argv[2]])\n"
    "time.sleep(60)\n"
)


def test_should_end_grandchildren_when_the_job_times_out(tmp_path: Path) -> None:
    heartbeat_file = tmp_path / "heartbeat.txt"

    with pytest.raises(subprocess.TimeoutExpired):
        support._run_captured_subprocess(
            [sys.executable, "-c", CHILD_SCRIPT, GRANDCHILD_HEARTBEAT_SCRIPT, str(heartbeat_file)],
            timeout=5,
        )

    beat_after_timeout = _beat_after_the_tree_ends(heartbeat_file)
    time.sleep(HEARTBEAT_WATCH_SECONDS)
    assert beat_after_timeout.isdigit()
    assert heartbeat_file.read_text(encoding="utf-8") == beat_after_timeout


def test_should_end_grandchildren_when_the_broker_is_interrupted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    heartbeat_file = tmp_path / "heartbeat.txt"
    original_communicate = subprocess.Popen.communicate

    def interrupted_communicate(process: subprocess.Popen[bytes], *args: object, **kwargs: object) -> object:
        try:
            return original_communicate(process, *args, timeout=5)
        except subprocess.TimeoutExpired:
            raise KeyboardInterrupt from None

    monkeypatch.setattr(subprocess.Popen, "communicate", interrupted_communicate)

    with pytest.raises(KeyboardInterrupt):
        support._run_captured_subprocess(
            [sys.executable, "-c", CHILD_SCRIPT, GRANDCHILD_HEARTBEAT_SCRIPT, str(heartbeat_file)],
        )

    beat_after_interrupt = _beat_after_the_tree_ends(heartbeat_file)
    time.sleep(HEARTBEAT_WATCH_SECONDS)
    assert beat_after_interrupt.isdigit()
    assert heartbeat_file.read_text(encoding="utf-8") == beat_after_interrupt


def _record_launches(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    all_launched_argv: list[list[str]] = []

    class FakeProcess:
        returncode = 0

        def __init__(self, all_argv: list[str], **options: object) -> None:
            all_launched_argv.append(list(all_argv))

        def __enter__(self) -> "FakeProcess":
            return self

        def __exit__(self, *exception_info: object) -> None:
            return None

        def communicate(self, **options: object) -> tuple[None, None]:
            return None, None

    monkeypatch.setattr(support.subprocess, "Popen", FakeProcess)
    return all_launched_argv


def test_should_launch_the_path_resolved_command_file(monkeypatch: pytest.MonkeyPatch) -> None:
    resolved_command = r"C:\Users\someone\AppData\Roaming\npm\claude.cmd"
    monkeypatch.setattr(shutil, "which", lambda name: resolved_command if name == "claude" else None)
    all_launched_argv = _record_launches(monkeypatch)

    completion = support.subprocess_runner(["claude", "-p"], input=b"", encoding="utf-8", errors="replace")

    assert all_launched_argv == [[resolved_command, "-p"]]
    assert completion.returncode == 0


def test_should_refuse_to_launch_a_bare_command_missing_from_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setattr(support.subprocess, "Popen", lambda *arguments, **options: pytest.fail("a missing command ran"))

    with pytest.raises(FileNotFoundError) as raised:
        support.subprocess_runner(["claude", "-p"])

    assert raised.value.errno == errno.ENOENT
    assert raised.value.filename == "claude"


@pytest.mark.parametrize("metacharacter", ["&", "|", "<", ">", "^", "%", "!", '"', "\n", "\r"])
def test_should_refuse_a_batch_file_argument_that_cmd_would_parse(
    monkeypatch: pytest.MonkeyPatch, metacharacter: str
) -> None:
    resolved_command = r"C:\Users\someone\AppData\Roaming\npm\claude.cmd"
    monkeypatch.setattr(shutil, "which", lambda name: resolved_command)
    monkeypatch.setattr(support.subprocess, "Popen", lambda *arguments, **options: pytest.fail("a batch file ran"))

    with pytest.raises(OSError) as raised:
        support.subprocess_runner(["claude", "-p", f"fix{metacharacter}test"])

    assert raised.value.errno == errno.EINVAL
    assert raised.value.filename == resolved_command
    assert "stdin" in raised.value.strerror


def test_should_refuse_metacharacters_for_an_uppercase_bat_extension(monkeypatch: pytest.MonkeyPatch) -> None:
    resolved_command = r"C:\tools\CLAUDE.BAT"
    monkeypatch.setattr(shutil, "which", lambda name: resolved_command)
    monkeypatch.setattr(support.subprocess, "Popen", lambda *arguments, **options: pytest.fail("a batch file ran"))

    with pytest.raises(OSError) as raised:
        support.subprocess_runner(["claude", "a & b"])

    assert raised.value.errno == errno.EINVAL


def test_should_launch_a_batch_file_with_flags_only(monkeypatch: pytest.MonkeyPatch) -> None:
    resolved_command = r"C:\Users\someone\AppData\Roaming\npm\claude.cmd"
    monkeypatch.setattr(shutil, "which", lambda name: resolved_command)
    all_launched_argv = _record_launches(monkeypatch)

    support.subprocess_runner(["claude", "-p", "--output-format", "json", "--model", "opus"], input=b"a & b")

    assert all_launched_argv == [[resolved_command, "-p", "--output-format", "json", "--model", "opus"]]


def test_should_pass_metacharacters_to_an_executable_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    resolved_command = "/usr/local/bin/claude"
    monkeypatch.setattr(shutil, "which", lambda name: resolved_command)
    all_launched_argv = _record_launches(monkeypatch)

    support.subprocess_runner(["claude", "-p", 'say "a & b" | 100%!'])

    assert all_launched_argv == [[resolved_command, "-p", 'say "a & b" | 100%!']]


def test_should_write_child_output_into_the_live_log_while_it_runs(tmp_path: Path) -> None:
    live_log = tmp_path / "worker.jsonl"
    child_script = "import sys, pathlib; print('first', flush=True); sys.stdout.write(pathlib.Path(sys.argv[1]).read_text())"

    completed = support._run_captured_subprocess([sys.executable, "-c", child_script, str(live_log)], live_log=live_log)

    assert completed.stdout == "first\nfirst\n"
    assert live_log.read_text(encoding="utf-8") == "first\nfirst\n"


def test_should_match_order_names_to_an_account_named_by_its_windows_launcher_path() -> None:
    launcher_account = Account(
        Product.CLAUDE,
        "C:\\Users\\someone\\.local\\bin\\claude-editor.cmd",
        Path("/profiles/editor"),
        False,
        "C:\\Users\\someone\\.local\\bin\\claude-editor.cmd",
    )

    ranked = support._with_priorities((launcher_account,), ("claude-other", "claude-editor"))

    assert ranked[0].priority == 1


def test_should_run_the_cli_against_the_account_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    all_calls: list[tuple[list[str], dict[str, str]]] = []

    def fake_run(command: list[str], **keyword_arguments: object) -> subprocess.CompletedProcess[bytes]:
        environment = keyword_arguments["env"]
        assert isinstance(environment, dict)
        all_calls.append((command, environment))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(support, "resolve_claude_path", lambda: Path("claude"))
    monkeypatch.setattr(support.subprocess, "run", fake_run)

    assert support.refresh_claude_login(tmp_path) is True
    [(command, environment)] = all_calls
    assert command[:5] == ["claude", "-p", "ok", "--model", "haiku"]
    assert command[command.index("--setting-sources") + 1] == "local"
    assert json.loads(command[command.index("--settings") + 1]) == {"enabledPlugins": {}, "autoMemoryEnabled": False}
    assert "--strict-mcp-config" in command
    assert json.loads(command[command.index("--mcp-config") + 1]) == {"mcpServers": {}}
    assert "--no-session-persistence" in command
    assert "--disable-slash-commands" in command
    assert command[command.index("--tools") + 1] == ""
    assert command[command.index("--max-turns") + 1] == "1"
    assert environment["CLAUDE_CONFIG_DIR"] == str(tmp_path)
    assert environment["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] == "1"
    assert environment["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"
    assert environment["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] == "1"
    assert environment["DISABLE_TELEMETRY"] == "1"
    assert environment["DISABLE_ERROR_REPORTING"] == "1"
    assert environment["DISABLE_AUTOUPDATER"] == "1"


def test_should_skip_the_refresh_without_a_cli(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(support, "resolve_claude_path", lambda: None)

    assert support.refresh_claude_login(tmp_path) is False


def test_should_find_the_cli_in_the_local_bin_folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    local_claude = tmp_path / ".local" / "bin" / "claude"
    local_claude.parent.mkdir(parents=True)
    local_claude.write_text("", encoding="utf-8")
    monkeypatch.setattr(support.shutil, "which", lambda name: None)
    monkeypatch.setattr(support.Path, "home", classmethod(lambda cls: tmp_path))

    assert support.resolve_claude_path() == local_claude


@pytest.mark.parametrize("blank_home", ("", " ", "\t", "  \t \n"))
def test_should_take_the_home_directory_default_when_codex_home_is_blank(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, blank_home: str
) -> None:
    monkeypatch.setattr(support.Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setenv("CODEX_HOME", blank_home)

    account = support.codex_default_account()

    assert account.home == (tmp_path / ".codex").resolve()
    assert account.name == "default"


def test_should_read_the_exported_codex_home_without_its_padding(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    exported_home = tmp_path / "exported-home"
    monkeypatch.setenv("CODEX_HOME", f"  {exported_home}  ")

    account = support.codex_default_account()

    assert account.home == exported_home.resolve()


def test_should_name_the_main_home_as_the_main_claude_account(isolated_home: Path) -> None:
    account = support.main_claude_account()

    assert account == Account(Product.CLAUDE, "main", (isolated_home / ".claude").resolve(), True, "claude")


def test_should_mark_the_cloud_session_reading_as_the_session_account(isolated_home: Path) -> None:
    read_time = datetime(2026, 11, 17, tzinfo=timezone.utc)

    reading = support.cloud_session_reading(read_time)

    assert reading.account == support.main_claude_account()
    assert reading.meters is None
    assert reading.unread_reason == "cloud session: the usage meter is not read"
    assert reading.measured_at == read_time
    assert reading.is_cloud_session_account


def test_should_read_no_meter_and_no_roster_for_claude_in_a_cloud_session(
    monkeypatch: pytest.MonkeyPatch, isolated_home: Path
) -> None:
    monkeypatch.setenv("CLAUDE_CODE_REMOTE", "true")
    read_time = datetime(2026, 11, 17, tzinfo=timezone.utc)
    all_state = {"meters": {}, "spent": {}, "affinity": {}}
    adapter = ProductAdapter(
        lambda: pytest.fail("the roster was read"),
        lambda account: pytest.fail("a meter was read"),
        "CLAUDE_CONFIG_DIR",
        (),
    )

    all_readings = support.read_accounts(Product.CLAUDE, adapter, all_state=all_state, now=read_time)

    assert all_readings == (support.cloud_session_reading(read_time),)
    assert all_readings[0].is_cloud_session_account
    assert all_state["meters"] == {}
    assert not support.broker_state_path().exists()


def test_should_read_the_codex_roster_as_usual_in_a_cloud_session(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_CODE_REMOTE", "true")
    read_time = datetime(2026, 11, 17, tzinfo=timezone.utc)
    codex_account = Account(Product.CODEX, "codex-1", Path("/profiles/codex-1"), command="codex-1")
    codex_meters = Meters(80, read_time + timedelta(hours=5), 80, read_time + timedelta(days=3), "pro")
    adapter = ProductAdapter(lambda: (codex_account,), lambda account: codex_meters, "CODEX_HOME", ())

    all_readings = support.read_accounts(
        Product.CODEX, adapter, all_state={"meters": {}, "spent": {}, "affinity": {}}, now=read_time
    )

    assert [each_reading.account.name for each_reading in all_readings] == ["codex-1"]
    assert all_readings[0].meters == codex_meters
    assert not all_readings[0].is_cloud_session_account


@pytest.mark.parametrize(
    ("status", "has_cause"),
    ((401, True), (403, False), (429, True)),
)
def test_should_keep_the_usage_endpoint_http_status_of_a_failed_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, status: int, has_cause: bool
) -> None:
    _recorded_sleeps(monkeypatch)
    http_error = urllib.error.HTTPError("https://usage.invalid", status, "refused", Message(), None)

    def refused_reader(_account: Account) -> Meters:
        error = support.WeeklyUtilizationProbeError(f"usage probe failed: {http_error}")
        if has_cause:
            error.__cause__ = http_error
        raise error

    meter_read = support.read_meters_with_backoff(refused_reader, Account(Product.CLAUDE, "main", tmp_path))

    assert meter_read.http_status == status


def test_should_keep_no_http_status_for_a_read_that_carries_none(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _recorded_sleeps(monkeypatch)

    def timed_out_reader(_account: Account) -> Meters:
        raise support.WeeklyUtilizationProbeError("usage probe failed: timed out")

    meter_read = support.read_meters_with_backoff(timed_out_reader, Account(Product.CLAUDE, "main", tmp_path))

    assert meter_read.http_status is None


def test_should_read_only_the_last_codex_error_line_after_the_transcript() -> None:
    quota_line = "You've hit your usage limit. Try again at 3:05 PM."
    echoed_then_failed = f"exec\ncat log.txt\nERROR: {quota_line}\nERROR: stream disconnected before completion\n"
    failed_on_quota = f"codex\nworking\nERROR: stream disconnected before completion\nERROR: {quota_line}\n"
    signatures = support.codex_usage_limit_signatures()

    assert support.codex_usage_limit_message("", echoed_then_failed, signatures) is None
    assert support.codex_usage_limit_message("", failed_on_quota, signatures) == quota_line
