"""Reduce a Codex CLI rollout file to usage records and a summary.

The input is the rollout JSONL a Codex session writes under
``~/.codex/sessions``. Each ``token_usage_record`` line is one model request:
its ``response_id`` becomes ``message_id``, its ``model`` the model (or, on a
line with no ``model`` key, as Codex CLI 0.171 writes, the ``model`` of the
latest ``turn_context`` line), and its ``usage`` the counts. Codex counts
cached input inside ``input_tokens`` and reasoning inside ``output_tokens``,
so the record maps::

    input_tokens                 = input - cached_input - cache_write_input
    cache_creation_input_tokens  = cache_write_input, or 0 when absent
    cache_read_input_tokens      = cached_input
    output_tokens                = output

A request line fails when its counts break that arithmetic: cached plus
cache-write input above input, reasoning above output, or ``total_tokens``
other than input plus output. A usage key outside the known set is telemetry
drift and fails the line. The summary sets ``cache_write_reported`` to ``true``
only when every request carries ``cache_write_input_tokens``; a rollout that
mixes requests with and without it fails. ``output_tokens_final`` is ``true``,
because each line holds the usage of a completed response.

Reconciliation: each line's ``thread_token_usage`` must equal the running sum
of the per-request usage through that line, the last ``token_count`` event's
``total_token_usage`` (when one exists) must equal the full sum, and with
``--exec-events`` the ``turn.completed`` usage of a ``codex exec --json``
stream, summed over its turns, must equal the full sum. Lines must name one
``thread_id``, a ``response_id`` may not repeat, and a rollout with no request
line fails. ``turn_context`` lines supply the reasoning efforts the summary
lists. An unusable input exits 1 before either output file is written, and a
failed write exits 1 and leaves both files as they were::

    python -m harness_extractors.codex_usage rollout.jsonl --output records.jsonl --summary summary.json
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from extract_usage import UsageExtractionRunFatal, UsageRecord, read_transcript
from harness_extractors.config.constants import (
    ALL_CODEX_EXEC_REQUIRED_USAGE_KEYS,
    ALL_CODEX_EXEC_USAGE_KEYS,
    ALL_CODEX_REQUIRED_USAGE_KEYS,
    ALL_CODEX_USAGE_KEYS,
    CODEX_CACHE_WRITE_INPUT,
    CODEX_CACHED_INPUT,
    CODEX_COUNT_EVENT_SOURCE,
    CODEX_COUNT_EVENT_TYPE,
    CODEX_EVENT_LINE_TYPE,
    CODEX_EXEC_SOURCE,
    CODEX_EXEC_TURN_COMPLETED_TYPE,
    CODEX_HARNESS,
    CODEX_INPUT,
    CODEX_OUTPUT,
    CODEX_REASONING_OUTPUT,
    CODEX_REQUEST_LINE_TYPE,
    CODEX_THREAD_SOURCE,
    CODEX_TOTAL,
    CODEX_TURN_CONTEXT_TYPE,
)
from harness_extractors.telemetry_lines import (
    HarnessExtraction,
    add_counts,
    iter_telemetry_objects,
    read_usage_counts,
    reconcile_counts,
    refuse_overlapping_paths,
    require_identifier,
    require_object,
    require_text,
    write_extraction,
)

logger = logging.getLogger("codex_usage")


def _require_request_arithmetic(all_counts: dict[str, int], line_number: int) -> None:
    cache_write_count = all_counts.get(CODEX_CACHE_WRITE_INPUT, 0)
    if all_counts[CODEX_CACHED_INPUT] + cache_write_count > all_counts[CODEX_INPUT]:
        raise UsageExtractionRunFatal(
            f"line {line_number}: payload.usage cached and cache-write input exceed input_tokens"
        )
    if all_counts[CODEX_REASONING_OUTPUT] > all_counts[CODEX_OUTPUT]:
        raise UsageExtractionRunFatal(f"line {line_number}: payload.usage reasoning_output_tokens exceed output_tokens")
    if all_counts[CODEX_TOTAL] != all_counts[CODEX_INPUT] + all_counts[CODEX_OUTPUT]:
        raise UsageExtractionRunFatal(
            f"line {line_number}: payload.usage total_tokens is not input_tokens plus output_tokens"
        )


def _record_from_counts(request_id: str, model: str, all_counts: dict[str, int]) -> UsageRecord:
    cache_write_count = all_counts.get(CODEX_CACHE_WRITE_INPUT, 0)
    return UsageRecord(
        message_id=request_id,
        model=model,
        uncached_input_tokens=all_counts[CODEX_INPUT] - all_counts[CODEX_CACHED_INPUT] - cache_write_count,
        cache_write_tokens=cache_write_count,
        cache_read_tokens=all_counts[CODEX_CACHED_INPUT],
        generated_tokens=all_counts[CODEX_OUTPUT],
    )


def _sum_exec_turns(exec_events_text: str) -> tuple[int, dict[str, int]]:
    all_turn_totals: dict[str, int] = {}
    completed_turn_count = 0
    for each_line_number, each_event_fields in iter_telemetry_objects(exec_events_text):
        if each_event_fields.get("type") != CODEX_EXEC_TURN_COMPLETED_TYPE:
            continue
        completed_turn_count += 1
        all_turn_counts = read_usage_counts(
            each_event_fields.get("usage"),
            ALL_CODEX_EXEC_REQUIRED_USAGE_KEYS,
            ALL_CODEX_EXEC_USAGE_KEYS,
            "usage",
            each_line_number,
        )
        add_counts(all_turn_totals, all_turn_counts)
    return completed_turn_count, all_turn_totals


def _read_exec_turn_totals(exec_events_text: str) -> dict[str, int]:
    try:
        completed_turn_count, all_turn_totals = _sum_exec_turns(exec_events_text)
    except UsageExtractionRunFatal as error:
        raise UsageExtractionRunFatal(f"exec events: {error}") from error
    if completed_turn_count == 0:
        raise UsageExtractionRunFatal("exec events: no turn.completed event")
    return all_turn_totals


@dataclass
class _RolloutReader:
    all_records: list[UsageRecord] = field(default_factory=list)
    all_seen_request_ids: set[str] = field(default_factory=set)
    all_running_counts: dict[str, int] = field(default_factory=dict)
    all_reasoning_efforts: dict[str, None] = field(default_factory=dict)
    all_cache_write_presence: set[bool] = field(default_factory=set)
    all_last_session_totals: dict[str, int] | None = None
    thread_identity: str | None = None
    turn_model: str | None = None

    def read_turn_context(self, all_line_fields: dict[str, object], line_number: int) -> None:
        """Remember the turn's model and collect its reasoning effort.

        Args:
            all_line_fields: One decoded ``turn_context`` line.
            line_number: One-based line number for failure messages.

        Raises:
            UsageExtractionRunFatal: The payload is not an object, or its
                model or effort breaks the identifier grammar.
        """
        all_context_fields = require_object(all_line_fields.get("payload"), "payload", line_number)
        if "model" in all_context_fields:
            self.turn_model = require_identifier(all_context_fields["model"], "payload.model", line_number)
        effort = all_context_fields.get("effort")
        if effort is not None:
            self.all_reasoning_efforts[require_identifier(effort, "payload.effort", line_number)] = None

    def read_event(self, all_line_fields: dict[str, object], line_number: int) -> None:
        """Keep the session total of a ``token_count`` event that carries one.

        Args:
            all_line_fields: One decoded ``event_msg`` line.
            line_number: One-based line number for failure messages.

        Raises:
            UsageExtractionRunFatal: The payload, its info or its total is
                malformed.
        """
        all_event_fields = require_object(all_line_fields.get("payload"), "payload", line_number)
        if all_event_fields.get("type") != CODEX_COUNT_EVENT_TYPE or all_event_fields.get("info") is None:
            return
        all_info_fields = require_object(all_event_fields["info"], "payload.info", line_number)
        self.all_last_session_totals = read_usage_counts(
            all_info_fields.get("total_token_usage"),
            ALL_CODEX_REQUIRED_USAGE_KEYS,
            ALL_CODEX_USAGE_KEYS,
            "payload.info.total_token_usage",
            line_number,
        )

    def _request_model(self, all_payload_fields: dict[str, object], line_number: int) -> str:
        if "model" in all_payload_fields:
            return require_identifier(all_payload_fields["model"], "payload.model", line_number)
        if self.turn_model is None:
            raise UsageExtractionRunFatal(
                f"line {line_number}: payload.model is missing and no earlier turn_context names a model"
            )
        return self.turn_model

    def _require_one_thread(self, all_payload_fields: dict[str, object], line_number: int) -> None:
        line_thread = require_text(all_payload_fields.get("thread_id"), "payload.thread_id", line_number)
        if self.thread_identity is not None and line_thread != self.thread_identity:
            raise UsageExtractionRunFatal(f"line {line_number}: payload.thread_id differs from an earlier line")
        self.thread_identity = line_thread

    def _require_new_request_id(self, all_payload_fields: dict[str, object], line_number: int) -> str:
        request_id = require_identifier(all_payload_fields.get("response_id"), "payload.response_id", line_number)
        if request_id in self.all_seen_request_ids:
            raise UsageExtractionRunFatal(f"line {line_number}: payload.response_id {request_id} repeats")
        self.all_seen_request_ids.add(request_id)
        return request_id

    def _require_uniform_cache_write(self, all_request_counts: dict[str, int], line_number: int) -> None:
        self.all_cache_write_presence.add(CODEX_CACHE_WRITE_INPUT in all_request_counts)
        if len(self.all_cache_write_presence) > 1:
            raise UsageExtractionRunFatal(
                f"line {line_number}: payload.usage.cache_write_input_tokens is present on some requests only"
            )

    def read_request(self, all_line_fields: dict[str, object], line_number: int) -> None:
        """Turn one ``token_usage_record`` line into a record and check the running thread total.

        Args:
            all_line_fields: One decoded ``token_usage_record`` line.
            line_number: One-based line number for failure messages.

        Raises:
            UsageExtractionRunFatal: A field is malformed, the thread or the
                request id repeats wrongly, the counts break the arithmetic,
                or the running sum differs from ``thread_token_usage``.
        """
        all_payload_fields = require_object(all_line_fields.get("payload"), "payload", line_number)
        self._require_one_thread(all_payload_fields, line_number)
        request_id = self._require_new_request_id(all_payload_fields, line_number)
        model = self._request_model(all_payload_fields, line_number)
        all_request_counts = read_usage_counts(
            all_payload_fields.get("usage"),
            ALL_CODEX_REQUIRED_USAGE_KEYS,
            ALL_CODEX_USAGE_KEYS,
            "payload.usage",
            line_number,
        )
        _require_request_arithmetic(all_request_counts, line_number)
        self._require_uniform_cache_write(all_request_counts, line_number)
        add_counts(self.all_running_counts, all_request_counts)
        all_thread_counts = read_usage_counts(
            all_payload_fields.get(CODEX_THREAD_SOURCE),
            ALL_CODEX_REQUIRED_USAGE_KEYS,
            ALL_CODEX_USAGE_KEYS,
            f"payload.{CODEX_THREAD_SOURCE}",
            line_number,
        )
        reconcile_counts(self.all_running_counts, all_thread_counts, f"line {line_number}: {CODEX_THREAD_SOURCE}")
        self.all_records.append(_record_from_counts(request_id, model, all_request_counts))


def _reconcile_session_totals(reader: _RolloutReader, exec_events_text: str | None) -> tuple[str, ...]:
    all_sources = [CODEX_THREAD_SOURCE]
    if reader.all_last_session_totals is not None:
        reconcile_counts(reader.all_running_counts, reader.all_last_session_totals, CODEX_COUNT_EVENT_SOURCE)
        all_sources.append(CODEX_COUNT_EVENT_SOURCE)
    if exec_events_text is not None:
        reconcile_counts(reader.all_running_counts, _read_exec_turn_totals(exec_events_text), CODEX_EXEC_SOURCE)
        all_sources.append(CODEX_EXEC_SOURCE)
    return tuple(all_sources)


def extract_codex_usage(rollout_text: str, exec_events_text: str | None) -> HarnessExtraction:
    """Reduce a rollout to one record per model request and reconcile its totals.

    Args:
        rollout_text: The rollout JSONL text.
        exec_events_text: The ``codex exec --json`` stdout of the same
            session, or None to skip that reconciliation.

    Returns:
        The records in rollout order with the summary fields.

    Raises:
        UsageExtractionRunFatal: A line is malformed, the counts break the
            arithmetic or a reconciliation, or no request line exists.
    """
    reader = _RolloutReader()
    all_line_readers: dict[object, Callable[[dict[str, object], int], None]] = {
        CODEX_TURN_CONTEXT_TYPE: reader.read_turn_context,
        CODEX_EVENT_LINE_TYPE: reader.read_event,
        CODEX_REQUEST_LINE_TYPE: reader.read_request,
    }
    for each_line_number, each_line_fields in iter_telemetry_objects(rollout_text):
        line_type = each_line_fields.get("type")
        line_reader = all_line_readers.get(line_type) if isinstance(line_type, str) else None
        if line_reader is not None:
            line_reader(each_line_fields, each_line_number)
    if not reader.all_records:
        raise UsageExtractionRunFatal("rollout has no token_usage_record lines")
    return HarnessExtraction(
        harness=CODEX_HARNESS,
        all_records=tuple(reader.all_records),
        has_final_generation_counts=True,
        is_cache_write_reported=reader.all_cache_write_presence == {True},
        all_reasoning_efforts=tuple(reader.all_reasoning_efforts),
        all_reconciliation_sources=_reconcile_session_totals(reader, exec_events_text),
    )


def main() -> int:
    """Run the command line.

    Returns:
        0 after both files are written, 1 when an input is unusable or a
        file cannot be written.
    """
    parser = argparse.ArgumentParser(description="Reduce a Codex CLI rollout to usage records.")
    parser.add_argument("rollout", type=Path, help="Codex rollout JSONL file.")
    parser.add_argument("--exec-events", type=Path, help="codex exec --json stdout of the same session.")
    parser.add_argument("--output", type=Path, required=True, help="Usage records JSONL file to write.")
    parser.add_argument("--summary", type=Path, required=True, help="Extraction summary JSON file to write.")
    parsed = parser.parse_args()
    logging.basicConfig(format="%(name)s: %(message)s", stream=sys.stderr)
    all_source_paths = [parsed.rollout] + ([parsed.exec_events] if parsed.exec_events is not None else [])
    try:
        refuse_overlapping_paths(all_source_paths, [parsed.output, parsed.summary])
        exec_events_text = read_transcript(parsed.exec_events) if parsed.exec_events is not None else None
        extraction = extract_codex_usage(read_transcript(parsed.rollout), exec_events_text=exec_events_text)
        write_extraction(extraction, parsed.output, parsed.summary)
    except UsageExtractionRunFatal as error:
        logger.error("%s: %s", parsed.rollout, error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
