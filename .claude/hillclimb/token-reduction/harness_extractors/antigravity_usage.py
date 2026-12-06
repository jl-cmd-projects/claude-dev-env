"""Reduce an Antigravity CLI stream to usage records and a summary.

The input is the stdout of ``agy -p ... --output-format stream-json``. The
``init`` event names the model, which for Antigravity carries the reasoning
effort as a suffix, such as ``claude-sonnet-5-5-high``. Each ``step_update``
event whose ``step_update`` holds a ``usage`` object is one model request,
keyed by its ``step_index``; a repeated index keeps the last snapshot at the
first position. Antigravity reports input without its cache reads and counts
thinking inside ``output_tokens``, so the record maps::

    message_id                   = "step-" + step_index
    input_tokens                 = input_tokens
    cache_creation_input_tokens  = 0, as the harness reports no cache write
    cache_read_input_tokens      = cache_read_tokens
    output_tokens                = output_tokens

A usage object fails when it lacks one of ``input_tokens``,
``output_tokens``, ``thinking_tokens``, ``cache_read_tokens`` and
``total_tokens``, holds any other key (telemetry drift), counts more thinking
than output, or reports ``total_tokens`` other than input plus output. The
stream must hold one ``init`` event before any usage, one ``result`` event,
and one ``conversation_id`` wherever an event names one. The per-request sums
of all five counts must equal the ``result`` event's ``usage``, the session
total. The summary sets ``cache_write_reported`` to ``false``, lists no reasoning
effort, and sets ``output_tokens_final`` to ``true``, because each step's usage
arrives once the step is done and the session total reconciles with them.

A session the launcher stopped at its turn or time cap can end before the
``result`` event. With ``--stopped`` such a stream still yields one record per
finished step, drops a last line the stop cut short, reconciles against
nothing, and sets ``stopped_before_result`` to ``true``, so the trial grades
as a fail with its tokens counted::

    ... step_update usage (step 1) ... step_update usage (step 3)   <- stream ends, no result
        ->  records step-1, step-3; reconciled_against []; stopped_before_result true

A stopped stream that still holds its ``result`` event reconciles as usual.
Without ``--stopped`` a stream with no ``result`` event fails.
An unusable input exits 1 before either output file is written, and a
failed write exits 1 and leaves both files as they were::

    python -m harness_extractors.antigravity_usage stream.jsonl --output records.jsonl --summary summary.json [--stopped]
"""

from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path

from extract_usage import UsageExtractionRunFatal, UsageRecord, read_transcript
from harness_extractors.config.constants import (
    ALL_ANTIGRAVITY_READ_EVENTS,
    ALL_ANTIGRAVITY_USAGE_KEYS,
    ANTIGRAVITY_CACHE_READ,
    ANTIGRAVITY_CONVERSATION_KEY,
    ANTIGRAVITY_HARNESS,
    ANTIGRAVITY_INIT_EVENT,
    ANTIGRAVITY_INPUT,
    ANTIGRAVITY_OUTPUT,
    ANTIGRAVITY_REQUEST_ID_PREFIX,
    ANTIGRAVITY_RESULT_EVENT,
    ANTIGRAVITY_RESULT_SOURCE,
    ANTIGRAVITY_THINKING,
    ANTIGRAVITY_TOTAL,
)
from harness_extractors.telemetry_lines import (
    HarnessExtraction,
    add_counts,
    iter_telemetry_objects,
    read_usage_counts,
    reconcile_counts,
    refuse_overlapping_paths,
    require_count,
    require_identifier,
    require_object,
    require_text,
    write_extraction,
)
from token_table_support.config.constants import LINE_TERMINATOR, TEXT_ENCODING

logger = logging.getLogger("antigravity_usage")


def _read_usage(candidate: object, field_path: str, line_number: int) -> dict[str, int]:
    all_counts = read_usage_counts(
        candidate,
        ALL_ANTIGRAVITY_USAGE_KEYS,
        frozenset(ALL_ANTIGRAVITY_USAGE_KEYS),
        field_path,
        line_number,
    )
    if all_counts[ANTIGRAVITY_THINKING] > all_counts[ANTIGRAVITY_OUTPUT]:
        raise UsageExtractionRunFatal(f"line {line_number}: {field_path} thinking_tokens exceed output_tokens")
    if all_counts[ANTIGRAVITY_TOTAL] != all_counts[ANTIGRAVITY_INPUT] + all_counts[ANTIGRAVITY_OUTPUT]:
        raise UsageExtractionRunFatal(
            f"line {line_number}: {field_path} total_tokens is not input_tokens plus output_tokens"
        )
    return all_counts


