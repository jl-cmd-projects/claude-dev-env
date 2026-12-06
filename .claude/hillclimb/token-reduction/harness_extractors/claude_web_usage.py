"""Reduce a saved claude.ai session events page to usage records and a summary.

A claude.ai chat runs as a cloud Claude Code session. The page's
``GET /v1/code/sessions/<id>/events?limit=200`` call, sent from inside the
signed-in page with the header ``anthropic-version: 2023-06-01``, answers
with one JSON object whose ``data`` list holds the session's events newest
first. Each entry is an envelope around one Claude Code stream-json event::

    {"data": [{"event_type": "result", "sequence_num": "25", "payload": {"type": "result", ...}},
              {"event_type": "assistant", "sequence_num": "24", "payload": {"type": "assistant",
               "message": {"id": "msg_a", "model": "m", "usage": {...}}}}, ...]}

``session_events_stream`` checks each envelope and returns the payloads in
``sequence_num`` order as stream-json text, one event per line, so line N of
that text is sequence number N. The ``sequence_num`` values must be decimal
strings that run 1 to N with no gap or repeat, which refuses a capture that
lost its oldest events to the page limit. Each envelope's ``event_type`` must
equal its payload's ``type``.

``extract_claude_web_usage`` reduces that stream with ``extract_usage``, the
reducer the Claude Code trials use, so each message id keeps its last
snapshot at its first position and the record fields match the Claude Code
records. The stream must hold one ``system`` event of subtype ``init`` and one
``result`` event, and the init, assistant and result events must name one
``session_id``; other events may name another. The main-thread requests,
whose assistant events carry a null ``parent_tool_use_id``, must sum to the
``result`` event's ``usage`` in ``input_tokens``,
``cache_creation_input_tokens`` and ``cache_read_input_tokens``. Every
request model, subagent requests included, needs a ``modelUsage`` entry whose
input-side counts equal that model's sums. Any difference exits 1. A model
``modelUsage`` bills with no request in the stream gets one aggregate record,
``modelusage.<model>``, after the request records, as the Claude Code runner
writes, and the summary's ``request_count`` counts that record too. Output
counts on non-final snapshots are streamed partial counts, so the summary
sets ``output_tokens_final`` to ``true`` only when the main-thread output
equals ``result.usage.output_tokens`` and each request model's output equals
its ``modelUsage`` output. The summary's reasoning efforts are the distinct ``effortLevel``
values of the ``control_request`` events whose request subtype is
``apply_flag_settings``, in first-occurrence order. An unusable input exits 1
before either output file is written, and a failed write exits 1 and leaves
both files as they were::

    python -m harness_extractors.claude_web_usage events.json --output records.jsonl --summary summary.json
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Mapping
from pathlib import Path

from extract_usage import (
    UsageExtractionRunFatal,
    UsageRecord,
    extract_records,
    read_transcript,
)
from harness_extractors.config.claude_web_constants import (
    ALL_INPUT_SIDE_RECORD_KEYS,
    ASSISTANT_EVENT_TYPE,
    CLAUDE_WEB_HARNESS,
    CONTROL_REQUEST_EVENT_TYPE,
    CONTROL_REQUEST_KEY,
    EFFORT_SETTING_KEY,
    ENVELOPE_EVENT_TYPE_KEY,
    ENVELOPE_PAYLOAD_KEY,
    ENVELOPE_SEQUENCE_KEY,
    EVENTS_PAGE_LIST_KEY,
    FIRST_SEQUENCE_NUMBER,
    FLAG_SETTINGS_KEY,
    FLAG_SETTINGS_SUBTYPE,
    INIT_SUBTYPE,
    MESSAGE_ID_KEY,
    MESSAGE_KEY,
    MODEL_USAGE_KEY_BY_RECORD_KEY,
    PARENT_TOOL_USE_KEY,
    PAYLOAD_SESSION_KEY,
    PAYLOAD_SUBTYPE_KEY,
    PAYLOAD_TYPE_KEY,
    RECORD_CACHE_READ,
    RECORD_CACHE_WRITE,
    RECORD_INPUT,
    RECORD_OUTPUT,
    RESULT_EVENT_TYPE,
    RESULT_MODEL_USAGE_KEY,
    RESULT_MODEL_USAGE_SOURCE,
    RESULT_USAGE_KEY,
    RESULT_USAGE_SOURCE,
    SYSTEM_EVENT_TYPE,
)
from harness_extractors.telemetry_lines import (
    HarnessExtraction,
    add_counts,
    reconcile_counts,
    refuse_overlapping_paths,
    require_count,
    require_identifier,
    require_object,
    require_text,
    write_extraction,
)
from token_table_support.config.constants import (
    IDENTIFIER_PATTERN,
    LINE_TERMINATOR,
    MODEL_USAGE_RECORD_PREFIX,
)
from token_table_support.strict_json import decode_strict_json

logger = logging.getLogger("claude_web_usage")


def _page_entries(capture_text: str) -> list[object]:
    try:
        decoded_page = decode_strict_json(capture_text)
    except json.JSONDecodeError as error:
        raise UsageExtractionRunFatal(
            f"events page: malformed JSON: {error.msg}"
        ) from error
    except ValueError as error:
        raise UsageExtractionRunFatal(f"events page: unusable JSON: {error}") from error
    if not isinstance(decoded_page, dict):
        raise UsageExtractionRunFatal("events page must be a JSON object")
    all_entries = decoded_page.get(EVENTS_PAGE_LIST_KEY)
    if not isinstance(all_entries, list) or not all_entries:
        raise UsageExtractionRunFatal(
            f"events page.{EVENTS_PAGE_LIST_KEY} must be a nonempty list"
        )
    return all_entries


def _sequence_number(
    all_envelope_fields: Mapping[str, object], entry_number: int
) -> int:
    sequence_text = all_envelope_fields.get(ENVELOPE_SEQUENCE_KEY)
    if (
        not isinstance(sequence_text, str)
        or not sequence_text.isascii()
        or not sequence_text.isdecimal()
    ):
        raise UsageExtractionRunFatal(
            f"entry {entry_number}: {ENVELOPE_SEQUENCE_KEY} must be a decimal string"
        )
    return int(sequence_text)


def _envelope_payload(
    all_envelope_fields: Mapping[str, object], entry_number: int
) -> dict[str, object]:
    payload = all_envelope_fields.get(ENVELOPE_PAYLOAD_KEY)
    if not isinstance(payload, dict):
        raise UsageExtractionRunFatal(
            f"entry {entry_number}: {ENVELOPE_PAYLOAD_KEY} must be an object"
        )
    event_type = all_envelope_fields.get(ENVELOPE_EVENT_TYPE_KEY)
    if not isinstance(event_type, str) or event_type != payload.get(PAYLOAD_TYPE_KEY):
        raise UsageExtractionRunFatal(
            f"entry {entry_number}: {ENVELOPE_EVENT_TYPE_KEY} must be a string equal to {ENVELOPE_PAYLOAD_KEY}.type"
        )
    return payload


def _ordered_payloads(capture_text: str) -> list[dict[str, object]]:
    payload_by_sequence: dict[int, dict[str, object]] = {}
    for each_entry_number, each_entry in enumerate(
        _page_entries(capture_text), start=1
    ):
        if not isinstance(each_entry, dict):
            raise UsageExtractionRunFatal(
                f"entry {each_entry_number}: must be an object"
            )
        sequence_number = _sequence_number(each_entry, each_entry_number)
        if sequence_number in payload_by_sequence:
            raise UsageExtractionRunFatal(
                f"entry {each_entry_number}: sequence_num {sequence_number} repeats"
            )
        payload_by_sequence[sequence_number] = _envelope_payload(
            each_entry, each_entry_number
        )
    all_expected_numbers = range(
        FIRST_SEQUENCE_NUMBER, FIRST_SEQUENCE_NUMBER + len(payload_by_sequence)
    )
    if sorted(payload_by_sequence) != list(all_expected_numbers):
        raise UsageExtractionRunFatal(
            f"sequence_num values must run {FIRST_SEQUENCE_NUMBER} to {len(payload_by_sequence)} with no gap,"
            " so the capture holds every event from the session start"
        )
    return [payload_by_sequence[each_number] for each_number in all_expected_numbers]


def _stream_text(all_payloads: list[dict[str, object]]) -> str:
    return "".join(
        json.dumps(each_payload, ensure_ascii=True) + LINE_TERMINATOR
        for each_payload in all_payloads
    )


def session_events_stream(capture_text: str) -> str:
    """Turn a saved events page into stream-json text in sequence order.

    Args:
        capture_text: The events page response body.

    Returns:
        One ASCII JSON payload per line, each ending with a newline; line N
        holds sequence number N.

    Raises:
        UsageExtractionRunFatal: The page is not a JSON object with a
            nonempty ``data`` list, an entry is malformed, an envelope's
            ``event_type`` differs from its payload's ``type``, or the
            sequence numbers repeat, skip, or do not start at 1.
    """
    return _stream_text(_ordered_payloads(capture_text))


def _is_session_bound(payload: Mapping[str, object]) -> bool:
    payload_type = payload.get(PAYLOAD_TYPE_KEY)
    if payload_type in (ASSISTANT_EVENT_TYPE, RESULT_EVENT_TYPE):
        return True
    return (
        payload_type == SYSTEM_EVENT_TYPE
        and payload.get(PAYLOAD_SUBTYPE_KEY) == INIT_SUBTYPE
    )


def _only_event(
    all_payloads: list[dict[str, object]], payload_type: str, subtype: str | None
) -> tuple[int, dict[str, object]]:
    all_matches = [
        (each_line_number, each_payload)
        for each_line_number, each_payload in enumerate(all_payloads, start=1)
        if each_payload.get(PAYLOAD_TYPE_KEY) == payload_type
        and (subtype is None or each_payload.get(PAYLOAD_SUBTYPE_KEY) == subtype)
    ]
    event_name = payload_type if subtype is None else f"{payload_type} {subtype}"
    if len(all_matches) != 1:
        raise UsageExtractionRunFatal(
            f"the capture must hold one {event_name} event, found {len(all_matches)}"
        )
    return all_matches[0]


def _require_one_session(all_payloads: list[dict[str, object]]) -> None:
    session_identity: str | None = None
    for each_line_number, each_payload in enumerate(all_payloads, start=1):
        if not _is_session_bound(each_payload):
            continue
        line_session = require_text(
            each_payload.get(PAYLOAD_SESSION_KEY), PAYLOAD_SESSION_KEY, each_line_number
        )
        if session_identity is not None and line_session != session_identity:
            raise UsageExtractionRunFatal(
                f"line {each_line_number}: session_id differs from an earlier event"
            )
        session_identity = line_session


def _record_counts(record: UsageRecord) -> dict[str, int]:
    return {
        RECORD_INPUT: record.uncached_input_tokens,
        RECORD_CACHE_WRITE: record.cache_write_tokens,
        RECORD_CACHE_READ: record.cache_read_tokens,
        RECORD_OUTPUT: record.generated_tokens,
    }


def _summed_counts_by_model(
    all_records: list[UsageRecord],
) -> dict[str, dict[str, int]]:
    all_counts_by_model: dict[str, dict[str, int]] = {}
    for each_record in all_records:
        add_counts(
            all_counts_by_model.setdefault(each_record.model, {}),
            _record_counts(each_record),
        )
    return all_counts_by_model


def _billed_counts_by_model(
    all_result_fields: Mapping[str, object], line_number: int
) -> dict[str, dict[str, int]]:
    all_model_usage = require_object(
        all_result_fields.get(RESULT_MODEL_USAGE_KEY),
        RESULT_MODEL_USAGE_SOURCE,
        line_number,
    )
    all_billed_by_model: dict[str, dict[str, int]] = {}
    for each_model, each_usage in all_model_usage.items():
        field_path = f"{RESULT_MODEL_USAGE_SOURCE}.{each_model}"
        all_usage_fields = require_object(each_usage, field_path, line_number)
        all_billed_by_model[each_model] = {
            each_record_key: require_count(
                all_usage_fields, each_billed_key, field_path, line_number
            )
            for each_record_key, each_billed_key in MODEL_USAGE_KEY_BY_RECORD_KEY.items()
        }
    return all_billed_by_model


def _input_side(all_counts: Mapping[str, int]) -> dict[str, int]:
    return {each_key: all_counts[each_key] for each_key in ALL_INPUT_SIDE_RECORD_KEYS}


def _main_thread_message_ids(all_payloads: list[dict[str, object]]) -> set[object]:
    all_message_ids: set[object] = set()
    for each_payload in all_payloads:
        if each_payload.get(PAYLOAD_TYPE_KEY) != ASSISTANT_EVENT_TYPE:
            continue
        if each_payload.get(PARENT_TOOL_USE_KEY) is not None:
            continue
        message = each_payload.get(MESSAGE_KEY)
        if isinstance(message, dict):
            all_message_ids.add(message.get(MESSAGE_ID_KEY))
    return all_message_ids


def _aggregate_records(
    all_records: list[UsageRecord], all_billed_by_model: dict[str, dict[str, int]]
) -> list[UsageRecord]:
    all_stream_models = {each_record.model for each_record in all_records}
    all_message_ids = {each_record.message_id for each_record in all_records}
    all_aggregates: list[UsageRecord] = []
    for each_model in sorted(set(all_billed_by_model) - all_stream_models):
        message_id = MODEL_USAGE_RECORD_PREFIX + each_model
        if (
            IDENTIFIER_PATTERN.fullmatch(message_id) is None
            or message_id in all_message_ids
        ):
            raise UsageExtractionRunFatal(
                f"{RESULT_MODEL_USAGE_SOURCE} model {each_model!r} cannot name a record"
            )
        each_counts = all_billed_by_model[each_model]
        all_aggregates.append(
            UsageRecord(
                message_id=message_id,
                model=each_model,
                uncached_input_tokens=each_counts[RECORD_INPUT],
                cache_write_tokens=each_counts[RECORD_CACHE_WRITE],
                cache_read_tokens=each_counts[RECORD_CACHE_READ],
                generated_tokens=each_counts[RECORD_OUTPUT],
            )
        )
    return all_aggregates


def _reconcile_with_result(
    all_records: list[UsageRecord],
    all_main_message_ids: set[object],
    all_result_fields: Mapping[str, object],
    line_number: int,
) -> tuple[bool, list[UsageRecord]]:
    all_main_thread_counts: dict[str, int] = {}
    for each_record in all_records:
        if each_record.message_id in all_main_message_ids:
            add_counts(all_main_thread_counts, _record_counts(each_record))
    all_result_usage = require_object(
        all_result_fields.get(RESULT_USAGE_KEY), RESULT_USAGE_SOURCE, line_number
    )
    all_reported_counts = {
        each_key: require_count(
            all_result_usage, each_key, RESULT_USAGE_SOURCE, line_number
        )
        for each_key in (*ALL_INPUT_SIDE_RECORD_KEYS, RECORD_OUTPUT)
    }
    reconcile_counts(
        all_main_thread_counts, _input_side(all_reported_counts), RESULT_USAGE_SOURCE
    )
    all_summed_by_model = _summed_counts_by_model(all_records)
    all_billed_by_model = _billed_counts_by_model(all_result_fields, line_number)
    all_unbilled_models = sorted(set(all_summed_by_model) - set(all_billed_by_model))
    if all_unbilled_models:
        raise UsageExtractionRunFatal(
            f"{RESULT_MODEL_USAGE_SOURCE}: no entry for request models {all_unbilled_models}"
        )
    for each_model, each_summed_counts in all_summed_by_model.items():
        reconcile_counts(
            each_summed_counts,
            _input_side(all_billed_by_model[each_model]),
            f"{RESULT_MODEL_USAGE_SOURCE}.{each_model}",
        )
    is_main_thread_output_final = (
        all_main_thread_counts.get(RECORD_OUTPUT, 0)
        == all_reported_counts[RECORD_OUTPUT]
    )
    is_each_model_output_final = all(
        each_summed_counts[RECORD_OUTPUT]
        == all_billed_by_model[each_model][RECORD_OUTPUT]
        for each_model, each_summed_counts in all_summed_by_model.items()
    )
    return (
        is_main_thread_output_final and is_each_model_output_final,
        _aggregate_records(all_records, all_billed_by_model),
    )


def _reasoning_efforts(all_payloads: list[dict[str, object]]) -> tuple[str, ...]:
    all_efforts: list[str] = []
    for each_line_number, each_payload in enumerate(all_payloads, start=1):
        if each_payload.get(PAYLOAD_TYPE_KEY) != CONTROL_REQUEST_EVENT_TYPE:
            continue
        all_request_fields = each_payload.get(CONTROL_REQUEST_KEY)
        if not isinstance(all_request_fields, dict):
            continue
        if all_request_fields.get(PAYLOAD_SUBTYPE_KEY) != FLAG_SETTINGS_SUBTYPE:
            continue
        field_path = (
            f"{CONTROL_REQUEST_EVENT_TYPE}.{CONTROL_REQUEST_KEY}.{FLAG_SETTINGS_KEY}"
        )
        all_settings = require_object(
            all_request_fields.get(FLAG_SETTINGS_KEY), field_path, each_line_number
        )
        if EFFORT_SETTING_KEY in all_settings:
            all_efforts.append(
                require_identifier(
                    all_settings[EFFORT_SETTING_KEY],
                    f"{field_path}.{EFFORT_SETTING_KEY}",
                    each_line_number,
                )
            )
    return tuple(dict.fromkeys(all_efforts))


def extract_claude_web_usage(capture_text: str) -> HarnessExtraction:
    """Reduce a saved events page to one record per request and reconcile it with the result event.

    Args:
        capture_text: The events page response body.

    Returns:
        The request records in first-occurrence order, then one aggregate
        record per model billed without a request, with the summary fields.

    Raises:
        UsageExtractionRunFatal: The page or a payload is malformed, the
            capture is incomplete, the init or result event is missing or
            repeats, a second session appears, a request model has no
            ``modelUsage`` entry, a billed model cannot name a record, or an
            input-side sum differs from ``result.usage`` or a ``modelUsage``
            entry.
    """
    all_payloads = _ordered_payloads(capture_text)
    _only_event(all_payloads, SYSTEM_EVENT_TYPE, INIT_SUBTYPE)
    result_line_number, all_result_fields = _only_event(
        all_payloads, RESULT_EVENT_TYPE, None
    )
    _require_one_session(all_payloads)
    all_request_records = extract_records(_stream_text(all_payloads))
    has_final_output, all_aggregate_records = _reconcile_with_result(
        all_request_records,
        _main_thread_message_ids(all_payloads),
        all_result_fields,
        result_line_number,
    )
    return HarnessExtraction(
        harness=CLAUDE_WEB_HARNESS,
        all_records=(*all_request_records, *all_aggregate_records),
        has_final_generation_counts=has_final_output,
        is_cache_write_reported=True,
        all_reasoning_efforts=_reasoning_efforts(all_payloads),
        all_reconciliation_sources=(RESULT_USAGE_SOURCE, RESULT_MODEL_USAGE_SOURCE),
    )


def main() -> int:
    """Run the command line.

    Returns:
        0 after both files are written, 1 when the capture is unusable or a
        file cannot be written.
    """
    parser = argparse.ArgumentParser(
        description="Reduce a saved claude.ai session events page to usage records."
    )
    parser.add_argument(
        "capture", type=Path, help="Saved /v1/code/sessions/<id>/events response body."
    )
    parser.add_argument(
        "--output", type=Path, required=True, help="Usage records JSONL file to write."
    )
    parser.add_argument(
        "--summary",
        type=Path,
        required=True,
        help="Extraction summary JSON file to write.",
    )
    parsed = parser.parse_args()
    logging.basicConfig(format="%(name)s: %(message)s", stream=sys.stderr)
    try:
        refuse_overlapping_paths([parsed.capture], [parsed.output, parsed.summary])
        extraction = extract_claude_web_usage(read_transcript(parsed.capture))
        write_extraction(extraction, parsed.output, parsed.summary)
    except UsageExtractionRunFatal as error:
        logger.error("%s: %s", parsed.capture, error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
