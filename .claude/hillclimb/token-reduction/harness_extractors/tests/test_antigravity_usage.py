"""Check the Antigravity CLI extractor's mapping, reconciliation, strictness and command line."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from extract_usage import UsageExtractionRunFatal
from harness_extractors.antigravity_usage import (
    extract_antigravity_usage,
    read_antigravity_stream,
)
from harness_extractors.tests.telemetry_samples import (
    ANTIGRAVITY_STREAM_FIXTURE,
    builder_loads,
    fixture_objects,
    jsonl_text,
    nested_object,
    read_jsonl,
    run_extractor_module,
)

EXPECTED_RECORDS = [
    {
        "message_id": "step-1",
        "model": "claude-sonnet-5-5-low",
        "input_tokens": 38839,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 0,
        "output_tokens": 112,
    },
    {
        "message_id": "step-3",
        "model": "claude-sonnet-5-5-low",
        "input_tokens": 439,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 38543,
        "output_tokens": 4,
    },
]
EXPECTED_SUMMARY = {
    "harness": "antigravity-cli",
    "output_tokens_final": True,
    "cache_write_reported": False,
    "request_count": 2,
    "models": ["claude-sonnet-5-5-low"],
    "reasoning_efforts": [],
    "reconciled_against": ["result.usage"],
    "stopped_before_result": False,
    "totals": {
        "input_tokens": 39278,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 38543,
        "output_tokens": 116,
    },
}
FIRST_USAGE_LINE_INDEX = 2
SECOND_USAGE_LINE_INDEX = 6
RESULT_LINE_INDEX = 7


def _stream_lines() -> list[dict[str, object]]:
    return fixture_objects(ANTIGRAVITY_STREAM_FIXTURE)


def _extract(all_lines: list[dict[str, object]]) -> object:
    return extract_antigravity_usage(jsonl_text(all_lines))


def _step_usage(all_lines: list[dict[str, object]], line_index: int) -> dict[str, object]:
    return nested_object(all_lines[line_index], "step_update", "usage")


def _result_usage(all_lines: list[dict[str, object]]) -> dict[str, object]:
    return nested_object(all_lines[RESULT_LINE_INDEX], "result", "usage")


def test_fixture_command_writes_the_expected_records_and_summary(
    tmp_path: Path,
) -> None:
    records_path = tmp_path / "records.jsonl"
    summary_path = tmp_path / "summary.json"
    completed = run_extractor_module(
        "antigravity_usage",
        str(ANTIGRAVITY_STREAM_FIXTURE),
        "--output",
        str(records_path),
        "--summary",
        str(summary_path),
    )
    assert completed.returncode == 0, completed.stderr
    assert read_jsonl(records_path) == EXPECTED_RECORDS
    assert read_jsonl(summary_path) == [EXPECTED_SUMMARY]
    assert builder_loads(tmp_path / "root", records_path, "antigravity-cli", "claude-sonnet-5-5-low")


@pytest.mark.parametrize(
    "field_name",
    ["input_tokens", "output_tokens", "thinking_tokens", "cache_read_tokens"],
)
def test_a_result_total_that_differs_from_the_sum_fails(field_name: str) -> None:
    all_lines = _stream_lines()
    result_usage = _result_usage(all_lines)
    result_usage[field_name] = int(str(result_usage[field_name])) + 1
    if field_name in ("input_tokens", "output_tokens"):
        result_usage["total_tokens"] = int(str(result_usage["total_tokens"])) + 1
    with pytest.raises(UsageExtractionRunFatal, match=f"result.usage: {field_name} is"):
        _extract(all_lines)


def test_a_dropped_step_fails_the_result_reconciliation() -> None:
    all_lines = _stream_lines()
    del all_lines[FIRST_USAGE_LINE_INDEX]
    with pytest.raises(
        UsageExtractionRunFatal,
        match="result.usage: input_tokens is 39278",
    ):
        _extract(all_lines)


def test_a_repeated_step_index_keeps_the_last_snapshot_at_the_first_position() -> None:
    all_lines = _stream_lines()
    early_snapshot = {
        "event": "step_update",
        "step_update": {
            "conversation_id": "conversation-fixture-1",
            "step_index": 1,
            "state": "ACTIVE",
            "step_type": "agent_response",
            "usage": {
                "input_tokens": 38839,
                "output_tokens": 1,
                "thinking_tokens": 0,
                "cache_read_tokens": 0,
                "total_tokens": 38840,
            },
        },
    }
    all_lines.insert(FIRST_USAGE_LINE_INDEX, early_snapshot)
    extraction = _extract(all_lines)
    assert [each_record.message_id for each_record in extraction.all_records] == [
        "step-1",
        "step-3",
    ]
    assert extraction.all_records[0].generated_tokens == 112


def test_a_stream_without_a_result_event_fails() -> None:
    with pytest.raises(UsageExtractionRunFatal, match="stream has no result event"):
        _extract(_stream_lines()[:RESULT_LINE_INDEX])


def test_a_stream_without_step_usage_fails() -> None:
    all_lines = [
        each_line for each_line in _stream_lines() if "usage" not in nested_object(each_line, str(each_line["event"]))
    ]
    with pytest.raises(UsageExtractionRunFatal, match="stream has no step_update usage"):
        _extract(all_lines)


def test_a_second_init_event_fails() -> None:
    all_lines = _stream_lines()
    all_lines.insert(1, all_lines[0])
    with pytest.raises(UsageExtractionRunFatal, match="line 2: a second init event"):
        _extract(all_lines)


def test_a_second_result_event_fails() -> None:
    all_lines = _stream_lines()
    all_lines.append(all_lines[RESULT_LINE_INDEX])
    with pytest.raises(UsageExtractionRunFatal, match="line 9: a second result event"):
        _extract(all_lines)


def test_step_usage_before_the_init_event_fails() -> None:
    all_lines = _stream_lines()
    all_lines.append(all_lines.pop(0))
    with pytest.raises(
        UsageExtractionRunFatal,
        match="line 2: step usage arrives before the init event",
    ):
        _extract(all_lines)


@pytest.mark.parametrize("line_index", [0, FIRST_USAGE_LINE_INDEX, RESULT_LINE_INDEX])
def test_a_second_conversation_id_fails(line_index: int) -> None:
    all_lines = _stream_lines()
    holder = (
        all_lines[0] if line_index == 0 else nested_object(all_lines[line_index], str(all_lines[line_index]["event"]))
    )
    holder["conversation_id"] = "conversation-fixture-2"
    if line_index == 0:
        all_lines[0], all_lines[1] = all_lines[1], all_lines[0]
    with pytest.raises(UsageExtractionRunFatal, match="conversation_id differs from an earlier event"):
        _extract(all_lines)


@pytest.mark.parametrize(
    ("field_name", "count", "message"),
    [
        ("thinking_tokens", 113, "thinking_tokens exceed output_tokens"),
        ("total_tokens", 38952, "total_tokens is not input_tokens plus output_tokens"),
    ],
)
def test_step_counts_that_break_the_arithmetic_fail(field_name: str, count: int, message: str) -> None:
    all_lines = _stream_lines()
    _step_usage(all_lines, FIRST_USAGE_LINE_INDEX)[field_name] = count
    with pytest.raises(UsageExtractionRunFatal, match=f"line 3: step_update.usage {message}"):
        _extract(all_lines)


@pytest.mark.parametrize("drift_key", ["cache_creation_tokens", "cache_write_tokens", "tool_use_tokens"])
def test_an_unknown_usage_key_is_telemetry_drift(drift_key: str) -> None:
    all_lines = _stream_lines()
    _step_usage(all_lines, SECOND_USAGE_LINE_INDEX)[drift_key] = 0
    with pytest.raises(
        UsageExtractionRunFatal,
        match=f"line 7: step_update.usage holds unknown keys \\['{drift_key}'\\]",
    ):
        _extract(all_lines)


@pytest.mark.parametrize(
    "field_name",
    [
        "input_tokens",
        "output_tokens",
        "thinking_tokens",
        "cache_read_tokens",
        "total_tokens",
    ],
)
def test_a_missing_count_fails(field_name: str) -> None:
    all_lines = _stream_lines()
    del _result_usage(all_lines)[field_name]
    with pytest.raises(UsageExtractionRunFatal, match=f"line 8: result.usage.{field_name} is missing"):
        _extract(all_lines)


@pytest.mark.parametrize("step_index", [-1, True, "1", None])
def test_a_bad_step_index_fails(step_index: object) -> None:
    all_lines = _stream_lines()
    nested_object(all_lines[FIRST_USAGE_LINE_INDEX], "step_update")["step_index"] = step_index
    with pytest.raises(
        UsageExtractionRunFatal,
        match="line 3: step_update.step_index must be a nonnegative integer",
    ):
        _extract(all_lines)


@pytest.mark.parametrize("model", ["..", "a" * 129, "claude sonnet", ""])
def test_an_init_model_outside_the_shared_grammar_fails(model: str) -> None:
    all_lines = _stream_lines()
    nested_object(all_lines[0], "init")["model"] = model
    with pytest.raises(UsageExtractionRunFatal, match="line 1: init.model must"):
        _extract(all_lines)


def test_a_non_object_event_body_fails() -> None:
    all_lines = _stream_lines()
    all_lines[RESULT_LINE_INDEX]["result"] = "done"
    with pytest.raises(UsageExtractionRunFatal, match="line 8: result must be an object"):
        _extract(all_lines)


def test_crlf_lines_decode_and_non_object_lines_fail() -> None:
    lf_text = ANTIGRAVITY_STREAM_FIXTURE.read_text(encoding="utf-8")
    crlf_records = extract_antigravity_usage(lf_text.replace("\n", "\r\n")).all_records
    assert crlf_records == extract_antigravity_usage(lf_text).all_records
    with pytest.raises(UsageExtractionRunFatal, match="line 1: telemetry line must be an object"):
        extract_antigravity_usage("[1, 2]\n" + lf_text)


def test_command_exits_one_and_writes_nothing_without_a_result(tmp_path: Path) -> None:
    stream_path = tmp_path / "stream.jsonl"
    stream_path.write_bytes(jsonl_text(_stream_lines()[:RESULT_LINE_INDEX]).encode("utf-8"))
    records_path = tmp_path / "records.jsonl"
    summary_path = tmp_path / "summary.json"
    completed = run_extractor_module(
        "antigravity_usage",
        str(stream_path),
        "--output",
        str(records_path),
        "--summary",
        str(summary_path),
    )
    assert completed.returncode == 1
    assert "stream has no result event" in completed.stderr
    assert not records_path.exists()
    assert not summary_path.exists()


def test_command_refuses_one_path_for_both_outputs(tmp_path: Path) -> None:
    shared_path = tmp_path / "out.jsonl"
    completed = run_extractor_module(
        "antigravity_usage",
        str(ANTIGRAVITY_STREAM_FIXTURE),
        "--output",
        str(shared_path),
        "--summary",
        str(shared_path),
    )
    assert completed.returncode == 1
    assert "are the same file" in completed.stderr
    assert not shared_path.exists()


def test_fixture_holds_no_session_data() -> None:
    fixture_text = ANTIGRAVITY_STREAM_FIXTURE.read_text(encoding="utf-8")
    for each_marker in ("@", "\\\\", "/Users/", "/home/", "C:", "account", "email"):
        assert each_marker not in fixture_text


def _stopped_stream_bytes() -> bytes:
    cut_line = '{"event": "step_update", "step_update": {"text_delta": "\u00e9t\u00e9'.encode("utf-8")
    return jsonl_text(_stream_lines()[:RESULT_LINE_INDEX]).encode("utf-8") + cut_line[:-1]


def _run_on_stopped_stream(tmp_path: Path, *all_flags: str) -> tuple[subprocess.CompletedProcess[str], Path, Path]:
    stream_path = tmp_path / "stopped.jsonl"
    stream_path.write_bytes(_stopped_stream_bytes())
    records_path = tmp_path / "records.jsonl"
    summary_path = tmp_path / "summary.json"
    completed = run_extractor_module(
        "antigravity_usage", str(stream_path), "--output", str(records_path), "--summary", str(summary_path), *all_flags
    )
    return completed, records_path, summary_path


def test_a_stopped_stream_without_a_result_counts_its_finished_steps_and_is_marked_stopped() -> None:
    extraction = extract_antigravity_usage(jsonl_text(_stream_lines()[:RESULT_LINE_INDEX]), was_stopped=True)
    summary = json.loads(extraction.summary_line())
    assert summary == {
        **EXPECTED_SUMMARY,
        "reconciled_against": [],
        "stopped_before_result": True,
    }
    assert extraction.is_stopped_before_session_total


def test_a_stopped_stream_that_holds_its_result_still_reconciles() -> None:
    all_lines = _stream_lines()
    assert json.loads(extract_antigravity_usage(jsonl_text(all_lines), was_stopped=True).summary_line()) == EXPECTED_SUMMARY
    result_usage = _result_usage(all_lines)
    result_usage["cache_read_tokens"] = int(str(result_usage["cache_read_tokens"])) + 1
    with pytest.raises(UsageExtractionRunFatal, match="result.usage: cache_read_tokens is"):
        extract_antigravity_usage(jsonl_text(all_lines), was_stopped=True)


def test_a_stopped_stream_drops_only_its_cut_last_line() -> None:
    stopped_text = jsonl_text(_stream_lines()[:SECOND_USAGE_LINE_INDEX]) + '{"event": "step_upd'
    extraction = extract_antigravity_usage(stopped_text, was_stopped=True)
    assert [each_record.message_id for each_record in extraction.all_records] == ["step-1"]
    with pytest.raises(UsageExtractionRunFatal, match="malformed JSON"):
        extract_antigravity_usage(stopped_text)


def test_a_stopped_stream_without_step_usage_still_fails() -> None:
    with pytest.raises(UsageExtractionRunFatal, match="stream has no step_update usage"):
        extract_antigravity_usage(jsonl_text(_stream_lines()[:FIRST_USAGE_LINE_INDEX]), was_stopped=True)


def test_reading_a_stopped_stream_drops_a_line_cut_inside_a_character(tmp_path: Path) -> None:
    stream_path = tmp_path / "stopped.jsonl"
    stream_path.write_bytes(_stopped_stream_bytes())
    assert read_antigravity_stream(stream_path, True) == jsonl_text(_stream_lines()[:RESULT_LINE_INDEX])
    with pytest.raises(UsageExtractionRunFatal, match="cannot read"):
        read_antigravity_stream(stream_path, False)


def test_command_with_stopped_writes_the_finished_steps_of_a_cut_stream(tmp_path: Path) -> None:
    completed, records_path, summary_path = _run_on_stopped_stream(tmp_path, "--stopped")
    assert completed.returncode == 0, completed.stderr
    assert read_jsonl(records_path) == EXPECTED_RECORDS
    assert read_jsonl(summary_path) == [{**EXPECTED_SUMMARY, "reconciled_against": [], "stopped_before_result": True}]
    assert builder_loads(tmp_path / "root", records_path, "antigravity-cli", "claude-sonnet-5-5-low")


def test_command_without_stopped_refuses_a_cut_stream(tmp_path: Path) -> None:
    completed, records_path, summary_path = _run_on_stopped_stream(tmp_path)
    assert completed.returncode == 1
    assert not records_path.exists()
    assert not summary_path.exists()