@dataclass
class _StreamReader:
    model: str | None = None
    conversation_identity: str | None = None
    all_session_totals: dict[str, int] | None = None
    all_counts_by_step: dict[int, dict[str, int]] = field(default_factory=dict)

    def _require_one_conversation(
        self, all_holder_fields: dict[str, object], field_path: str, line_number: int
    ) -> None:
        if ANTIGRAVITY_CONVERSATION_KEY not in all_holder_fields:
            return
        line_conversation = require_text(all_holder_fields[ANTIGRAVITY_CONVERSATION_KEY], field_path, line_number)
        if self.conversation_identity is not None and line_conversation != self.conversation_identity:
            raise UsageExtractionRunFatal(f"line {line_number}: {field_path} differs from an earlier event")
        self.conversation_identity = line_conversation

    def _read_init(self, all_body_fields: dict[str, object], line_number: int) -> None:
        if self.model is not None:
            raise UsageExtractionRunFatal(f"line {line_number}: a second init event")
        self.model = require_identifier(all_body_fields.get("model"), "init.model", line_number)

    def _read_session_total(self, all_body_fields: dict[str, object], line_number: int) -> None:
        if self.all_session_totals is not None:
            raise UsageExtractionRunFatal(f"line {line_number}: a second result event")
        self.all_session_totals = _read_usage(all_body_fields.get("usage"), "result.usage", line_number)

    def _read_step(self, all_body_fields: dict[str, object], line_number: int) -> None:
        if "usage" not in all_body_fields:
            return
        if self.model is None:
            raise UsageExtractionRunFatal(f"line {line_number}: step usage arrives before the init event")
        step_index = require_count(all_body_fields, "step_index", "step_update", line_number)
        self.all_counts_by_step[step_index] = _read_usage(all_body_fields["usage"], "step_update.usage", line_number)

    def read_event(self, all_event_fields: dict[str, object], line_number: int) -> None:
        """Check one stream event's conversation and keep its model, step usage or session total.

        Args:
            all_event_fields: One decoded stream line.
            line_number: One-based line number for failure messages.

        Raises:
            UsageExtractionRunFatal: The event body is not an object, a field
                is malformed, an event repeats, usage precedes the init event,
                or a second conversation appears.
        """
        event_name = all_event_fields.get("event")
        if event_name not in ALL_ANTIGRAVITY_READ_EVENTS:
            return
        all_body_fields = require_object(all_event_fields.get(event_name), str(event_name), line_number)
        self._require_one_conversation(all_event_fields, ANTIGRAVITY_CONVERSATION_KEY, line_number)
        self._require_one_conversation(all_body_fields, f"{event_name}.{ANTIGRAVITY_CONVERSATION_KEY}", line_number)
        if event_name == ANTIGRAVITY_INIT_EVENT:
            self._read_init(all_body_fields, line_number)
        elif event_name == ANTIGRAVITY_RESULT_EVENT:
            self._read_session_total(all_body_fields, line_number)
        else:
            self._read_step(all_body_fields, line_number)


def _records_from_steps(model: str, all_counts_by_step: dict[int, dict[str, int]]) -> tuple[UsageRecord, ...]:
    return tuple(
        UsageRecord(
            message_id=f"{ANTIGRAVITY_REQUEST_ID_PREFIX}{each_step_index}",
            model=model,
            uncached_input_tokens=each_counts[ANTIGRAVITY_INPUT],
            cache_write_tokens=0,
            cache_read_tokens=each_counts[ANTIGRAVITY_CACHE_READ],
            generated_tokens=each_counts[ANTIGRAVITY_OUTPUT],
        )
        for each_step_index, each_counts in all_counts_by_step.items()
    )


def _whole_lines(stream_text: str) -> str:
    last_terminator_index = stream_text.rfind(LINE_TERMINATOR)
    return stream_text[: last_terminator_index + 1]


