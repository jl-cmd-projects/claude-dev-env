"""Check the Codex CLI extractor's mapping, reconciliation, strictness and command line."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from extract_usage import UsageExtractionRunFatal
from token_table_support.config.constants import MAXIMUM_TOKEN_COUNT

from harness_extractors.codex_usage import extract_codex_usage
from harness_extractors.tests.telemetry_samples import (
    CODEX_EXEC_FIXTURE,
    CODEX_ROLLOUT_FIXTURE,
    builder_loads,
    fixture_objects,
    jsonl_text,
    nested_object,
    payload_of,
    read_jsonl,
    run_extractor_module,
)

EXPECTED_RECORDS = [
    {
        "message_id": "resp_fixture0001",
        "model": "gpt-6.2-sol",
        "input_tokens": 28695,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 7296,
        "output_tokens": 275,
    },
    {
        "message_id": "resp_fixture0002",
        "model": "gpt-6.2-sol",
        "input_tokens": 6980,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 36224,
        "output_tokens": 5,
    },
]
EXPECTED_SUMMARY = {
    "harness": "codex-cli",
    "output_tokens_final": True,
    "cache_write_reported": True,
    "request_count": 2,
    "models": ["gpt-6.2-sol"],
    "reasoning_efforts": ["high"],
    "reconciled_against": [
        "thread_token_usage",
        "token_count.total_token_usage",
        "exec turn.completed usage",
    ],
    "totals": {
        "input_tokens": 35675,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 43520,
        "output_tokens": 280,
    },
}
REQUEST_LINE_INDEXES = (5, 8)
TOKEN_COUNT_LINE_INDEX = 9


def _rollout_lines() -> list[dict[str, object]]:
    return fixture_objects(CODEX_ROLLOUT_FIXTURE)


def _extract(all_lines: list[dict[str, object]], exec_events_text: str | None = None) -> object:
    return extract_codex_usage(jsonl_text(all_lines), exec_events_text)


def _usage_of_request(all_lines: list[dict[str, object]], request_position: int) -> dict[str, object]:
    return nested_object(payload_of(all_lines[REQUEST_LINE_INDEXES[request_position]]), "usage")


def test_fixture_command_writes_the_expected_records_and_summary(
    tmp_path: Path,
) -> None:
    records_path = tmp_path / "records.jsonl"
    summary_path = tmp_path / "summary.json"
    completed = run_extractor_module(
        "codex_usage",
        str(CODEX_ROLLOUT_FIXTURE),
        "--exec-events",
        str(CODEX_EXEC_FIXTURE),
        "--output",
        str(records_path),
        "--summary",
        str(summary_path),
    )
    assert completed.returncode == 0, completed.stderr
    assert read_jsonl(records_path) == EXPECTED_RECORDS
    assert read_jsonl(summary_path) == [EXPECTED_SUMMARY]
    assert builder_loads(tmp_path / "root", records_path, "codex-cli", "gpt-6.2-sol")


def test_records_sum_to_the_session_total_in_contract_terms() -> None:
    extraction = extract_codex_usage(CODEX_ROLLOUT_FIXTURE.read_text(encoding="utf-8"))
    session_total = nested_object(
        payload_of(_rollout_lines()[TOKEN_COUNT_LINE_INDEX]),
        "info",
        "total_token_usage",
    )
    all_records = extraction.all_records
    assert (
        sum(
            each_record.uncached_input_tokens + each_record.cache_read_tokens + each_record.cache_write_tokens
            for each_record in all_records
        )
        == (session_total["input_tokens"])
    )
    assert sum(each_record.cache_read_tokens for each_record in all_records) == session_total["cached_input_tokens"]
    assert sum(each_record.generated_tokens for each_record in all_records) == session_total["output_tokens"]
    assert extraction.all_reconciliation_sources == (
        "thread_token_usage",
        "token_count.total_token_usage",
    )


def test_a_dropped_request_line_fails_the_running_thread_total() -> None:
    all_lines = _rollout_lines()
    del all_lines[REQUEST_LINE_INDEXES[0]]
    with pytest.raises(UsageExtractionRunFatal, match="line 8: thread_token_usage: cached_input_tokens is 43520"):
        _extract(all_lines)


def test_a_token_count_total_that_differs_from_the_sum_fails() -> None:
    all_lines = _rollout_lines()
    nested_object(payload_of(all_lines[TOKEN_COUNT_LINE_INDEX]), "info", "total_token_usage")["output_tokens"] = 281
    nested_object(payload_of(all_lines[TOKEN_COUNT_LINE_INDEX]), "info", "total_token_usage")["total_tokens"] = 79476
    with pytest.raises(
        UsageExtractionRunFatal,
        match="token_count.total_token_usage: output_tokens is 281",
    ):
        _extract(all_lines)


def test_an_exec_turn_total_that_differs_from_the_sum_fails() -> None:
    all_events = fixture_objects(CODEX_EXEC_FIXTURE)
    nested_object(all_events[-1], "usage")["cached_input_tokens"] = 1
    with pytest.raises(
        UsageExtractionRunFatal,
        match="exec turn.completed usage: cached_input_tokens is 1",
    ):
        _extract(_rollout_lines(), jsonl_text(all_events))


def test_exec_turn_totals_sum_across_turns() -> None:
    all_events = fixture_objects(CODEX_EXEC_FIXTURE)
    first_turn = {
        "type": "turn.completed",
        "usage": dict(_usage_of_request(_rollout_lines(), 0)),
    }
    del nested_object(first_turn, "usage")["total_tokens"]
    second_turn = {
        "type": "turn.completed",
        "usage": dict(_usage_of_request(_rollout_lines(), 1)),
    }
    del nested_object(second_turn, "usage")["total_tokens"]
    extraction = _extract(_rollout_lines(), jsonl_text([*all_events[:-1], first_turn, second_turn]))
    assert "exec turn.completed usage" in extraction.all_reconciliation_sources


def test_exec_events_without_a_completed_turn_fail() -> None:
    all_events = fixture_objects(CODEX_EXEC_FIXTURE)[:-1]
    with pytest.raises(UsageExtractionRunFatal, match="exec events: no turn.completed event"):
        _extract(_rollout_lines(), jsonl_text(all_events))


def test_a_bad_exec_line_names_the_exec_file() -> None:
    with pytest.raises(UsageExtractionRunFatal, match="exec events: line 1: malformed JSON"):
        _extract(_rollout_lines(), "{not json\n")


@pytest.mark.parametrize(
    ("field_name", "count", "message"),
    [
        (
            "cached_input_tokens",
            36000,
            "cached and cache-write input exceed input_tokens",
        ),
        (
            "reasoning_output_tokens",
            276,
            "reasoning_output_tokens exceed output_tokens",
        ),
        ("total_tokens", 36267, "total_tokens is not input_tokens plus output_tokens"),
    ],
)
def test_request_counts_that_break_the_arithmetic_fail(field_name: str, count: int, message: str) -> None:
    all_lines = _rollout_lines()
    _usage_of_request(all_lines, 0)[field_name] = count
    with pytest.raises(UsageExtractionRunFatal, match=f"line 6: payload.usage {message}"):
        _extract(all_lines)


def test_an_unknown_usage_key_is_telemetry_drift() -> None:
    all_lines = _rollout_lines()
    _usage_of_request(all_lines, 0)["audio_input_tokens"] = 0
    with pytest.raises(
        UsageExtractionRunFatal,
        match=r"line 6: payload.usage holds unknown keys \['audio_input_tokens'\]",
    ):
        _extract(all_lines)


@pytest.mark.parametrize("count", [-1, True, 1.5, "7", MAXIMUM_TOKEN_COUNT + 1])
def test_a_bad_count_fails(count: object) -> None:
    all_lines = _rollout_lines()
    _usage_of_request(all_lines, 1)["output_tokens"] = count
    with pytest.raises(UsageExtractionRunFatal, match="line 9: payload.usage.output_tokens"):
        _extract(all_lines)


def test_a_missing_required_count_fails() -> None:
    all_lines = _rollout_lines()
    del _usage_of_request(all_lines, 1)["reasoning_output_tokens"]
    with pytest.raises(
        UsageExtractionRunFatal,
        match="line 9: payload.usage.reasoning_output_tokens is missing",
    ):
        _extract(all_lines)


def test_rollouts_without_a_cache_write_field_report_none() -> None:
    all_lines = _rollout_lines()
    for each_index in (*REQUEST_LINE_INDEXES, 6, TOKEN_COUNT_LINE_INDEX):
        for each_usage_key in (
            "usage",
            "turn_token_usage",
            "thread_token_usage",
            "info",
        ):
            all_payload_fields = payload_of(all_lines[each_index])
            if each_usage_key not in all_payload_fields:
                continue
            for each_usage in _usage_blocks(all_payload_fields[each_usage_key]):
                each_usage.pop("cache_write_input_tokens", None)
    extraction = _extract(all_lines)
    assert extraction.is_cache_write_reported is False
    assert all(each_record.cache_write_tokens == 0 for each_record in extraction.all_records)


def _usage_blocks(candidate: object) -> list[dict[str, object]]:
    assert isinstance(candidate, dict)
    if "total_token_usage" in candidate:
        return [
            nested_object(candidate, "total_token_usage"),
            nested_object(candidate, "last_token_usage"),
        ]
    return [candidate]


def test_a_rollout_that_reports_cache_write_on_some_requests_only_fails() -> None:
    all_lines = _rollout_lines()
    del _usage_of_request(all_lines, 1)["cache_write_input_tokens"]
    with pytest.raises(
        UsageExtractionRunFatal,
        match="line 9: payload.usage.cache_write_input_tokens is present on some",
    ):
        _extract(all_lines)


def test_a_reported_cache_write_count_maps_to_cache_creation() -> None:
    all_lines = _rollout_lines()
    for each_key in ("usage", "turn_token_usage", "thread_token_usage"):
        nested_object(payload_of(all_lines[REQUEST_LINE_INDEXES[0]]), each_key)["cache_write_input_tokens"] = 100
    for each_key in ("turn_token_usage", "thread_token_usage"):
        nested_object(payload_of(all_lines[REQUEST_LINE_INDEXES[1]]), each_key)["cache_write_input_tokens"] = 100
    for each_key in ("total_token_usage", "last_token_usage"):
        nested_object(payload_of(all_lines[6]), "info", each_key)["cache_write_input_tokens"] = 100
    nested_object(payload_of(all_lines[TOKEN_COUNT_LINE_INDEX]), "info", "total_token_usage")[
        "cache_write_input_tokens"
    ] = 100
    first_record = _extract(all_lines).all_records[0]
    assert (first_record.uncached_input_tokens, first_record.cache_write_tokens) == (
        28595,
        100,
    )


def test_a_repeated_response_id_fails() -> None:
    all_lines = _rollout_lines()
    payload_of(all_lines[REQUEST_LINE_INDEXES[1]])["response_id"] = "resp_fixture0001"
    with pytest.raises(
        UsageExtractionRunFatal,
        match="line 9: payload.response_id resp_fixture0001 repeats",
    ):
        _extract(all_lines)


def test_two_thread_ids_fail() -> None:
    all_lines = _rollout_lines()
    payload_of(all_lines[REQUEST_LINE_INDEXES[1]])["thread_id"] = "thread-fixture-2"
    with pytest.raises(UsageExtractionRunFatal, match="line 9: payload.thread_id differs"):
        _extract(all_lines)


@pytest.mark.parametrize("label", ["..", "a" * 129, "resp x", "resp|x"])
@pytest.mark.parametrize("field_name", ["response_id", "model"])
def test_an_identifier_outside_the_shared_grammar_fails(field_name: str, label: str) -> None:
    all_lines = _rollout_lines()
    payload_of(all_lines[REQUEST_LINE_INDEXES[0]])[field_name] = label
    with pytest.raises(UsageExtractionRunFatal, match=f"line 6: payload.{field_name} must match"):
        _extract(all_lines)


def test_a_request_line_without_a_model_takes_the_turn_context_model() -> None:
    all_lines = _rollout_lines()
    for each_index in REQUEST_LINE_INDEXES:
        del payload_of(all_lines[each_index])["model"]
    payload_of(all_lines[2])["model"] = "gpt-6.1-terra"
    assert {each_record.model for each_record in _extract(all_lines).all_records} == {"gpt-6.1-terra"}


def test_a_request_line_with_no_model_anywhere_fails() -> None:
    all_lines = _rollout_lines()
    del payload_of(all_lines[REQUEST_LINE_INDEXES[0]])["model"]
    del payload_of(all_lines[2])["model"]
    with pytest.raises(
        UsageExtractionRunFatal,
        match="line 6: payload.model is missing and no earlier turn_context",
    ):
        _extract(all_lines)


def test_a_rollout_with_no_request_line_fails() -> None:
    all_lines = [each_line for each_line in _rollout_lines() if each_line["type"] != "token_usage_record"]
    with pytest.raises(UsageExtractionRunFatal, match="rollout has no token_usage_record lines"):
        _extract(all_lines)


def test_crlf_lines_decode_and_a_lone_interior_carriage_return_fails() -> None:
    lf_text = CODEX_ROLLOUT_FIXTURE.read_text(encoding="utf-8")
    assert extract_codex_usage(lf_text.replace("\n", "\r\n")).all_records == extract_codex_usage(lf_text).all_records
    first_line, remainder = lf_text.split("\n", 1)
    with pytest.raises(UsageExtractionRunFatal, match="line 1: malformed JSON"):
        extract_codex_usage(first_line[:10] + "\r" + first_line[10:] + "\n" + remainder)


def test_a_duplicate_key_fails() -> None:
    duplicated = '{"type": "token_usage_record", "type": "event_msg", "payload": {}}\n'
    with pytest.raises(
        UsageExtractionRunFatal,
        match="line 2: unusable JSON: duplicate object key 'type'",
    ):
        extract_codex_usage(CODEX_ROLLOUT_FIXTURE.read_text(encoding="utf-8").split("\n", 1)[0] + "\n" + duplicated)


def test_command_exits_one_and_keeps_prior_outputs_on_a_bad_line(
    tmp_path: Path,
) -> None:
    rollout_path = tmp_path / "rollout.jsonl"
    rollout_path.write_bytes(b"\xff\n")
    records_path = tmp_path / "records.jsonl"
    summary_path = tmp_path / "summary.json"
    records_path.write_bytes(b"prior records\n")
    summary_path.write_bytes(b"prior summary\n")
    completed = run_extractor_module(
        "codex_usage",
        str(rollout_path),
        "--output",
        str(records_path),
        "--summary",
        str(summary_path),
    )
    assert completed.returncode == 1
    assert "cannot read" in completed.stderr
    assert records_path.read_bytes() == b"prior records\n"
    assert summary_path.read_bytes() == b"prior summary\n"
    assert sorted(each_path.name for each_path in tmp_path.iterdir()) == [
        "records.jsonl",
        "rollout.jsonl",
        "summary.json",
    ]


@pytest.mark.parametrize("colliding_flag", ["--output", "--summary"])
def test_command_refuses_an_output_on_the_rollout(tmp_path: Path, colliding_flag: str) -> None:
    rollout_path = tmp_path / "rollout.jsonl"
    rollout_path.write_bytes(CODEX_ROLLOUT_FIXTURE.read_bytes())
    all_paths = {
        "--output": str(tmp_path / "records.jsonl"),
        "--summary": str(tmp_path / "summary.json"),
    }
    all_paths[colliding_flag] = str(rollout_path)
    completed = run_extractor_module(
        "codex_usage",
        str(rollout_path),
        "--output",
        all_paths["--output"],
        "--summary",
        all_paths["--summary"],
    )
    assert completed.returncode == 1
    assert "is the same file as" in completed.stderr
    assert rollout_path.read_bytes() == CODEX_ROLLOUT_FIXTURE.read_bytes()


def test_fixture_holds_no_session_data() -> None:
    fixture_text = CODEX_ROLLOUT_FIXTURE.read_text(encoding="utf-8") + CODEX_EXEC_FIXTURE.read_text(encoding="utf-8")
    for each_marker in ("@", "\\\\", "/Users/", "/home/", "C:", "account", "email"):
        assert each_marker not in fixture_text
    assert json.dumps(EXPECTED_SUMMARY).isascii()
