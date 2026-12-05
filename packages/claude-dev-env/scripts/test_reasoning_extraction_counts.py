"""Tests for the reasoning-extraction flag counter."""

from __future__ import annotations

import datetime
import json
from pathlib import Path

import pytest

import reasoning_extraction_counts

CHANGED_AT = datetime.datetime(2026, 12, 8, tzinfo=datetime.UTC)
FABLE_MODEL = "claude-fable-5-2"
OTHER_MODEL = "claude-sonnet-5-5"


def _assistant_record(timestamp: str, model: str) -> dict[str, object]:
    return {"type": "assistant", "timestamp": timestamp, "message": {"model": model}}


def _flag_record(timestamp: str) -> dict[str, object]:
    return {
        "type": "assistant",
        "timestamp": timestamp,
        "message": {
            "model": "<synthetic>",
            "content": [
                {
                    "type": "text",
                    "text": "API Error: safeguards flagged this message [reasoning_extraction]",
                }
            ],
        },
    }


def _write_session(
    directory: Path, name: str, all_records: list[dict[str, object]]
) -> None:
    transcript_text = "\n".join(json.dumps(each_record) for each_record in all_records)
    (directory / f"{name}.jsonl").write_text(transcript_text + "\n", encoding="utf-8")


def test_should_count_flags_in_the_window_before_and_after_the_change() -> None:
    all_flag_times = [
        datetime.datetime(2026, 12, 1, tzinfo=datetime.UTC),
        datetime.datetime(2026, 12, 7, 23, tzinfo=datetime.UTC),
        datetime.datetime(2026, 12, 8, tzinfo=datetime.UTC),
        datetime.datetime(2026, 12, 20, tzinfo=datetime.UTC),
        datetime.datetime(2026, 11, 20, tzinfo=datetime.UTC),
    ]
    assert reasoning_extraction_counts.count_in_windows(
        all_flag_times, CHANGED_AT, 7
    ) == (2, 1)


def test_should_read_a_session_that_ran_the_model_and_hit_a_flag(tmp_path: Path) -> None:
    _write_session(
        tmp_path,
        "session-a",
        [
            _assistant_record("2026-12-01T10:00:00.000Z", FABLE_MODEL),
            _flag_record("2026-12-01T10:05:00.000Z"),
        ],
    )
    with (tmp_path / "session-a.jsonl").open("a", encoding="utf-8") as transcript_file:
        transcript_file.write("{not json reasoning_extraction\n")
    session = reasoning_extraction_counts.read_session(tmp_path / "session-a.jsonl", "fable")
    assert session.session_name == "session-a"
    assert session.did_run_model is True
    assert len(session.all_flag_times) == 1


def test_should_not_count_a_session_that_never_ran_the_model(tmp_path: Path) -> None:
    _write_session(
        tmp_path, "session-b", [_assistant_record("2026-12-01T10:00:00Z", OTHER_MODEL)]
    )
    session = reasoning_extraction_counts.read_session(
        tmp_path / "session-b.jsonl", "fable"
    )
    assert session.did_run_model is False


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
    _write_session(
        tmp_path,
        "clean-fable",
        [_assistant_record("2026-12-02T09:00:00Z", FABLE_MODEL)],
    )
    _write_session(
        tmp_path,
        "flagged-other",
        [
            _assistant_record("2026-12-02T09:00:00Z", OTHER_MODEL),
            _flag_record("2026-12-03T09:00:00Z"),
        ],
    )
    exit_code = reasoning_extraction_counts.run(
        ["--changed-at", "2026-12-08", "--projects-dir", str(tmp_path)]
    )
    printed_text = capsys.readouterr().out
    assert exit_code == 0
    assert "     2      1  flagged-fable" in printed_text
    assert "flagged-other" not in printed_text
    assert (
        "sessions with a flag: 1 of 2 fable sessions; flags 2 before, 1 after" in printed_text
    )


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
