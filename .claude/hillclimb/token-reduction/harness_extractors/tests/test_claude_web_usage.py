"""Check the Claude web extractor's envelope checks, mapping, reconciliation and command line."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from extract_usage import UsageExtractionRunFatal, extract_records
from harness_extractors.claude_web_events import session_events_stream
from harness_extractors.claude_web_usage import extract_claude_web_usage
from harness_extractors.telemetry_lines import HarnessExtraction
from harness_extractors.tests.telemetry_samples import (
    FIXTURES_DIRECTORY,
    builder_loads,
    nested_object,
    read_jsonl,
    run_extractor_module,
)
from trial_support.reconcile import reduce_stream

CLAUDE_WEB_EVENTS_FIXTURE = FIXTURES_DIRECTORY / "claude_web_session_events.json"
FIXTURE_MODEL = "claude-fable-5-2"
AUXILIARY_MODEL = "claude-haiku-5-5"
RESULT_SEQUENCE = 30
EXPECTED_RECORD_COUNTS = [
    ("msg_fixture_01", 2, 22864, 138914, 8),
    ("msg_fixture_02", 2, 1000, 161778, 2),
    ("msg_fixture_03", 2, 1859, 162778, 8),
    ("msg_fixture_04", 2, 4844, 164637, 32),
    ("msg_fixture_05", 2, 3486, 169481, 497),
]
EXPECTED_RECORDS = [
    {
        "message_id": message_id,
        "model": FIXTURE_MODEL,
        "input_tokens": input_tokens,
        "cache_creation_input_tokens": cache_write_tokens,
        "cache_read_input_tokens": cache_read_tokens,
        "output_tokens": output_tokens,
    }
    for message_id, input_tokens, cache_write_tokens, cache_read_tokens, output_tokens in EXPECTED_RECORD_COUNTS
]
EXPECTED_SUMMARY = {
    "harness": "claude-web",
    "output_tokens_final": False,
    "cache_write_reported": True,
    "request_count": 5,
    "models": [FIXTURE_MODEL],
    "reasoning_efforts": ["high"],
    "reconciled_against": ["result.usage", "result.modelUsage"],
    "stopped_before_result": False,
    "totals": {
        "input_tokens": 10,
        "cache_creation_input_tokens": 34053,
        "cache_read_input_tokens": 797588,
        "output_tokens": 547,
    },
}
SUMMED_OUTPUT_TOKENS = 547
INIT_SEQUENCE = 10
FIRST_ASSISTANT_SEQUENCE = 12
EFFORT_REQUEST_SEQUENCE = 6
HANDOFF_SEQUENCE = 2


def _page() -> dict[str, object]:
    decoded_page = json.loads(CLAUDE_WEB_EVENTS_FIXTURE.read_text(encoding="utf-8"))
    assert isinstance(decoded_page, dict)
    return decoded_page


def _entries(page: dict[str, object]) -> list[dict[str, object]]:
    all_entries = page["data"]
    assert isinstance(all_entries, list)
    return all_entries


def _entry(page: dict[str, object], sequence_number: int) -> dict[str, object]:
    for each_entry in _entries(page):
        if each_entry["sequence_num"] == str(sequence_number):
            return each_entry
    raise AssertionError(f"no entry {sequence_number}")


def _payload(page: dict[str, object], sequence_number: int) -> dict[str, object]:
    return nested_object(_entry(page, sequence_number), "payload")


def _result_payload(page: dict[str, object]) -> dict[str, object]:
    return _payload(page, RESULT_SEQUENCE)


def _extract(page: dict[str, object]) -> HarnessExtraction:
    return extract_claude_web_usage(json.dumps(page))


def test_fixture_command_writes_the_expected_records_and_summary(
    tmp_path: Path,
) -> None:
    records_path = tmp_path / "records.jsonl"
    summary_path = tmp_path / "summary.json"
    completed = run_extractor_module(
        "claude_web_usage",
        str(CLAUDE_WEB_EVENTS_FIXTURE),
        "--output",
        str(records_path),
        "--summary",
        str(summary_path),
    )
    assert completed.returncode == 0, completed.stderr
    assert read_jsonl(records_path) == EXPECTED_RECORDS
    assert read_jsonl(summary_path) == [EXPECTED_SUMMARY]
    assert builder_loads(tmp_path / "root", records_path, "claude-web", FIXTURE_MODEL)


def test_the_stream_runs_in_sequence_order_and_reduces_like_a_claude_code_stream() -> (
    None
):
    stream_text = session_events_stream(
        CLAUDE_WEB_EVENTS_FIXTURE.read_text(encoding="utf-8")
    )
    all_stream_events = [
        json.loads(each_line) for each_line in stream_text.splitlines()
    ]
    page = _page()
    assert all_stream_events == [
        _payload(page, each_number) for each_number in range(1, len(_entries(page)) + 1)
    ]
    assert [
        each_record.to_json_line() for each_record in extract_records(stream_text)
    ] == [json.dumps(each_record) for each_record in EXPECTED_RECORDS]


@pytest.mark.parametrize(
    "field_name",
    ["input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"],
)
def test_a_result_usage_count_that_differs_from_the_sum_fails(field_name: str) -> None:
    page = _page()
    result_usage = nested_object(_result_payload(page), "usage")
    result_usage[field_name] = int(str(result_usage[field_name])) + 1
    with pytest.raises(UsageExtractionRunFatal, match=f"result.usage: {field_name} is"):
        _extract(page)


@pytest.mark.parametrize(
    ("billed_key", "record_key"),
    [
        ("inputTokens", "input_tokens"),
        ("cacheCreationInputTokens", "cache_creation_input_tokens"),
        ("cacheReadInputTokens", "cache_read_input_tokens"),
    ],
)
def test_a_model_usage_count_that_differs_from_the_model_sum_fails(
    billed_key: str, record_key: str
) -> None:
    page = _page()
    model_usage = nested_object(_result_payload(page), "modelUsage", FIXTURE_MODEL)
    model_usage[billed_key] = int(str(model_usage[billed_key])) + 1
    with pytest.raises(
        UsageExtractionRunFatal,
        match=f"result.modelUsage.{FIXTURE_MODEL}: {record_key} is",
    ):
        _extract(page)


def _billed_entry(
    input_tokens: int,
    cache_write_tokens: int,
    cache_read_tokens: int,
    output_tokens: int,
) -> dict[str, int]:
    return {
        "inputTokens": input_tokens,
        "cacheCreationInputTokens": cache_write_tokens,
        "cacheReadInputTokens": cache_read_tokens,
        "outputTokens": output_tokens,
    }


def test_a_model_billed_without_a_request_becomes_one_aggregate_record(
    tmp_path: Path,
) -> None:
    page = _page()
    nested_object(_result_payload(page), "modelUsage")[AUXILIARY_MODEL] = _billed_entry(
        40, 3, 7, 11
    )
    extraction = _extract(page)
    assert [each_record.message_id for each_record in extraction.all_records][
        -1
    ] == f"modelusage.{AUXILIARY_MODEL}"
    assert json.loads(extraction.all_records[-1].to_json_line()) == {
        "message_id": f"modelusage.{AUXILIARY_MODEL}",
        "model": AUXILIARY_MODEL,
        "input_tokens": 40,
        "cache_creation_input_tokens": 3,
        "cache_read_input_tokens": 7,
        "output_tokens": 11,
    }
    capture_path = tmp_path / "events.json"
    capture_path.write_text(json.dumps(page), encoding="utf-8")
    records_path = tmp_path / "records.jsonl"
    completed = run_extractor_module(
        "claude_web_usage",
        str(capture_path),
        "--output",
        str(records_path),
        "--summary",
        str(tmp_path / "summary.json"),
    )
    assert completed.returncode == 0, completed.stderr
    assert builder_loads(tmp_path / "root", records_path, "claude-web", FIXTURE_MODEL)


@pytest.mark.parametrize("has_auxiliary_model", [False, True])
def test_the_records_match_the_claude_code_runner_reduction(
    has_auxiliary_model: bool,
) -> None:
    page = _page()
    if has_auxiliary_model:
        nested_object(_result_payload(page), "modelUsage")[AUXILIARY_MODEL] = (
            _billed_entry(40, 3, 7, 11)
        )
    runner_reduction = reduce_stream(
        session_events_stream(json.dumps(page)), FIXTURE_MODEL
    )
    extraction = _extract(page)
    assert list(extraction.all_records) == runner_reduction.all_records
    assert (
        extraction.has_final_generation_counts
        == runner_reduction.has_final_generated_counts
    )


def test_a_billed_model_that_cannot_name_a_record_fails() -> None:
    page = _page()
    nested_object(_result_payload(page), "modelUsage")["model with spaces"] = (
        _billed_entry(1, 0, 0, 1)
    )
    with pytest.raises(UsageExtractionRunFatal, match="cannot name a record"):
        _extract(page)


def test_a_request_model_without_a_model_usage_entry_fails() -> None:
    page = _page()
    all_model_usage = nested_object(_result_payload(page), "modelUsage")
    all_model_usage[AUXILIARY_MODEL] = all_model_usage.pop(FIXTURE_MODEL)
    with pytest.raises(
        UsageExtractionRunFatal,
        match=f"no entry for request models \\['{FIXTURE_MODEL}'\\]",
    ):
        _extract(page)


def _with_sidechain_request(page: dict[str, object]) -> dict[str, object]:
    sidechain_entry = json.loads(json.dumps(_entry(page, FIRST_ASSISTANT_SEQUENCE)))
    sidechain_entry["sequence_num"] = str(len(_entries(page)) + 1)
    sidechain_payload = nested_object(sidechain_entry, "payload")
    sidechain_payload["parent_tool_use_id"] = "toolu_fixture_parent"
    sidechain_message = nested_object(sidechain_payload, "message")
    sidechain_message["id"] = "msg_fixture_sidechain"
    sidechain_message["usage"] = {
        "input_tokens": 5,
        "cache_creation_input_tokens": 6,
        "cache_read_input_tokens": 7,
        "output_tokens": 8,
    }
    _entries(page).insert(0, sidechain_entry)
    model_usage = nested_object(_result_payload(page), "modelUsage", FIXTURE_MODEL)
    for each_key, each_added in (
        ("inputTokens", 5),
        ("cacheCreationInputTokens", 6),
        ("cacheReadInputTokens", 7),
    ):
        model_usage[each_key] = int(str(model_usage[each_key])) + each_added
    return page


def test_a_sidechain_request_counts_toward_model_usage_and_not_result_usage() -> None:
    extraction = _extract(_with_sidechain_request(_page()))
    assert extraction.all_records[-1].message_id == "msg_fixture_sidechain"
    page = _with_sidechain_request(_page())
    nested_object(_result_payload(page), "usage")["input_tokens"] = 15
    with pytest.raises(
        UsageExtractionRunFatal, match="result.usage: input_tokens is 15"
    ):
        _extract(page)


def test_a_dropped_request_fails_the_result_reconciliation() -> None:
    page = _page()
    for each_entry in _entries(page):
        each_message = nested_object(each_entry, "payload").get("message")
        if (
            isinstance(each_message, dict)
            and each_message.get("id") == "msg_fixture_01"
        ):
            each_message["id"] = "msg_fixture_02"
    with pytest.raises(
        UsageExtractionRunFatal,
        match="result.usage: cache_creation_input_tokens is 34053",
    ):
        _extract(page)


def test_output_is_final_only_when_the_snapshots_sum_to_the_result_output() -> None:
    assert _extract(_page()).has_final_generation_counts is False
    page = _page()
    result_payload = _result_payload(page)
    nested_object(result_payload, "usage")["output_tokens"] = SUMMED_OUTPUT_TOKENS
    nested_object(result_payload, "modelUsage", FIXTURE_MODEL)["outputTokens"] = (
        SUMMED_OUTPUT_TOKENS
    )
    assert _extract(page).has_final_generation_counts is True


def test_a_capture_missing_its_oldest_event_fails() -> None:
    page = _page()
    _entries(page).remove(_entry(page, 1))
    with pytest.raises(
        UsageExtractionRunFatal, match="sequence_num values must run 1 to"
    ):
        _extract(page)


def test_a_repeated_sequence_number_fails() -> None:
    page = _page()
    _entry(page, 3)["sequence_num"] = "4"
    with pytest.raises(UsageExtractionRunFatal, match="sequence_num 4 repeats"):
        _extract(page)


@pytest.mark.parametrize("sequence_value", [5, "5.0", "-5", "٥"])
def test_a_sequence_number_that_is_not_an_ascii_decimal_string_fails(
    sequence_value: object,
) -> None:
    page = _page()
    _entry(page, 5)["sequence_num"] = sequence_value
    with pytest.raises(
        UsageExtractionRunFatal, match="sequence_num must be a decimal string"
    ):
        _extract(page)


def test_an_event_type_that_differs_from_the_payload_type_fails() -> None:
    page = _page()
    _entry(page, FIRST_ASSISTANT_SEQUENCE)["event_type"] = "user"
    with pytest.raises(
        UsageExtractionRunFatal,
        match="event_type must be a string equal to payload.type",
    ):
        _extract(page)


def test_a_payload_that_is_not_an_object_fails() -> None:
    page = _page()
    _entry(page, 1)["payload"] = "placeholder"
    with pytest.raises(UsageExtractionRunFatal, match="payload must be an object"):
        _extract(page)


def test_a_second_result_event_fails() -> None:
    page = _page()
    copied_result = json.loads(json.dumps(_entry(page, len(_entries(page)))))
    copied_result["sequence_num"] = str(len(_entries(page)) + 1)
    _entries(page).insert(0, copied_result)
    with pytest.raises(UsageExtractionRunFatal, match="one result event, found 2"):
        _extract(page)


def test_a_capture_without_an_init_event_fails() -> None:
    page = _page()
    _payload(page, INIT_SEQUENCE)["subtype"] = "status"
    with pytest.raises(UsageExtractionRunFatal, match="one system init event, found 0"):
        _extract(page)


def test_an_assistant_event_from_a_second_session_fails() -> None:
    page = _page()
    _payload(page, FIRST_ASSISTANT_SEQUENCE)["session_id"] = "session-fixture-2"
    with pytest.raises(
        UsageExtractionRunFatal,
        match=f"line {FIRST_ASSISTANT_SEQUENCE}: session_id differs",
    ):
        _extract(page)


def test_a_handoff_event_may_name_another_session() -> None:
    page = _page()
    assert (
        _payload(page, HANDOFF_SEQUENCE)["session_id"]
        != _payload(page, INIT_SEQUENCE)["session_id"]
    )
    assert _extract(page).all_records


def test_an_effort_outside_the_identifier_grammar_fails() -> None:
    page = _page()
    nested_object(_payload(page, EFFORT_REQUEST_SEQUENCE), "request", "settings")[
        "effortLevel"
    ] = "high effort"
    with pytest.raises(
        UsageExtractionRunFatal,
        match=f"line {EFFORT_REQUEST_SEQUENCE}: .*effortLevel must match",
    ):
        _extract(page)


@pytest.mark.parametrize(
    ("capture_text", "message"),
    [
        ("[]", "events page must be a JSON object"),
        ('{"data": []}', "events page.data must be a nonempty list"),
        ('{"data": [1]}', "entry 1: must be an object"),
        ('{"data": [], "data": []}', "events page: unusable JSON"),
        ("{", "events page: malformed JSON"),
    ],
)
def test_an_unusable_page_fails(capture_text: str, message: str) -> None:
    with pytest.raises(UsageExtractionRunFatal, match=message):
        extract_claude_web_usage(capture_text)


def test_an_unusable_capture_exits_1_and_writes_nothing(tmp_path: Path) -> None:
    capture_path = tmp_path / "events.json"
    page = _page()
    _entries(page).remove(_entry(page, 1))
    capture_path.write_text(json.dumps(page), encoding="utf-8")
    records_path = tmp_path / "records.jsonl"
    summary_path = tmp_path / "summary.json"
    completed = run_extractor_module(
        "claude_web_usage",
        str(capture_path),
        "--output",
        str(records_path),
        "--summary",
        str(summary_path),
    )
    assert completed.returncode == 1
    assert "sequence_num values must run" in completed.stderr
    assert not records_path.exists()
    assert not summary_path.exists()
