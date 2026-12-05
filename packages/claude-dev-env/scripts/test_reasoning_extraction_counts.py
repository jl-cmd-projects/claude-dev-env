"""Tests for the reasoning-extraction flag counter."""

from __future__ import annotations

import datetime
import json
from pathlib import Path

import pytest

import reasoning_extraction_counts

CHANGED_AT = datetime.datetime(2026, 12, 8, tzinfo=datetime.timezone.utc)
FABLE_MODEL = "claude-fable-5-2"
OTHER_MODEL = "claude-sonnet-5-5"
FLAG_TEXT = "API Error: safeguards flagged this message [reasoning_extraction]"


def _assistant_record(
    timestamp: str, model: str, text: str = "", record_id: str = ""
) -> dict[str, object]:
    all_fields: dict[str, object] = {
        "type": "assistant",
        "timestamp": timestamp,
        "message": {"model": model, "content": [{"type": "text", "text": text}]},
    }
    if record_id:
        all_fields["uuid"] = record_id
    return all_fields


def _flag_record(timestamp: str, record_id: str = "") -> dict[str, object]:
    return _assistant_record(timestamp, "<synthetic>", FLAG_TEXT, record_id)


def _tool_result_record(timestamp: str) -> dict[str, object]:
    return {
        "type": "user",
        "timestamp": timestamp,
        "message": {
            "content": [{"type": "tool_result", "tool_use_id": "t", "content": FLAG_TEXT}]
        },
    }


def _write_session(
    projects_directory: Path, name: str, all_records: list[dict[str, object]]
) -> Path:
    project_directory = projects_directory / "project"
    project_directory.mkdir(parents=True, exist_ok=True)
    transcript_path = project_directory / f"{name}.jsonl"
    transcript_text = "\n".join(json.dumps(each_record) for each_record in all_records)
    transcript_path.write_text(transcript_text + "\n", encoding="utf-8")
    return transcript_path


def test_should_count_flags_in_the_window_before_and_after_the_change() -> None:
    all_flag_times = [
        datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc),
        datetime.datetime(2026, 12, 7, 23, tzinfo=datetime.timezone.utc),
        datetime.datetime(2026, 12, 8, tzinfo=datetime.timezone.utc),
        datetime.datetime(2026, 12, 20, tzinfo=datetime.timezone.utc),
        datetime.datetime(2026, 11, 20, tzinfo=datetime.timezone.utc),
    ]
    assert reasoning_extraction_counts.count_in_windows(all_flag_times, CHANGED_AT, 7) == (2, 1)


def test_should_count_a_flag_that_follows_a_turn_of_the_chosen_model(tmp_path: Path) -> None:
    transcript_path = _write_session(
        tmp_path,
        "session-a",
        [
            _assistant_record("2026-12-01T10:00:00.000Z", FABLE_MODEL),
            _flag_record("2026-12-01T10:05:00.000Z"),
        ],
    )
    with transcript_path.open("a", encoding="utf-8") as transcript_file:
        transcript_file.write("{not json reasoning_extraction\n")
    session = reasoning_extraction_counts.read_session(transcript_path, "fable")
    assert session.session_name == "session-a"
    assert len(session.all_model_times) == 1
    assert len(session.all_flag_times) == 1


def test_should_not_count_a_flag_that_follows_a_turn_of_another_model(tmp_path: Path) -> None:
    transcript_path = _write_session(
        tmp_path,
        "session-b",
        [
            _assistant_record("2026-12-01T10:00:00Z", FABLE_MODEL),
            _assistant_record("2026-12-01T11:00:00Z", OTHER_MODEL),
            _flag_record("2026-12-01T11:05:00Z"),
        ],
    )
    session = reasoning_extraction_counts.read_session(transcript_path, "fable")
    assert session.all_flag_times == []