def read_antigravity_stream(stream_path: Path, was_stopped: bool) -> str:
    """Read a stream file as strict UTF-8, dropping the last line a stop cut short.

    ::

        init line, line ending, half a step_update line   stopped      ->  the init line and its line ending
        the same bytes                                    not stopped  ->  the whole text

    The cut can fall inside a character, so the bytes after the last line
    ending are dropped before the text is decoded.

    Args:
        stream_path: The ``agy --output-format stream-json`` stdout file.
        was_stopped: The launcher stopped the session at its turn or time cap.

    Returns:
        The decoded text.

    Raises:
        UsageExtractionRunFatal: The file cannot be read or is not UTF-8.
    """
    if not was_stopped:
        return read_transcript(stream_path)
    try:
        stream_bytes = stream_path.read_bytes()
        line_terminator_bytes = LINE_TERMINATOR.encode(TEXT_ENCODING)
        whole_line_bytes = stream_bytes[: stream_bytes.rfind(line_terminator_bytes) + 1]
        return whole_line_bytes.decode(TEXT_ENCODING)
    except (OSError, UnicodeDecodeError) as error:
        raise UsageExtractionRunFatal(f"cannot read {stream_path}: {error}") from error


def extract_antigravity_usage(stream_text: str, was_stopped: bool = False) -> HarnessExtraction:
    """Reduce a stream to one record per model step and reconcile it with the session total.

    Args:
        stream_text: The stream-json stdout text.
        was_stopped: The launcher stopped the session at its turn or time cap,
            so the stream may end without a ``result`` event or with a cut line.

    Returns:
        The records in first-occurrence order with the summary fields. A
        stopped stream with no ``result`` event reconciles against nothing and
        is marked ``is_stopped_before_session_total``.

    Raises:
        UsageExtractionRunFatal: A line is malformed, an event repeats or is
            missing, the counts break the arithmetic, or the sums differ from
            the ``result`` event's usage.
    """
    reader = _StreamReader()
    readable_text = _whole_lines(stream_text) if was_stopped else stream_text
    for each_line_number, each_event_fields in iter_telemetry_objects(readable_text):
        reader.read_event(each_event_fields, each_line_number)
    if not reader.all_counts_by_step or reader.model is None:
        raise UsageExtractionRunFatal("stream has no step_update usage")
    is_stopped_before_session_total = was_stopped and reader.all_session_totals is None
    if reader.all_session_totals is not None:
        all_summed_counts: dict[str, int] = {}
        for each_step_counts in reader.all_counts_by_step.values():
            add_counts(all_summed_counts, each_step_counts)
        reconcile_counts(all_summed_counts, reader.all_session_totals, ANTIGRAVITY_RESULT_SOURCE)
    elif not is_stopped_before_session_total:
        raise UsageExtractionRunFatal("stream has no result event, so no session total to reconcile against")
    return HarnessExtraction(
        harness=ANTIGRAVITY_HARNESS,
        all_records=_records_from_steps(reader.model, reader.all_counts_by_step),
        has_final_generation_counts=True,
        is_cache_write_reported=False,
        all_reasoning_efforts=(),
        all_reconciliation_sources=() if is_stopped_before_session_total else (ANTIGRAVITY_RESULT_SOURCE,),
        is_stopped_before_session_total=is_stopped_before_session_total,
    )


def main() -> int:
    """Run the command line.

    Returns:
        0 after both files are written, 1 when the stream is unusable or a
        file cannot be written.
    """
    parser = argparse.ArgumentParser(description="Reduce an Antigravity CLI stream-json run to usage records.")
    parser.add_argument("stream", type=Path, help="agy --output-format stream-json stdout file.")
    parser.add_argument("--output", type=Path, required=True, help="Usage records JSONL file to write.")
    parser.add_argument("--summary", type=Path, required=True, help="Extraction summary JSON file to write.")
    parser.add_argument(
        "--stopped",
        action="store_true",
        help="The launcher stopped the session at its turn or time cap, so the stream may end before its result.",
    )
    parsed = parser.parse_args()
    logging.basicConfig(format="%(name)s: %(message)s", stream=sys.stderr)
    try:
        refuse_overlapping_paths([parsed.stream], [parsed.output, parsed.summary])
        stream_text = read_antigravity_stream(parsed.stream, parsed.stopped)
        extraction = extract_antigravity_usage(stream_text, parsed.stopped)
        write_extraction(extraction, parsed.output, parsed.summary)
    except UsageExtractionRunFatal as error:
        logger.error("%s: %s", parsed.stream, error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
