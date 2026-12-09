"""Check the claude-daytoday extractor's union, reconciliation, residual records and transcript paths."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from extract_usage import UsageExtractionRunFatal
from harness_extractors.claude_daytoday_usage import (
    ClaudeDaytodayUsageRunFatal,
    extract_claude_daytoday_usage,
    main_transcript_path,
    subagent_transcript_paths,
    unlogged_input_tokens_by_model,
)
from harness_extractors.telemetry_lines import HarnessExtraction, write_extraction
from token_table_support.aggregate import trial_totals
from token_table_support.records import load_records, load_trials
from token_table_support.tests.sample_tree import manifest_row, write_jsonl
from trial_support.reconcile import reduce_stream

STEP_MODEL = "claude-sonnet-5-5"
SUBAGENT_MODEL = "claude-haiku-5-5"
SESSION_ID = "session-0000"
PROJECT_DIR_NAME = "project-0000"
TOOL_USE_ID = "toolu_0001"

Counts = tuple[int, int, int, int]


def _usage(counts: Counts) -> dict[str, object]:
    uncached, cache_write, cache_read, generated = counts
    return {
        "input_tokens": uncached,
        "cache_creation_input_tokens": cache_write,
        "cache_read_input_tokens": cache_read,
        "output_tokens": generated,
        "service_tier": "standard",
    }


def _message(message_id: str, model: str, counts: Counts) -> dict[str, object]:
    return {
        "id": message_id,
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [{"type": "text", "text": "ok"}],
        "usage": _usage(counts),
    }


def _placeholder_message() -> dict[str, object]:
    return {
        "id": "msg_placeholder",
        "model": "<synthetic>",
        "content": [{"type": "text", "text": "API Error"}],
    }


def stream_request(
    message_id: str,
    counts: Counts,
    model: str = STEP_MODEL,
    parent_tool_use_id: str | None = None,
) -> dict[str, object]:
    return {
        "type": "assistant",
        "parent_tool_use_id": parent_tool_use_id,
        "session_id": SESSION_ID,
        "message": _message(message_id, model, counts),
    }


def transcript_request(
    message_id: str, counts: Counts, model: str = STEP_MODEL, is_sidechain: bool = False
) -> dict[str, object]:
    return {
        "type": "assistant",
        "isSidechain": is_sidechain,
        "sessionId": SESSION_ID,
        "message": _message(message_id, model, counts),
    }


def billed(counts: Counts) -> dict[str, object]:
    uncached, cache_write, cache_read, generated = counts
    return {
        "inputTokens": uncached,
        "outputTokens": generated,
        "cacheReadInputTokens": cache_read,
        "cacheCreationInputTokens": cache_write,
        "webSearchRequests": 0,
        "costUSD": 0.5,
        "contextWindow": 200000,
    }


def result_event(
    model_usage: dict[str, Counts], subtype: str = "success", is_error: bool = False
) -> dict[str, object]:
    return {
        "type": "result",
        "subtype": subtype,
        "is_error": is_error,
        "result": "done",
        "session_id": SESSION_ID,
        "modelUsage": {
            each_model: billed(each_counts)
            for each_model, each_counts in model_usage.items()
        },
    }


def summed(*all_counts: Counts) -> Counts:
    return (
        sum(each[0] for each in all_counts),
        sum(each[1] for each in all_counts),
        sum(each[2] for each in all_counts),
        sum(each[3] for each in all_counts),
    )


def jsonl(*all_objects: Mapping[str, object]) -> str:
    return "".join(json.dumps(each_object) + "\n" for each_object in all_objects)


def record_rows(extraction: HarnessExtraction) -> list[tuple[str, str, Counts]]:
    return [
        (
            each.message_id,
            each.model,
            (
                each.uncached_input_tokens,
                each.cache_write_tokens,
                each.cache_read_tokens,
                each.generated_tokens,
            ),
        )
        for each in extraction.all_records
    ]


def failure_code_of(
    stream_text: str, all_transcript_texts: list[str], step_model: str = STEP_MODEL
) -> str:
    with pytest.raises(ClaudeDaytodayUsageRunFatal) as raised:
        extract_claude_daytoday_usage(stream_text, all_transcript_texts, step_model)
    return raised.value.failure_code


def table_totals(tmp_path: Path, extraction: HarnessExtraction) -> tuple[int, int, int]:
    row = manifest_row(harness=extraction.harness, model=STEP_MODEL)
    records_path = tmp_path / str(row["usage_records"])
    records_path.parent.mkdir(parents=True, exist_ok=True)
    write_extraction(extraction, records_path, tmp_path / "summary.json")
    write_jsonl(tmp_path / "trials.jsonl", [row])
    totals = trial_totals(load_records(tmp_path, load_trials(tmp_path)[0]))
    return totals.request_count, totals.cumulative_input, totals.generated


FIRST = (3, 5000, 0, 120)
SECOND = (2, 400, 5000, 80)
THIRD = (1, 300, 5400, 60)
SUB_A_TOOL = (4, 2000, 0, 30)
SUB_A_TEXT = (2, 100, 2000, 200)
SUB_B_FIRST = (5, 1500, 0, 25)
SUB_B_TEXT = (1, 50, 1500, 150)


def test_main_thread_only_keeps_each_request_once_and_matches_billing(
    tmp_path: Path,
) -> None:
    stream_text = jsonl(
        {"type": "system", "subtype": "init", "session_id": SESSION_ID},
        stream_request("msg_0001", FIRST[:3] + (1,)),
        stream_request("msg_0001", FIRST),
        {"type": "user", "message": {"role": "user", "content": []}},
        stream_request("msg_0002", SECOND),
        result_event({STEP_MODEL: summed(FIRST, SECOND)}),
    )
    main_transcript = jsonl(
        {"type": "user", "isSidechain": False, "message": {"content": "task"}},
        transcript_request("msg_0001", FIRST),
        transcript_request("msg_0002", SECOND),
    )

    extraction = extract_claude_daytoday_usage(
        stream_text, [main_transcript], STEP_MODEL
    )

    assert record_rows(extraction) == [
        ("msg_0001", STEP_MODEL, FIRST),
        ("msg_0002", STEP_MODEL, SECOND),
    ]
    assert extraction.harness == "claude-daytoday"
    assert extraction.has_final_generation_counts is True
    assert extraction.all_reconciliation_sources == ("result.modelUsage",)
    assert unlogged_input_tokens_by_model(extraction) == {}
    assert table_totals(tmp_path, extraction) == (
        2,
        sum(summed(FIRST, SECOND)[:3]),
        200,
    )


def test_stdout_alone_matches_the_claude_code_runner_reduction() -> None:
    stream_text = jsonl(
        stream_request("msg_0001", FIRST[:3] + (1,)),
        stream_request("msg_0001", FIRST),
        stream_request("msg_0002", SECOND[:3] + (1,)),
        result_event({STEP_MODEL: summed(FIRST, SECOND)}),
    )

    extraction = extract_claude_daytoday_usage(stream_text, [], STEP_MODEL)
    runner_reduction = reduce_stream(stream_text, STEP_MODEL)

    assert list(extraction.all_records) == runner_reduction.all_records
    assert (
        extraction.has_final_generation_counts
        is runner_reduction.has_final_generated_counts
        is False
    )


def test_main_and_two_subagents_count_every_request_once_across_stdout_and_transcripts(
    tmp_path: Path,
) -> None:
    stream_text = jsonl(
        stream_request("msg_0001", FIRST),
        stream_request("msg_0002", SUB_A_TOOL, parent_tool_use_id=TOOL_USE_ID),
        stream_request("msg_0003", SECOND),
        stream_request("msg_0005", SUB_B_FIRST, parent_tool_use_id="toolu_0002"),
        stream_request("msg_0007", THIRD),
        result_event(
            {
                STEP_MODEL: summed(
                    FIRST,
                    SUB_A_TOOL,
                    SECOND,
                    SUB_A_TEXT,
                    SUB_B_FIRST,
                    SUB_B_TEXT,
                    THIRD,
                )
            }
        ),
    )
    main_transcript = jsonl(
        transcript_request("msg_0001", FIRST),
        transcript_request("msg_0003", SECOND),
        transcript_request("msg_0007", THIRD),
    )
    subagent_a = jsonl(
        {"type": "user", "isSidechain": True, "message": {"content": "brief"}},
        transcript_request("msg_0002", SUB_A_TOOL, is_sidechain=True),
        transcript_request("msg_0004", SUB_A_TEXT, is_sidechain=True),
        transcript_request("msg_0004", SUB_A_TEXT, is_sidechain=True),
    )
    subagent_b = jsonl(
        transcript_request("msg_0005", SUB_B_FIRST, is_sidechain=True),
        transcript_request("msg_0005", SUB_B_FIRST, is_sidechain=True),
        transcript_request("msg_0006", SUB_B_TEXT, is_sidechain=True),
    )

    extraction = extract_claude_daytoday_usage(
        stream_text, [main_transcript, subagent_a, subagent_b], STEP_MODEL
    )

    assert record_rows(extraction) == [
        ("msg_0001", STEP_MODEL, FIRST),
        ("msg_0002", STEP_MODEL, SUB_A_TOOL),
        ("msg_0003", STEP_MODEL, SECOND),
        ("msg_0005", STEP_MODEL, SUB_B_FIRST),
        ("msg_0007", STEP_MODEL, THIRD),
        ("msg_0004", STEP_MODEL, SUB_A_TEXT),
        ("msg_0006", STEP_MODEL, SUB_B_TEXT),
    ]
    assert extraction.has_final_generation_counts is True
    assert table_totals(tmp_path, extraction)[0] == 7


def test_stdout_alone_falls_short_when_subagent_text_requests_are_billed() -> None:
    stream_text = jsonl(
        stream_request("msg_0001", FIRST),
        stream_request("msg_0002", SUB_A_TOOL, parent_tool_use_id=TOOL_USE_ID),
        result_event({STEP_MODEL: summed(FIRST, SUB_A_TOOL, SUB_A_TEXT)}),
    )
    subagent_a = jsonl(
        transcript_request("msg_0002", SUB_A_TOOL, is_sidechain=True),
        transcript_request("msg_0004", SUB_A_TEXT, is_sidechain=True),
    )

    without_transcripts = extract_claude_daytoday_usage(stream_text, [], STEP_MODEL)
    with_transcripts = extract_claude_daytoday_usage(
        stream_text, [subagent_a], STEP_MODEL
    )

    assert unlogged_input_tokens_by_model(without_transcripts) == {
        STEP_MODEL: sum(SUB_A_TEXT[:3])
    }
    assert unlogged_input_tokens_by_model(with_transcripts) == {}


def test_generated_count_keeps_the_largest_snapshot_whatever_the_source_order() -> None:
    stream_text = jsonl(
        stream_request("msg_0001", FIRST[:3] + (1,)),
        result_event({STEP_MODEL: FIRST}),
    )

    extraction = extract_claude_daytoday_usage(
        stream_text, [jsonl(transcript_request("msg_0001", FIRST))], STEP_MODEL
    )

    assert record_rows(extraction) == [("msg_0001", STEP_MODEL, FIRST)]
    assert extraction.has_final_generation_counts is True


def test_synthetic_placeholders_are_dropped_from_every_source() -> None:
    placeholder_stream = {
        "type": "assistant",
        "parent_tool_use_id": None,
        "message": _placeholder_message(),
    }
    placeholder_transcript = {
        "type": "assistant",
        "isSidechain": True,
        "message": _placeholder_message(),
    }
    stream_text = jsonl(
        placeholder_stream,
        stream_request("msg_0001", FIRST),
        result_event({STEP_MODEL: FIRST}),
    )

    extraction = extract_claude_daytoday_usage(
        stream_text, [jsonl(placeholder_transcript)], STEP_MODEL
    )

    assert [each.message_id for each in extraction.all_records] == ["msg_0001"]


def test_only_synthetic_placeholders_stop_as_an_api_error() -> None:
    stream_text = jsonl(
        {
            "type": "assistant",
            "parent_tool_use_id": None,
            "message": _placeholder_message(),
        },
        result_event({STEP_MODEL: (0, 0, 0, 0)}),
    )

    assert failure_code_of(stream_text, []) == "api-error"
    assert failure_code_of(jsonl(result_event({STEP_MODEL: FIRST})), []) == (
        "no-usable-requests"
    )


@pytest.mark.parametrize(
    ("has_placeholder", "expected_code"),
    [(False, None), (True, "api-error")],
)
def test_max_turns_is_kept_unless_a_placeholder_came_first(
    has_placeholder: bool, expected_code: str | None
) -> None:
    subagent = jsonl(
        transcript_request("msg_0002", SUB_A_TEXT, is_sidechain=True),
        *(
            [
                {
                    "type": "assistant",
                    "isSidechain": True,
                    "message": _placeholder_message(),
                }
            ]
            if has_placeholder
            else []
        ),
    )
    stream_text = jsonl(
        stream_request("msg_0001", FIRST),
        result_event(
            {STEP_MODEL: summed(FIRST, SUB_A_TEXT)},
            subtype="error_max_turns",
            is_error=True,
        ),
    )

    if expected_code is None:
        extraction = extract_claude_daytoday_usage(stream_text, [subagent], STEP_MODEL)
        assert len(extraction.all_records) == 2
    else:
        assert failure_code_of(stream_text, [subagent]) == expected_code


def test_subagent_requests_may_use_another_model() -> None:
    stream_text = jsonl(
        stream_request("msg_0001", FIRST),
        stream_request(
            "msg_0002", SUB_A_TOOL, model=SUBAGENT_MODEL, parent_tool_use_id=TOOL_USE_ID
        ),
        stream_request("msg_0003", SECOND),
        result_event(
            {
                STEP_MODEL: summed(FIRST, SECOND),
                SUBAGENT_MODEL: summed(SUB_A_TOOL, SUB_A_TEXT),
            }
        ),
    )
    subagent = jsonl(
        transcript_request(
            "msg_0002", SUB_A_TOOL, model=SUBAGENT_MODEL, is_sidechain=True
        ),
        transcript_request(
            "msg_0004", SUB_A_TEXT, model=SUBAGENT_MODEL, is_sidechain=True
        ),
    )

    extraction = extract_claude_daytoday_usage(stream_text, [subagent], STEP_MODEL)

    assert [each.model for each in extraction.all_records] == [
        STEP_MODEL,
        SUBAGENT_MODEL,
        STEP_MODEL,
        SUBAGENT_MODEL,
    ]
    assert json.loads(extraction.summary_line())["models"] == [
        STEP_MODEL,
        SUBAGENT_MODEL,
    ]
    assert unlogged_input_tokens_by_model(extraction) == {}


def test_a_shortfall_adds_one_residual_record_the_table_counts_in_tokens_only(
    tmp_path: Path,
) -> None:
    unlogged_call = (7, 900, 4000, 300)
    stream_text = jsonl(
        stream_request("msg_0001", FIRST),
        stream_request("msg_0002", SECOND),
        result_event({STEP_MODEL: summed(FIRST, SECOND, unlogged_call)}),
    )

    extraction = extract_claude_daytoday_usage(stream_text, [], STEP_MODEL)

    assert record_rows(extraction)[-1] == (
        "modelusage.claude-sonnet-5-5",
        STEP_MODEL,
        unlogged_call[:3] + (0,),
    )
    assert unlogged_input_tokens_by_model(extraction) == {STEP_MODEL: 4907}
    assert extraction.has_final_generation_counts is False
    request_count, cumulative_input, _ = table_totals(tmp_path, extraction)
    assert request_count == 2
    assert cumulative_input == sum(summed(FIRST, SECOND, unlogged_call)[:3])


def test_a_billed_model_with_no_request_gets_the_four_billed_counts(
    tmp_path: Path,
) -> None:
    side_call = (40, 3, 7, 11)
    stream_text = jsonl(
        stream_request("msg_0001", FIRST),
        result_event({STEP_MODEL: FIRST, SUBAGENT_MODEL: side_call}),
    )

    extraction = extract_claude_daytoday_usage(stream_text, [], STEP_MODEL)

    assert record_rows(extraction) == [
        ("msg_0001", STEP_MODEL, FIRST),
        ("modelusage.claude-haiku-5-5", SUBAGENT_MODEL, side_call),
    ]
    assert extraction.has_final_generation_counts is True
    assert unlogged_input_tokens_by_model(extraction) == {SUBAGENT_MODEL: 50}
    assert table_totals(tmp_path, extraction)[0] == 1


def test_records_above_billing_stop_the_extraction() -> None:
    stream_text = jsonl(
        stream_request("msg_0001", FIRST),
        stream_request("msg_0002", SECOND),
        result_event({STEP_MODEL: summed(FIRST, (0, 0, SECOND[2], 0))}),
    )

    with pytest.raises(ClaudeDaytodayUsageRunFatal, match="records exceed") as raised:
        extract_claude_daytoday_usage(stream_text, [], STEP_MODEL)
    assert raised.value.failure_code == "input-mismatch"


def test_a_request_model_without_a_billing_entry_stops_the_extraction() -> None:
    stream_text = jsonl(
        stream_request("msg_0001", FIRST),
        stream_request(
            "msg_0002", SUB_A_TOOL, model=SUBAGENT_MODEL, parent_tool_use_id=TOOL_USE_ID
        ),
        result_event({STEP_MODEL: FIRST}),
    )

    assert failure_code_of(stream_text, []) == "input-mismatch"


@pytest.mark.parametrize(
    "transcript_line",
    [
        transcript_request("msg_0001", (FIRST[0], FIRST[1], FIRST[2] + 1, FIRST[3])),
        transcript_request("msg_0001", FIRST, model=SUBAGENT_MODEL),
        transcript_request("msg_0001", FIRST, is_sidechain=True),
    ],
    ids=["input-side-counts", "models", "threads"],
)
def test_a_duplicate_id_that_disagrees_stops_the_extraction(
    transcript_line: dict[str, object],
) -> None:
    stream_text = jsonl(
        stream_request("msg_0001", FIRST),
        result_event({STEP_MODEL: FIRST, SUBAGENT_MODEL: FIRST}),
    )

    assert failure_code_of(stream_text, [jsonl(transcript_line)]) == "unusable-stream"


def test_a_main_thread_request_on_another_model_stops_the_extraction() -> None:
    stream_text = jsonl(
        stream_request("msg_0001", FIRST, model=SUBAGENT_MODEL),
        result_event({SUBAGENT_MODEL: FIRST}),
    )
    main_transcript_on_other_model = jsonl(
        transcript_request("msg_0002", SECOND, model=SUBAGENT_MODEL)
    )
    stream_on_step_model = jsonl(
        stream_request("msg_0001", FIRST),
        result_event({STEP_MODEL: FIRST, SUBAGENT_MODEL: SECOND}),
    )

    assert failure_code_of(stream_text, []) == "served-model-mismatch"
    assert (
        failure_code_of(stream_on_step_model, [main_transcript_on_other_model])
        == "served-model-mismatch"
    )


def test_an_empty_transcript_list_reads_stdout_alone() -> None:
    stream_text = jsonl(
        stream_request("msg_0001", FIRST),
        result_event({STEP_MODEL: FIRST}),
    )

    extraction = extract_claude_daytoday_usage(stream_text, (), STEP_MODEL)

    assert record_rows(extraction) == [("msg_0001", STEP_MODEL, FIRST)]


@pytest.mark.parametrize(
    ("final_lines", "expected_code"),
    [
        ([], "no-result-event"),
        ([result_event({STEP_MODEL: FIRST}, is_error=True)], "api-error"),
        (
            [result_event({STEP_MODEL: FIRST}, subtype="error_during_execution")],
            "unscorable-terminal-subtype",
        ),
        (
            [{"type": "result", "subtype": "success", "is_error": False}],
            "input-mismatch",
        ),
        (
            [{**result_event({}), "modelUsage": {STEP_MODEL: {"inputTokens": 3}}}],
            "input-mismatch",
        ),
    ],
    ids=[
        "missing",
        "success-with-error",
        "other-subtype",
        "no-model-usage",
        "malformed-model-usage",
    ],
)
def test_the_result_event_follows_the_claude_code_runner_rules(
    final_lines: list[dict[str, object]], expected_code: str
) -> None:
    stream_text = jsonl(stream_request("msg_0001", FIRST), *final_lines)

    assert failure_code_of(stream_text, []) == expected_code


def test_the_last_result_event_is_the_billing_total() -> None:
    stream_text = jsonl(
        stream_request("msg_0001", FIRST),
        result_event({STEP_MODEL: (0, 0, 0, 0)}, subtype="error_during_execution"),
        result_event({STEP_MODEL: FIRST}),
    )

    extraction = extract_claude_daytoday_usage(stream_text, [], STEP_MODEL)

    assert unlogged_input_tokens_by_model(extraction) == {}


@pytest.mark.parametrize(
    "transcript_text",
    [
        '{"type": "assistant", "isSidechain": false\n',
        jsonl({**transcript_request("msg_0002", SECOND), "isSidechain": None}),
        jsonl(
            {
                "type": "assistant",
                "isSidechain": True,
                "message": {"id": "msg_0002", "model": STEP_MODEL},
            }
        ),
        '{"type": "user", "type": "assistant"}\n',
    ],
    ids=["broken-json", "missing-sidechain-flag", "missing-usage", "repeated-key"],
)
def test_an_unusable_transcript_line_stops_the_extraction(transcript_text: str) -> None:
    stream_text = jsonl(
        stream_request("msg_0001", FIRST), result_event({STEP_MODEL: FIRST})
    )

    with pytest.raises(ClaudeDaytodayUsageRunFatal, match="transcript 0") as raised:
        extract_claude_daytoday_usage(stream_text, [transcript_text], STEP_MODEL)
    assert raised.value.failure_code == "unusable-stream"


def test_transcript_paths_follow_the_config_directory_layout(tmp_path: Path) -> None:
    project_directory = tmp_path / "projects" / PROJECT_DIR_NAME
    subagents_directory = project_directory / SESSION_ID / "subagents"
    subagents_directory.mkdir(parents=True)
    for each_name in ("agent-b.jsonl", "agent-a.jsonl", "notes.jsonl", "agent-c.json"):
        (subagents_directory / each_name).write_text("", encoding="utf-8")
    (subagents_directory / "agent-d.jsonl").mkdir()

    assert main_transcript_path(tmp_path, PROJECT_DIR_NAME, SESSION_ID) == (
        project_directory / "session-0000.jsonl"
    )
    assert subagent_transcript_paths(tmp_path, PROJECT_DIR_NAME, SESSION_ID) == (
        subagents_directory / "agent-a.jsonl",
        subagents_directory / "agent-b.jsonl",
    )
    assert subagent_transcript_paths(tmp_path, PROJECT_DIR_NAME, "session-0001") == ()


@pytest.mark.parametrize("unsafe_name", ["", ".", "..", "a/b", "a\\b"])
def test_transcript_paths_refuse_a_name_that_is_not_one_path_component(
    tmp_path: Path, unsafe_name: str
) -> None:
    with pytest.raises(UsageExtractionRunFatal):
        main_transcript_path(tmp_path, PROJECT_DIR_NAME, unsafe_name)
    with pytest.raises(UsageExtractionRunFatal):
        subagent_transcript_paths(tmp_path, unsafe_name, SESSION_ID)