def test_should_not_count_a_tool_result_that_only_quotes_the_flag(tmp_path: Path) -> None:
    transcript_path = _write_session(
        tmp_path,
        "session-c",
        [
            _assistant_record("2026-12-01T10:00:00Z", FABLE_MODEL),
            _tool_result_record("2026-12-01T10:01:00Z"),
        ],
    )
    assert FLAG_TEXT in transcript_path.read_text(encoding="utf-8")
    session = reasoning_extraction_counts.read_session(transcript_path, "fable")
    assert session.all_flag_times == []


def test_should_not_count_a_model_reply_that_names_the_flag(tmp_path: Path) -> None:
    transcript_path = _write_session(
        tmp_path,
        "session-d",
        [
            _assistant_record("2026-12-01T10:00:00Z", FABLE_MODEL),
            _assistant_record("2026-12-01T10:01:00Z", FABLE_MODEL, "the counter reads reasoning_extraction"),
        ],
    )
    session = reasoning_extraction_counts.read_session(transcript_path, "fable")
    assert session.all_flag_times == []


def test_should_count_a_flagged_session_as_active_when_its_turn_is_older(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write_session(
        tmp_path,
        "older-turn",
        [
            _assistant_record("2026-11-20T10:00:00Z", FABLE_MODEL),
            _flag_record("2026-12-02T10:00:00Z"),
        ],
    )
    reasoning_extraction_counts.run(["--changed-at", "2026-12-08", "--projects-dir", str(tmp_path)])
    assert "1 flagged of 1 fable sessions" in capsys.readouterr().out


def test_should_count_a_flag_that_comes_before_any_named_turn(tmp_path: Path) -> None:
    transcript_path = _write_session(
        tmp_path,
        "starts-flagged",
        [
            _flag_record("2026-12-03T09:00:00Z"),
            _assistant_record("2026-12-03T09:05:00Z", FABLE_MODEL),
        ],
    )
    session = reasoning_extraction_counts.read_session(transcript_path, "fable")
    assert len(session.all_flag_times) == 1


def test_should_count_a_turn_that_two_transcripts_share_once(tmp_path: Path) -> None:
    all_records = [
        _assistant_record("2026-12-01T10:00:00Z", FABLE_MODEL, record_id="turn-1"),
        _flag_record("2026-12-01T10:05:00Z", record_id="flag-1"),
    ]
    first_path = _write_session(tmp_path, "original", all_records)
    second_path = _write_session(tmp_path, "resumed", all_records)
    all_seen_record_ids: set[str] = set()
    reasoning_extraction_counts.read_session(first_path, "fable", all_seen_record_ids)
    second_session = reasoning_extraction_counts.read_session(
        second_path, "fable", all_seen_record_ids
    )
    assert second_session.all_model_times == []


@pytest.mark.parametrize("changed_at_text", ["9999-12-30", "0001-01-03"])
def test_should_refuse_windows_that_leave_the_representable_dates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], changed_at_text: str
) -> None:
    exit_code = reasoning_extraction_counts.run(
        ["--changed-at", changed_at_text, "--days", "7", "--projects-dir", str(tmp_path)]
    )
    assert exit_code == 2
    assert "runs outside the dates" in capsys.readouterr().err


def test_should_count_a_flag_record_that_two_transcripts_share_once(tmp_path: Path) -> None:
    all_records = [
        _assistant_record("2026-12-01T10:00:00Z", FABLE_MODEL),
        _flag_record("2026-12-01T10:05:00Z", record_id="flag-1"),
    ]
    first_path = _write_session(tmp_path, "original", all_records)
    second_path = _write_session(tmp_path, "resumed", all_records)
    all_seen_record_ids: set[str] = set()
    first_session = reasoning_extraction_counts.read_session(first_path, "fable", all_seen_record_ids)
    second_session = reasoning_extraction_counts.read_session(
        second_path, "fable", all_seen_record_ids
    )
    assert len(first_session.all_flag_times) == 1
    assert second_session.all_flag_times == []


