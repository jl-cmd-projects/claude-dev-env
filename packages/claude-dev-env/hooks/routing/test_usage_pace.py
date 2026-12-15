import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import usage_pace
from usage_pace import (
    UsageUnreadable,
    build_verdict,
    measure_account_pace,
    measure_window_pace,
)

USAGE_PACE_SCRIPT = Path(__file__).resolve().parent / "usage_pace.py"
NOW = datetime(2026, 9, 29, 13, 57, 40, tzinfo=timezone.utc)
FIVE_HOUR_RESET = "2026-09-29T18:50:00+00:00"
WEEKLY_RESET = "2026-10-03T20:00:00+00:00"


def _payload(five_hour_used: float, weekly_used: float) -> dict[str, object]:
    return {
        "five_hour": {"utilization": five_hour_used, "resets_at": FIVE_HOUR_RESET},
        "seven_day": {"utilization": weekly_used, "resets_at": WEEKLY_RESET},
        "seven_day_opus": None,
    }


def _run_script(tmp_path: Path, payload: object) -> tuple[int, dict[str, object]]:
    payload_path = tmp_path / "usage.json"
    payload_path.write_text(json.dumps(payload), encoding="utf-8")
    completed = subprocess.run(
        [
            sys.executable,
            str(USAGE_PACE_SCRIPT),
            "--payload-file",
            str(payload_path),
            "--now",
            NOW.isoformat(),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return completed.returncode, json.loads(completed.stdout)


def test_should_hold_a_window_clear_before_ten_percent_of_it_has_elapsed() -> None:
    pace = measure_window_pace(
        "five_hour",
        timedelta(hours=5),
        {"utilization": 3.0, "resets_at": FIVE_HOUR_RESET},
        NOW,
    )
    assert pace.elapsed_percent == 2.6
    assert pace.over_pace is False


def test_should_flag_a_window_whose_spend_runs_ahead_of_the_clock_past_the_floor() -> (
    None
):
    pace = measure_window_pace(
        "five_hour",
        timedelta(hours=5),
        {"utilization": 50.0, "resets_at": "2026-09-29T17:00:00+00:00"},
        NOW,
    )
    assert pace.elapsed_percent == 39.2
    assert pace.over_pace is True


def test_should_clear_a_window_whose_spend_trails_the_clock() -> None:
    pace = measure_window_pace(
        "seven_day",
        timedelta(days=7),
        {"utilization": 20.0, "resets_at": WEEKLY_RESET},
        NOW,
    )
    assert pace.elapsed_percent == 39.3
    assert pace.over_pace is False


def test_should_clamp_elapsed_time_to_the_window_length() -> None:
    long_past_reset = measure_window_pace(
        "five_hour",
        timedelta(hours=5),
        {"utilization": 99.0, "resets_at": "2026-09-29T10:00:00Z"},
        NOW,
    )
    assert long_past_reset.elapsed_percent == 100.0
    assert long_past_reset.over_pace is False


def test_should_report_over_pace_when_any_window_runs_ahead() -> None:
    verdict = build_verdict(measure_account_pace(_payload(1.0, 93.0), NOW), NOW)
    assert verdict["over_pace"] is True
    assert [each["over_pace"] for each in verdict["windows"]] == [False, True]


def test_should_report_under_pace_when_every_window_trails() -> None:
    verdict = build_verdict(measure_account_pace(_payload(1.0, 20.0), NOW), NOW)
    assert verdict["over_pace"] is False


@pytest.mark.parametrize(
    "broken_payload",
    [
        {"five_hour": {"utilization": 1.0, "resets_at": FIVE_HOUR_RESET}},
        {"five_hour": None, "seven_day": None},
        {},
        {
            "five_hour": {"utilization": None, "resets_at": FIVE_HOUR_RESET},
            "seven_day": {"utilization": 1.0, "resets_at": WEEKLY_RESET},
        },
        {
            "five_hour": {"utilization": 1.0, "resets_at": "soon"},
            "seven_day": {"utilization": 1.0, "resets_at": WEEKLY_RESET},
        },
    ],
)
def test_should_treat_a_missing_or_unreadable_window_as_unreadable(
    broken_payload: dict[str, object],
) -> None:
    with pytest.raises(UsageUnreadable):
        measure_account_pace(broken_payload, NOW)


@pytest.mark.parametrize(
    "weekly_only_payload",
    [
        {"five_hour": None, "seven_day": {"utilization": 93.0, "resets_at": WEEKLY_RESET}},
        {"seven_day": {"utilization": 93.0, "resets_at": WEEKLY_RESET}},
    ],
)
def test_should_measure_only_the_weekly_window_when_the_account_has_no_five_hour_window(
    weekly_only_payload: dict[str, object],
) -> None:
    all_window_paces = measure_account_pace(weekly_only_payload, NOW)
    assert [each.name for each in all_window_paces] == ["seven_day"]
    verdict = build_verdict(all_window_paces, NOW)
    assert verdict["over_pace"] is True
    assert [each["window"] for each in verdict["windows"]] == ["seven_day"]


def test_should_report_under_pace_when_a_weekly_only_account_trails_the_clock() -> None:
    weekly_only_payload = {
        "five_hour": None,
        "seven_day": {"utilization": 20.0, "resets_at": WEEKLY_RESET},
    }
    verdict = build_verdict(measure_account_pace(weekly_only_payload, NOW), NOW)
    assert verdict["over_pace"] is False
    assert [each["window"] for each in verdict["windows"]] == ["seven_day"]


def test_should_still_reject_a_five_hour_window_that_is_present_but_unreadable() -> None:
    broken_five_hour_payload = {
        "five_hour": {"utilization": 1.0},
        "seven_day": {"utilization": 1.0, "resets_at": WEEKLY_RESET},
    }
    with pytest.raises(UsageUnreadable):
        measure_account_pace(broken_five_hour_payload, NOW)


def test_should_exit_zero_with_the_verdict_when_over_pace(tmp_path: Path) -> None:
    exit_code, verdict = _run_script(tmp_path, _payload(3.0, 93.0))
    assert exit_code == 0
    assert verdict["over_pace"] is True


def test_should_exit_one_when_under_pace(tmp_path: Path) -> None:
    exit_code, verdict = _run_script(tmp_path, _payload(1.0, 20.0))
    assert exit_code == 1
    assert verdict["over_pace"] is False


def test_should_exit_zero_for_a_weekly_only_account_running_ahead(tmp_path: Path) -> None:
    exit_code, verdict = _run_script(
        tmp_path,
        {"five_hour": None, "seven_day": {"utilization": 93.0, "resets_at": WEEKLY_RESET}},
    )
    assert exit_code == 0
    assert verdict["over_pace"] is True
    assert [each["window"] for each in verdict["windows"]] == ["seven_day"]


def test_should_exit_one_for_a_weekly_only_account_under_pace(tmp_path: Path) -> None:
    exit_code, verdict = _run_script(
        tmp_path,
        {"five_hour": None, "seven_day": {"utilization": 20.0, "resets_at": WEEKLY_RESET}},
    )
    assert exit_code == 1
    assert verdict["over_pace"] is False
    assert [each["window"] for each in verdict["windows"]] == ["seven_day"]


def test_should_exit_two_with_a_null_verdict_when_unreadable(tmp_path: Path) -> None:
    exit_code, verdict = _run_script(tmp_path, {"five_hour": None})
    assert exit_code == 2
    assert verdict["over_pace"] is None
    assert verdict["error"] == "usage response has no seven_day window"


def test_should_read_the_cli_credential_file_when_no_ingress_token_file_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".credentials.json").write_text(
        json.dumps({"claudeAiOauth": {"accessToken": "token-from-cli"}}), encoding="utf-8"
    )
    monkeypatch.delenv("CLAUDE_SESSION_INGRESS_TOKEN_FILE", raising=False)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))

    assert usage_pace._read_session_ingress_bearer() == "token-from-cli"


