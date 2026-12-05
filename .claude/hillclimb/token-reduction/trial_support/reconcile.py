"""Reduce one captured stream to usage records and check them against its terminal event.

The records come from ``extract_usage``. The terminal ``result`` event's
``modelUsage`` bills each model separately, subagent models included, so the
check runs per model::

    records  {"m": input 5, cache write 7, cache read 9, output 40}
    modelUsage {"m": {"inputTokens": 5, "cacheCreationInputTokens": 7,
                      "cacheReadInputTokens": 9, "outputTokens": 40},
                "h": {"inputTokens": 400, ...}}
    -> "m" input side agrees, generated tokens agree, output_tokens_final true
    -> "h" has no request in the stream: one record "modelusage.h" with the
       four counts copied from modelUsage, appended after the request records

Terminal subtypes::

    success          graded
    error_max_turns  kept and scored fail, whatever is_error says
    anything else    discarded

The served-model check reads main-thread requests only. Those events carry a
null ``parent_tool_use_id``. A stream model whose input-side totals differ
from ``modelUsage`` fails the trial. The failure names both totals. A
generated-token disagreement keeps the trial. It sets ``output_tokens_final``
to false.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass

import extract_usage
from extract_usage import UsageExtractionRunFatal, UsageRecord
from token_table_support.config.constants import (
    CARRIAGE_RETURN,
    IDENTIFIER_PATTERN,
    LINE_TERMINATOR,
    MODEL_USAGE_RECORD_PREFIX,
)
from token_table_support.strict_json import decode_strict_json
from trial_support.config.constants import (
    ALL_INPUT_FIELD_PAIRS,
    ASSISTANT_EVENT_TYPE,
    FAILURE_API_ERROR,
    FAILURE_INPUT_MISMATCH,
    FAILURE_MODEL_MISMATCH,
    FAILURE_NO_REQUESTS,
    FAILURE_NO_TERMINAL_EVENT,
    FAILURE_TERMINAL_SUBTYPE,
    FAILURE_UNUSABLE_STREAM,
    ALL_GENERATED_FIELD_NAMES,
    MAX_TURNS_SUBTYPE,
    NUM_TURNS_KEY,
    PARENT_TOOL_USE_KEY,
    PLACEHOLDER_MODEL,
    SUCCESS_SUBTYPE,
    TERMINAL_EVENT_TYPE,
)
from trial_support.definitions import TrialItemBlocked


@dataclass(frozen=True)
class StreamReduction:
    all_records: list[UsageRecord]
    records_text: str
    final_message_text: str
    has_final_generated_counts: bool
    totals_by_model: dict[str, dict[str, dict[str, int]]]
    terminal_usage: object
    terminal_subtype: str
    num_turns: object
    request_count: int
    first_context_length: int
    all_aggregate_models: list[str]


def _decoded_events(stream_text: str) -> list[dict[str, object]]:
    all_events: list[dict[str, object]] = []
    for each_line_number, each_framed_line in enumerate(stream_text.split(LINE_TERMINATOR), start=1):
        each_line = each_framed_line.removesuffix(CARRIAGE_RETURN)
        if not each_line.strip(" \t"):
            continue
        try:
            decoded_line = decode_strict_json(each_line)
        except ValueError as error:
            raise TrialItemBlocked(FAILURE_UNUSABLE_STREAM, f"line {each_line_number}: {error}") from error
        if isinstance(decoded_line, dict):
            all_events.append(decoded_line)
    return all_events


def _message_field(all_event_fields: dict[str, object], field_name: str) -> object:
    message = all_event_fields.get("message")
    return message.get(field_name) if isinstance(message, dict) else None


def _assistant_models(all_events: list[dict[str, object]]) -> list[object]:
    return [
        _message_field(each_event, "model") for each_event in all_events if each_event.get("type") == ASSISTANT_EVENT_TYPE
    ]


def _main_thread_ids(all_events: list[dict[str, object]]) -> set[object]:
    return {
        _message_field(each_event, "id")
        for each_event in all_events
        if each_event.get("type") == ASSISTANT_EVENT_TYPE and each_event.get(PARENT_TOOL_USE_KEY) is None
    }


def _require_requests(all_events: list[dict[str, object]]) -> None:
    all_models = _assistant_models(all_events)
    if any(each_model != PLACEHOLDER_MODEL for each_model in all_models):
        return
    if all_models:
        raise TrialItemBlocked(FAILURE_API_ERROR, f"only {len(all_models)} API-error placeholder messages")
    raise TrialItemBlocked(FAILURE_NO_REQUESTS, "the stream holds no assistant requests")


def _terminal_event(all_events: list[dict[str, object]]) -> dict[str, object]:
    all_terminal = [each_event for each_event in all_events if each_event.get("type") == TERMINAL_EVENT_TYPE]
    if not all_terminal:
        raise TrialItemBlocked(FAILURE_NO_TERMINAL_EVENT, "the stream has no result event")
    all_terminal_fields = all_terminal[-1]
    subtype = all_terminal_fields.get("subtype")
    is_error = all_terminal_fields.get("is_error")
    if subtype == SUCCESS_SUBTYPE and is_error is True:
        raise TrialItemBlocked(FAILURE_API_ERROR, f"result event subtype {subtype!r}, is_error {is_error!r}")
    if subtype == MAX_TURNS_SUBTYPE and PLACEHOLDER_MODEL in _assistant_models(all_events):
        raise TrialItemBlocked(FAILURE_API_ERROR, f"result event subtype {subtype!r} after an API-error placeholder")
    if subtype not in (SUCCESS_SUBTYPE, MAX_TURNS_SUBTYPE):
        raise TrialItemBlocked(FAILURE_TERMINAL_SUBTYPE, f"result event subtype {subtype!r}, is_error {is_error!r}")
    return all_terminal_fields


def _record_counts(record: UsageRecord) -> dict[str, int]:
    return {
        "input_tokens": record.uncached_input_tokens,
        "cache_creation_input_tokens": record.cache_write_tokens,
        "cache_read_input_tokens": record.cache_read_tokens,
        "output_tokens": record.generated_tokens,
    }


def _record_totals(all_records: list[UsageRecord]) -> dict[str, dict[str, int]]:
    totals_by_model: dict[str, Counter[str]] = {}
    for each_record in all_records:
        totals_by_model.setdefault(each_record.model, Counter()).update(_record_counts(each_record))
    return {each_model: dict(each_totals) for each_model, each_totals in totals_by_model.items()}


def _billed_counts(model: str, all_usage_fields: object) -> dict[str, int]:
    if not isinstance(all_usage_fields, dict):
        raise TrialItemBlocked(FAILURE_INPUT_MISMATCH, f"modelUsage[{model!r}] is not an object")
    all_counts: dict[str, int] = {}
    for each_record_field, each_billed_field in (*ALL_INPUT_FIELD_PAIRS, ALL_GENERATED_FIELD_NAMES):
        each_count = all_usage_fields.get(each_billed_field)
        if isinstance(each_count, bool) or not isinstance(each_count, int) or each_count < 0:
            raise TrialItemBlocked(FAILURE_INPUT_MISMATCH, f"modelUsage[{model!r}].{each_billed_field} is not a count")
        all_counts[each_record_field] = each_count
    return all_counts


def _billed_totals(all_terminal_fields: dict[str, object]) -> dict[str, dict[str, int]]:
    model_usage = all_terminal_fields.get("modelUsage")
    if not isinstance(model_usage, dict) or not model_usage:
        raise TrialItemBlocked(FAILURE_INPUT_MISMATCH, "result event has no modelUsage to reconcile against")
    return {each_model: _billed_counts(each_model, each_usage) for each_model, each_usage in model_usage.items()}


def _agrees(
    all_record_totals: dict[str, dict[str, int]],
    all_billed_totals: dict[str, dict[str, int]],
    all_field_names: tuple[str, ...],
) -> bool:
    return all(
        all_record_totals[each_model].get(each_field, 0) == all_billed_totals.get(each_model, {}).get(each_field, 0)
        for each_model in all_record_totals
        for each_field in all_field_names
    )


def _require_served_model(all_records: list[UsageRecord], all_main_ids: set[object], expected_model: str) -> None:
    count_by_model = Counter(each_record.model for each_record in all_records if each_record.message_id in all_main_ids)
    if set(count_by_model) != {expected_model}:
        raise TrialItemBlocked(
            FAILURE_MODEL_MISMATCH, f"arm model {expected_model!r}, main-thread request models {dict(count_by_model)}"
        )


def _aggregate_records(
    all_records: list[UsageRecord], all_billed_totals: dict[str, dict[str, int]], all_stream_models: set[str]
) -> list[UsageRecord]:
    all_message_ids = {each_record.message_id for each_record in all_records}
    all_aggregates: list[UsageRecord] = []
    for each_model in sorted(set(all_billed_totals) - all_stream_models):
        message_id = MODEL_USAGE_RECORD_PREFIX + each_model
        if IDENTIFIER_PATTERN.fullmatch(message_id) is None or message_id in all_message_ids:
            raise TrialItemBlocked(FAILURE_INPUT_MISMATCH, f"modelUsage model {each_model!r} cannot name a record")
        each_counts = all_billed_totals[each_model]
        all_aggregates.append(
            UsageRecord(
                message_id=message_id,
                model=each_model,
                uncached_input_tokens=each_counts["input_tokens"],
                cache_write_tokens=each_counts["cache_creation_input_tokens"],
                cache_read_tokens=each_counts["cache_read_input_tokens"],
                generated_tokens=each_counts["output_tokens"],
            )
        )
    return all_aggregates


def _require_input_agreement(
    all_record_totals: dict[str, dict[str, int]], all_billed_totals: dict[str, dict[str, int]]
) -> None:
    all_input_fields = tuple(each_pair[0] for each_pair in ALL_INPUT_FIELD_PAIRS)
    if not _agrees(all_record_totals, all_billed_totals, all_input_fields):
        raise TrialItemBlocked(
            FAILURE_INPUT_MISMATCH,
            f"records {json.dumps(all_record_totals, sort_keys=True)}"
            f" versus modelUsage {json.dumps(all_billed_totals, sort_keys=True)}",
        )


def _context_length(record: UsageRecord) -> int:
    return record.uncached_input_tokens + record.cache_write_tokens + record.cache_read_tokens


def reduce_stream(stream_text: str, expected_model: str) -> StreamReduction:
    """Reduce a captured stream to records and reconcile them with the terminal event.

    Args:
        stream_text: The full ``stream-json`` text the session printed.
        expected_model: The arm's model, which every main-thread request must use.

    Returns:
        The request records followed by one aggregate record per model billed
        without a stream request, their JSONL text, the final message for the
        grader, whether generated-token totals agree, both sides' totals, the
        terminal subtype and turn count, and the first request's context length.

    Raises:
        TrialItemBlocked: The stream is unusable, holds only API-error
            placeholders or no requests, lacks a result event, ends in a
            subtype that is not scored, serves another model on the main
            thread, or disagrees on the input side for a stream model.
    """
    all_events = _decoded_events(stream_text)
    _require_requests(all_events)
    all_terminal_fields = _terminal_event(all_events)
    try:
        all_request_records = extract_usage.extract_records(stream_text)
    except UsageExtractionRunFatal as error:
        raise TrialItemBlocked(FAILURE_UNUSABLE_STREAM, str(error)) from error
    _require_served_model(all_request_records, _main_thread_ids(all_events), expected_model)
    all_record_totals = _record_totals(all_request_records)
    all_billed_totals = _billed_totals(all_terminal_fields)
    _require_input_agreement(all_record_totals, all_billed_totals)
    all_aggregates = _aggregate_records(all_request_records, all_billed_totals, set(all_record_totals))
    all_records = [*all_request_records, *all_aggregates]
    final_message = all_terminal_fields.get("result")
    return StreamReduction(
        all_records=all_records,
        records_text=extract_usage.render_records(all_records),
        final_message_text=final_message if isinstance(final_message, str) else "",
        has_final_generated_counts=_agrees(all_record_totals, all_billed_totals, (ALL_GENERATED_FIELD_NAMES[0],)),
        totals_by_model={"records": all_record_totals, "modelUsage": all_billed_totals},
        terminal_usage=all_terminal_fields.get("usage"),
        terminal_subtype=str(all_terminal_fields.get("subtype")),
        num_turns=all_terminal_fields.get(NUM_TURNS_KEY),
        request_count=len(all_request_records),
        first_context_length=_context_length(all_request_records[0]),
        all_aggregate_models=[each_record.model for each_record in all_aggregates],
    )