def test_should_report_per_session_and_total_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write_session(
        tmp_path,
        "flagged-fable",
        [
            _assistant_record("2026-12-02T09:00:00Z", FABLE_MODEL),
            _flag_record("2026-12-03T09:00:00Z"),
            _flag_record("2026-12-04T09:00:00Z"),
            _flag_record("2026-12-09T09:00:00Z"),
        ],
    )
    _write_session(tmp_path, "clean-fable", [_assistant_record("2026-12-02T09:00:00Z", FABLE_MODEL)])
    _write_session(tmp_path, "old-fable", [_assistant_record("2025-01-02T09:00:00Z", FABLE_MODEL)])
    _write_session(
        tmp_path,
        "flagged-other",
        [_assistant_record("2026-12-02T09:00:00Z", OTHER_MODEL), _flag_record("2026-12-03T09:00:00Z")],
    )
    exit_code = reasoning_extraction_counts.run(
        ["--changed-at", "2026-12-08", "--projects-dir", str(tmp_path)]
    )
    printed_text = capsys.readouterr().out
    assert exit_code == 0
    assert "     2      1  flagged-fable" in printed_text
    assert "flagged-other" not in printed_text
    assert (
        "sessions active in the windows: 1 flagged of 2 fable sessions; flags 2 before, 1 after"
        in printed_text
    )


def test_should_ignore_a_transcript_nested_below_a_session_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    nested_directory = tmp_path / "project" / "session-id" / "subagents"
    nested_directory.mkdir(parents=True)
    (nested_directory / "agent-1.jsonl").write_text(
        json.dumps(_assistant_record("2026-12-02T09:00:00Z", FABLE_MODEL)) + "\n", encoding="utf-8"
    )
    reasoning_extraction_counts.run(["--changed-at", "2026-12-08", "--projects-dir", str(tmp_path)])
    assert "of 0 fable sessions" in capsys.readouterr().out


def test_should_skip_and_name_an_unreadable_transcript(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write_session(tmp_path, "good", [_assistant_record("2026-12-02T09:00:00Z", FABLE_MODEL)])
    (tmp_path / "project" / "broken.jsonl").mkdir()
    exit_code = reasoning_extraction_counts.run(
        ["--changed-at", "2026-12-08", "--projects-dir", str(tmp_path)]
    )
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "skipped unreadable transcript" in captured.err
    assert "of 1 fable sessions" in captured.out


def test_should_read_a_change_time_with_an_offset(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write_session(
        tmp_path,
        "edge",
        [
            _assistant_record("2026-12-08T01:00:00Z", FABLE_MODEL),
            _flag_record("2026-12-08T02:00:00Z"),
        ],
    )
    reasoning_extraction_counts.run(
        ["--changed-at", "2026-12-08T03:00:00+02:00", "--projects-dir", str(tmp_path)]
    )
    assert "flags 0 before, 1 after" in capsys.readouterr().out


@pytest.mark.parametrize("days_text", ["0", "-3", "week", "3651", "1000000000"])
def test_should_refuse_a_window_length_outside_the_range(tmp_path: Path, days_text: str) -> None:
    with pytest.raises(SystemExit) as refusal:
        reasoning_extraction_counts.run(
            ["--changed-at", "2026-12-08", "--days", days_text, "--projects-dir", str(tmp_path)]
        )
    assert refusal.value.code == 2


def test_should_refuse_a_malformed_change_date(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = reasoning_extraction_counts.run(
        ["--changed-at", "8 December", "--projects-dir", str(tmp_path)]
    )
    assert exit_code == 2
    assert "YYYY-MM-DD" in capsys.readouterr().err


def test_should_refuse_a_missing_projects_directory(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = reasoning_extraction_counts.run(
        ["--changed-at", "2026-12-08", "--projects-dir", str(tmp_path / "absent")]
    )
    assert exit_code == 2
    assert "no projects directory" in capsys.readouterr().err