def _write_account_home(user_home: Path, folder_name: str, account_uuid: str, token: str) -> None:
    config_home = user_home / folder_name
    config_home.mkdir(parents=True)
    (config_home / ".claude.json").write_text(
        json.dumps({"oauthAccount": {"accountUuid": account_uuid}}), encoding="utf-8"
    )
    (config_home / ".credentials.json").write_text(
        json.dumps({"claudeAiOauth": {"accessToken": token}}), encoding="utf-8"
    )


@pytest.fixture
def two_account_user_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    _write_account_home(tmp_path, ".claude", "uuid-main", "token-main")
    _write_account_home(tmp_path, ".claude-profiles/editor", "uuid-editor", "token-editor")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("LLM_SETTINGS_PROFILES_ROOT", raising=False)
    monkeypatch.delenv("CLAUDE_SESSION_INGRESS_TOKEN_FILE", raising=False)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_ACCOUNT_UUID", raising=False)
    return tmp_path


def test_should_read_the_home_signed_in_as_the_session_account_when_no_config_dir_is_set(
    two_account_user_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_CODE_ACCOUNT_UUID", "uuid-editor")

    assert usage_pace._read_session_ingress_bearer() == "token-editor"


def test_should_read_the_default_home_when_the_session_account_is_signed_in_there(
    two_account_user_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_CODE_ACCOUNT_UUID", "uuid-main")

    assert usage_pace._read_session_ingress_bearer() == "token-main"


def test_should_read_the_default_home_when_the_session_names_no_account(
    two_account_user_home: Path,
) -> None:
    assert usage_pace._read_session_ingress_bearer() == "token-main"


def test_should_be_unreadable_when_no_home_is_signed_in_as_the_session_account(
    two_account_user_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_CODE_ACCOUNT_UUID", "uuid-of-no-home")

    with pytest.raises(usage_pace.UsageUnreadable):
        usage_pace._read_session_ingress_bearer()


def _publish_editor_reading(
    two_account_user_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    read_at: datetime,
    weekly_resets_at: datetime | None = None,
    account_folder_name: str = ".claude-profiles/editor",
    account_uuid: str = "uuid-editor",
) -> None:
    readings_folder = two_account_user_home / "readings"
    readings_folder.mkdir()
    all_editor_meters = {
        "session_percent_left": None,
        "session_resets_at": None,
        "weekly_percent_left": 65.0,
        "weekly_resets_at": _utc_text(weekly_resets_at or read_at + timedelta(days=3)),
    }
    (readings_folder / "meters-EDITOR.json").write_text(
        json.dumps(
            {
                "read_at": _utc_text(read_at),
                "accounts": [{"name": "editor", "meters": all_editor_meters}],
            }
        ),
        encoding="utf-8",
    )
    (two_account_user_home / account_folder_name / ".credentials.json").write_text(
        json.dumps({"claudeAiOauth": {"accessToken": ""}}), encoding="utf-8"
    )
    monkeypatch.setenv("CLAUDE_USAGE_READINGS_DIR", str(readings_folder))
    monkeypatch.setenv("CLAUDE_CODE_ACCOUNT_UUID", account_uuid)


def _utc_text(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def test_should_read_the_published_reading_of_the_session_account_when_its_home_holds_no_token(
    two_account_user_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    read_at = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=5)
    _publish_editor_reading(two_account_user_home, monkeypatch, read_at)

    assert usage_pace.fetch_usage_payload() == {
        "five_hour": None,
        "seven_day": {"utilization": 35.0, "resets_at": _utc_text(read_at + timedelta(days=3))},
    }


def test_should_be_unreadable_when_the_published_reading_of_the_session_account_is_stale(
    two_account_user_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _publish_editor_reading(two_account_user_home, monkeypatch, datetime.now(timezone.utc) - timedelta(hours=2))

    with pytest.raises(usage_pace.UsageUnreadable):
        usage_pace.fetch_usage_payload()


def test_should_keep_the_named_config_dir_over_the_session_account(
    two_account_user_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_CODE_ACCOUNT_UUID", "uuid-editor")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(two_account_user_home / ".claude"))

    assert usage_pace._read_session_ingress_bearer() == "token-main"


def test_should_read_a_legacy_home_signed_in_as_the_session_account(
    two_account_user_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_account_home(two_account_user_home, ".claude-legacy", "uuid-legacy", "token-legacy")
    monkeypatch.setenv("CLAUDE_CODE_ACCOUNT_UUID", "uuid-legacy")

    assert usage_pace._read_session_ingress_bearer() == "token-legacy"


def test_should_read_a_profile_home_under_the_profiles_root_the_environment_names(
    two_account_user_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_account_home(two_account_user_home, "elsewhere/writer", "uuid-writer", "token-writer")
    monkeypatch.setenv("LLM_SETTINGS_PROFILES_ROOT", str(two_account_user_home / "elsewhere"))
    monkeypatch.setenv("CLAUDE_CODE_ACCOUNT_UUID", "uuid-writer")

    assert usage_pace._read_session_ingress_bearer() == "token-writer"


def test_should_not_read_a_profile_reading_for_a_legacy_home_of_the_same_short_name(
    two_account_user_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_account_home(two_account_user_home, ".claude-editor", "uuid-legacy-editor", "token-legacy-editor")
    _publish_editor_reading(
        two_account_user_home,
        monkeypatch,
        datetime.now(timezone.utc) - timedelta(minutes=5),
        account_folder_name=".claude-editor",
        account_uuid="uuid-legacy-editor",
    )

    with pytest.raises(usage_pace.UsageUnreadable):
        usage_pace.fetch_usage_payload()


def test_should_start_a_published_window_over_once_its_reset_has_passed(
    two_account_user_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    passed_reset = now - timedelta(minutes=5)
    _publish_editor_reading(two_account_user_home, monkeypatch, now - timedelta(minutes=10), passed_reset)

    seven_day_bucket = usage_pace.fetch_usage_payload()["seven_day"]

    assert seven_day_bucket == {"utilization": 0.0, "resets_at": (passed_reset + timedelta(days=7)).isoformat()}
