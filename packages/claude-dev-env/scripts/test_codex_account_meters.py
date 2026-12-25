"""Tests for the reader of one Codex account's rate-limit windows."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path

import pytest

from codex_account_meters import (
    CodexExecutableNotFoundError,
    CodexMeterUnreadError,
    exchange_with_app_server,
    parse_rate_limits_reply,
    read_codex_meters,
    read_rate_limit_records,
    request_messages,
    resolve_codex_path,
)

RESET_SECONDS = 1790000000


def reply_line(rate_limits: object) -> str:
    return json.dumps(
        {"jsonrpc": "2.0", "id": 2, "result": {"rateLimits": rate_limits}}
    )


class TestParseRateLimitsReply:
    def should_read_every_window(self) -> None:
        meters = parse_rate_limits_reply(
            reply_line(
                {
                    "primary": {
                        "usedPercent": 30,
                        "windowDurationMins": 300,
                        "resetsAt": RESET_SECONDS,
                    },
                    "secondary": {
                        "usedPercent": 85,
                        "windowDurationMins": 10080,
                        "resetsAt": RESET_SECONDS,
                    },
                }
            )
        )
        assert [each.used_percent for each in meters.all_windows] == [30.0, 85.0]
        assert [each.duration_minutes for each in meters.all_windows] == [300, 10080]
        assert meters.all_windows[0].resets_at == datetime.fromtimestamp(
            RESET_SECONDS, tz=timezone.utc
        )

    def should_read_a_reply_with_one_window(self) -> None:
        meters = parse_rate_limits_reply(
            reply_line(
                {
                    "primary": None,
                    "secondary": {"usedPercent": 40, "windowDurationMins": 10080},
                }
            )
        )
        assert [each.used_percent for each in meters.all_windows] == [40.0]

    def should_read_the_plan_type_beside_the_windows(self) -> None:
        meters = parse_rate_limits_reply(
            reply_line({"primary": {"usedPercent": 40}, "planType": "promax"})
        )
        assert meters.plan_type == "promax"

    def should_read_a_reply_without_a_plan_type(self) -> None:
        meters = parse_rate_limits_reply(reply_line({"primary": {"usedPercent": 40}}))
        assert meters.plan_type is None

    def should_read_the_credits_beside_the_windows(self) -> None:
        meters = parse_rate_limits_reply(
            reply_line(
                {
                    "primary": {"usedPercent": 40},
                    "credits": {
                        "hasCredits": True,
                        "unlimited": False,
                        "balance": "83600.8856485000",
                    },
                }
            )
        )
        assert meters.has_credits is True
        assert meters.is_credits_unlimited is False
        assert meters.credit_balance == pytest.approx(83600.8856485)

    def should_read_unlimited_credits(self) -> None:
        meters = parse_rate_limits_reply(
            reply_line(
                {
                    "primary": {"usedPercent": 40},
                    "credits": {"hasCredits": False, "unlimited": True, "balance": None},
                }
            )
        )
        assert meters.is_credits_unlimited is True
        assert meters.has_credits is False
        assert meters.credit_balance is None

    @pytest.mark.parametrize(
        "raw_credits",
        [
            None,
            {},
            "none",
            [],
            {"hasCredits": False, "unlimited": False, "balance": None},
        ],
    )
    def should_read_no_credits_when_the_reply_names_none(self, raw_credits: object) -> None:
        meters = parse_rate_limits_reply(
            reply_line({"primary": {"usedPercent": 40}, "credits": raw_credits})
        )
        assert meters.has_credits is False
        assert meters.is_credits_unlimited is False
        assert meters.credit_balance is None

    def should_read_a_reply_without_a_credits_object(self) -> None:
        meters = parse_rate_limits_reply(reply_line({"primary": {"usedPercent": 40}}))
        assert meters.has_credits is False
        assert meters.is_credits_unlimited is False
        assert meters.credit_balance is None

    @pytest.mark.parametrize(
        ("raw_balance", "expected_balance"),
        [
            ("12.5", 12.5),
            (7, 7.0),
            (7.25, 7.25),
            (" 3 ", 3.0),
            ("0", 0.0),
            ("abc", None),
            ("nan", None),
            ("inf", None),
            (True, None),
            ([], None),
        ],
    )
    def should_read_the_balance_as_a_finite_number(
        self, raw_balance: object, expected_balance: float | None
    ) -> None:
        meters = parse_rate_limits_reply(
            reply_line(
                {
                    "primary": {"usedPercent": 40},
                    "credits": {"hasCredits": True, "balance": raw_balance},
                }
            )
        )
        assert meters.credit_balance == expected_balance

    @pytest.mark.parametrize("raw_flag", ["true", 1, "yes", None])
    def should_count_only_a_json_true_as_a_credits_flag(self, raw_flag: object) -> None:
        meters = parse_rate_limits_reply(
            reply_line(
                {
                    "primary": {"usedPercent": 40},
                    "credits": {"hasCredits": raw_flag, "unlimited": raw_flag},
                }
            )
        )
        assert meters.has_credits is False
        assert meters.is_credits_unlimited is False

    def should_clamp_used_percent_past_full(self) -> None:
        meters = parse_rate_limits_reply(reply_line({"primary": {"usedPercent": 130}}))
        assert [each.used_percent for each in meters.all_windows] == [100.0]

    @pytest.mark.parametrize(
        "line",
        [
            "not json",
            json.dumps({"id": 2, "error": {"message": "not signed in"}}),
            reply_line({"primary": None, "secondary": None}),
            reply_line({"primary": {"usedPercent": "high"}}),
            json.dumps({"id": 2, "result": {}}),
        ],
    )
    def should_raise_unread_for_a_reply_without_a_usable_window(
        self, line: str
    ) -> None:
        with pytest.raises(CodexMeterUnreadError):
            parse_rate_limits_reply(line)


class TestShortWindowPercentLeft:
    def should_read_the_room_left_in_the_five_hour_window(self) -> None:
        meters = parse_rate_limits_reply(
            reply_line(
                {
                    "primary": {"usedPercent": 70, "windowDurationMins": 300},
                    "secondary": {"usedPercent": 20, "windowDurationMins": 10080},
                }
            )
        )
        assert meters.short_window_percent_left == 30.0

    def should_name_no_short_window_for_a_weekly_only_account(self) -> None:
        meters = parse_rate_limits_reply(
            reply_line({"secondary": {"usedPercent": 20, "windowDurationMins": 10080}})
        )
        assert meters.short_window_percent_left is None

    def should_count_a_window_without_a_length_as_weekly(self) -> None:
        meters = parse_rate_limits_reply(reply_line({"primary": {"usedPercent": 90}}))
        assert meters.short_window_percent_left is None
        assert meters.weekly_window is not None
        assert meters.weekly_window.used_percent == 90.0


class TestTightestWindows:
    def should_pick_the_most_used_window_in_each_class(self) -> None:
        meters = parse_rate_limits_reply(
            reply_line(
                {
                    "primary": {"usedPercent": 70, "windowDurationMins": 300, "resetsAt": RESET_SECONDS},
                    "secondary": {"usedPercent": 20, "windowDurationMins": 10080, "resetsAt": RESET_SECONDS + 3600},
                }
            )
        )
        assert meters.short_window is not None
        assert meters.short_window.resets_at == datetime.fromtimestamp(RESET_SECONDS, tz=timezone.utc)
        assert meters.weekly_window is not None
        assert meters.weekly_window.resets_at == datetime.fromtimestamp(RESET_SECONDS + 3600, tz=timezone.utc)

    def should_name_no_weekly_window_for_a_short_only_account(self) -> None:
        meters = parse_rate_limits_reply(reply_line({"primary": {"usedPercent": 70, "windowDurationMins": 300}}))
        assert meters.weekly_window is None


class TestReadCodexMeters:
    def should_send_the_handshake_then_the_read_under_the_home(self) -> None:
        all_calls: list[tuple[Path, Path, list[str]]] = []

        def fake_exchange(
            codex_path: Path,
            codex_home: Path,
            all_messages: Sequence[Mapping[str, object]],
        ) -> list[str]:
            all_calls.append(
                (
                    codex_path,
                    codex_home,
                    [str(each.get("method")) for each in all_messages],
                )
            )
            return [
                json.dumps({"id": 1, "result": {}}),
                reply_line({"primary": {"usedPercent": 20}}),
            ]

        meters = read_codex_meters(Path("codex"), Path("profiles") / "codex-1", fake_exchange)
        assert [each.used_percent for each in meters.all_windows] == [20.0]
        assert all_calls == [
            (
                Path("codex"),
                Path("profiles") / "codex-1",
                ["initialize", "initialized", "account/rateLimits/read"],
            )
        ]

    @pytest.mark.parametrize(
        ("error", "http_status"),
        [
            (
                {
                    "code": -32603,
                    "message": "failed to fetch codex rate limits: GET https://chatgpt.com/backend-api/wham/usage failed: 401 Unauthorized; body={}",
                },
                401,
            ),
            ({"code": -32603, "message": "failed to fetch codex rate limits: timed out"}, None),
            ({"code": -32600, "message": "codex account authentication required to read rate limits"}, None),
            ({"code": 1}, None),
        ],
    )
    def should_carry_the_usage_endpoint_status_of_a_failed_read(
        self, error: dict[str, object], http_status: int | None
    ) -> None:
        with pytest.raises(CodexMeterUnreadError) as raised:
            read_rate_limit_records(
                Path("codex"),
                Path("/h"),
                lambda *_: [json.dumps({"id": 2, "error": error})],
            )

        assert raised.value.http_status == http_status

    def should_raise_unread_when_the_server_never_answers(self) -> None:
        with pytest.raises(CodexMeterUnreadError):
            read_codex_meters(
                Path("codex"), Path("/h"), lambda *_: [json.dumps({"id": 1})]
            )

    def should_raise_unread_when_the_server_cannot_start(self) -> None:
        def broken_exchange(*_: object) -> list[str]:
            raise FileNotFoundError("codex")

        with pytest.raises(CodexMeterUnreadError):
            read_codex_meters(Path("codex"), Path("/h"), broken_exchange)


class TestReadRateLimitRecords:
    def should_return_every_limit_record_the_reply_carries(self) -> None:
        rate_limit_records = {
            "rateLimits": {"limitId": "codex", "primary": {"usedPercent": 20}},
            "rateLimitsByLimitId": {
                "codex": {"limitId": "codex", "planType": "pro"},
                "codex_other": {"limitId": "codex_other"},
            },
        }

        assert (
            read_rate_limit_records(
                Path("codex"),
                Path("/h"),
                lambda *_: [json.dumps({"id": 1}), json.dumps({"id": 2, "result": rate_limit_records})],
            )
            == rate_limit_records
        )

    def should_raise_unread_on_an_error_reply(self) -> None:
        with pytest.raises(CodexMeterUnreadError, match="read failed"):
            read_rate_limit_records(
                Path("codex"),
                Path("/h"),
                lambda *_: [json.dumps({"id": 2, "error": {"code": 1}})],
            )

    def should_raise_unread_when_the_server_never_answers(self) -> None:
        with pytest.raises(CodexMeterUnreadError, match="no rate-limit reply"):
            read_rate_limit_records(Path("codex"), Path("/h"), lambda *_: [])


FAKE_APP_SERVER = """#!/usr/bin/env python3
import json, os, sys
for line in sys.stdin:
    message = json.loads(line)
    if message.get("id") == 2:
        used = 12 if os.environ.get("CODEX_HOME", "").endswith("codex-2") else 99
        print(json.dumps({"id": 2, "result": {"rateLimits": {"primary": {"usedPercent": used}}}}), flush=True)
