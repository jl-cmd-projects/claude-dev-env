"""Reduce a saved claude.ai session events page to usage records and a summary.

``harness_extractors.claude_web_events`` checks the page and orders its
stream-json payloads. This module reduces them with ``extract_usage``, the
reducer the Claude Code trials use, so each message id keeps its last
snapshot at its first position and the record fields match the Claude Code
records. The capture must hold one ``system`` event of subtype ``init`` and
one ``result`` event, and the init, assistant and result events must name one
``session_id``.

The main-thread requests, whose assistant events carry a null
``parent_tool_use_id``, must sum to the ``result`` event's ``usage`` in
``input_tokens``, ``cache_creation_input_tokens`` and
``cache_read_input_tokens``. Every request model, subagent requests included,
needs a ``modelUsage`` entry whose input-side counts equal that model's sums.
Any difference exits 1. A model ``modelUsage`` bills with no request in the
stream gets one aggregate record, ``modelusage.<model>``, after the request
records, as the Claude Code runner writes, and the summary's
``request_count`` counts that record too. Generated counts on non-final
snapshots are streamed partial counts, so the summary sets
``output_tokens_final`` to ``true`` only when the main-thread sum equals
``result.usage.output_tokens`` and each request model's sum equals its
``modelUsage`` ``outputTokens``. The summary's reasoning efforts are the
``effortLevel`` values ``claude_web_events.reasoning_efforts`` reads. An
unusable input exits 1 before either output file is written, and a failed
write exits 1 and leaves both files as they were::

    python -m harness_extractors.claude_web_usage events.json --output records.jsonl --summary summary.json
"""

from __future__ import annotations

import argparse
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
from harness_extractors.claude_web_events import (
    main_thread_message_ids,
    only_event,
    ordered_payloads,
    reasoning_efforts,
    require_one_session,
    stream_text,
)
from harness_extractors.config.claude_web_constants import (
    ALL_BILLED_KEYS_BY_RECORD_KEY,
    ALL_INPUT_SIDE_RECORD_KEYS,
    CLAUDE_WEB_HARNESS,
    INIT_SUBTYPE,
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
    require_object,
    write_extraction,
)
from token_table_support.config.constants import (
    IDENTIFIER_PATTERN,
    MODEL_USAGE_RECORD_PREFIX,
)

logger = logging.getLogger("claude_web_usage")


def _record_counts(record: UsageRecord) -> dict[str, int]:
    return {
        RECORD_INPUT: record.uncached_input_tokens,
        RECORD_CACHE_WRITE: record.cache_write_tokens,
        RECORD_CACHE_READ: record.cache_read_tokens,
        RECORD_OUTPUT: record.generated_tokens,
    }


def _summed_counts(all_records: list[UsageRecord]) -> dict[str, int]:
    all_summed: dict[str, int] = {
        each_key: 0 for each_key in ALL_BILLED_KEYS_BY_RECORD_KEY
    }
    for each_record in all_records:
        add_counts(all_summed, _record_counts(each_record))
    return all_summed


def _summed_counts_by_model(
    all_records: list[UsageRecord],
) -> dict[str, dict[str, int]]:
    all_models = dict.fromkeys(each_record.model for each_record in all_records)
    return {
        each_model: _summed_counts(
            [
                each_record
                for each_record in all_records
                if each_record.model == each_model
            ]
        )
        for each_model in all_models
    }


def _billed_counts_by_model(
    all_terminal_fields: Mapping[str, object], line_number: int
) -> dict[str, dict[str, int]]:
    all_model_usage = require_object(
        all_terminal_fields.get(RESULT_MODEL_USAGE_KEY),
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
            for each_record_key, each_billed_key in ALL_BILLED_KEYS_BY_RECORD_KEY.items()
        }
    return all_billed_by_model


def _input_side(all_counts: Mapping[str, int]) -> dict[str, int]:
    return {each_key: all_counts[each_key] for each_key in ALL_INPUT_SIDE_RECORD_KEYS}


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


def _reported_counts(
    all_terminal_fields: Mapping[str, object], line_number: int
) -> dict[str, int]:
    all_terminal_usage = require_object(
        all_terminal_fields.get(RESULT_USAGE_KEY), RESULT_USAGE_SOURCE, line_number
    )
    return {
        each_key: require_count(
            all_terminal_usage, each_key, RESULT_USAGE_SOURCE, line_number
        )
        for each_key in ALL_BILLED_KEYS_BY_RECORD_KEY
    }


def _require_model_agreement(
    all_summed_by_model: dict[str, dict[str, int]],
    all_billed_by_model: dict[str, dict[str, int]],
) -> None:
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


def _generation_counts_agree(
    all_main_thread_counts: dict[str, int],
    all_reported_counts: dict[str, int],
    all_summed_by_model: dict[str, dict[str, int]],
    all_billed_by_model: dict[str, dict[str, int]],
) -> bool:
    if all_main_thread_counts[RECORD_OUTPUT] != all_reported_counts[RECORD_OUTPUT]:
        return False
    return all(
        each_summed_counts[RECORD_OUTPUT]
        == all_billed_by_model[each_model][RECORD_OUTPUT]
        for each_model, each_summed_counts in all_summed_by_model.items()
    )


def _reconcile_with_terminal_event(
    all_request_records: list[UsageRecord],
    all_payloads: list[dict[str, object]],
    all_terminal_fields: Mapping[str, object],
    line_number: int,
) -> tuple[bool, list[UsageRecord]]:
    all_main_message_ids = main_thread_message_ids(all_payloads)
    all_main_thread_counts = _summed_counts(
        [
            each_record
            for each_record in all_request_records
            if each_record.message_id in all_main_message_ids
        ]
    )
    all_reported_counts = _reported_counts(all_terminal_fields, line_number)
    reconcile_counts(
        all_main_thread_counts, _input_side(all_reported_counts), RESULT_USAGE_SOURCE
    )
    all_summed_by_model = _summed_counts_by_model(all_request_records)
    all_billed_by_model = _billed_counts_by_model(all_terminal_fields, line_number)
    _require_model_agreement(all_summed_by_model, all_billed_by_model)
    has_final_counts = _generation_counts_agree(
        all_main_thread_counts,
        all_reported_counts,
        all_summed_by_model,
        all_billed_by_model,
    )
    return has_final_counts, _aggregate_records(
        all_request_records, all_billed_by_model
    )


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
    all_payloads = ordered_payloads(capture_text)
    only_event(all_payloads, SYSTEM_EVENT_TYPE, INIT_SUBTYPE)
    terminal_line_number, all_terminal_fields = only_event(
        all_payloads, RESULT_EVENT_TYPE, None
    )
    require_one_session(all_payloads)
    all_request_records = extract_records(stream_text(all_payloads))
    has_final_counts, all_aggregate_records = _reconcile_with_terminal_event(
        all_request_records, all_payloads, all_terminal_fields, terminal_line_number
    )
    return HarnessExtraction(
        harness=CLAUDE_WEB_HARNESS,
        all_records=(*all_request_records, *all_aggregate_records),
        has_final_generation_counts=has_final_counts,
        is_cache_write_reported=True,
        all_reasoning_efforts=reasoning_efforts(all_payloads),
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