"""


class TestExchangeWithAppServer:
    @pytest.mark.skipif(os.name == "nt", reason="the fake server runs through a shebang")
    def should_read_the_reply_while_input_stays_open(self, tmp_path: Path) -> None:
        fake_codex = tmp_path / "codex"
        fake_codex.write_text(FAKE_APP_SERVER)
        fake_codex.chmod(0o755)

        meters = read_codex_meters(fake_codex, tmp_path / "codex-2", exchange_with_app_server)

        assert [each.used_percent for each in meters.all_windows] == [12.0]

    @pytest.mark.skipif(os.name == "nt", reason="the fake server runs through a shebang")
    def should_let_the_server_end_by_itself_with_plugins_off(self, tmp_path: Path) -> None:
        record = tmp_path / "ended.json"
        fake_codex = tmp_path / "codex"
        fake_codex.write_text(
            f"{FAKE_APP_SERVER}open({str(record)!r}, 'w').write(json.dumps(sys.argv[1:]))\n"
        )
        fake_codex.chmod(0o755)

        read_codex_meters(fake_codex, tmp_path / "codex-2", exchange_with_app_server)

        assert json.loads(record.read_text())[-2:] == ["--disable", "plugins"]


class TestRequestMessages:
    def should_ask_for_rate_limits_after_the_handshake(self) -> None:
        all_messages = request_messages()
        assert [each.get("id") for each in all_messages] == [1, None, 2]
        assert all_messages[2]["method"] == "account/rateLimits/read"


class TestResolveCodexPath:
    def should_use_the_named_path(self, tmp_path: Path) -> None:
        assert resolve_codex_path(tmp_path / "codex.exe") == tmp_path / "codex.exe"

    def should_raise_when_no_codex_is_found(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PATH", "")
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        with pytest.raises(CodexExecutableNotFoundError):
            resolve_codex_path(None)
