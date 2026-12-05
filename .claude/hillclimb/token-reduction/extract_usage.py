"""Reduce a Claude Code transcript or stream-json file to usage records.

Keeps assistant requests, sidechains included, and drops ``<synthetic>``
placeholders. Lines sharing a ``message.id`` collapse to the last snapshot at
the first position. Input is strict UTF-8 split on ``"\\n"`` only, with one
trailing ``"\\r"`` removed per line, so a lone interior ``"\\r"`` fails. JSON
objects may not repeat a key. Ids and models follow the identifier grammar and
token bound in ``token_table_support.config.constants``, the same ones the
table builder enforces, and one id keeps one model. Output is ASCII JSON,
written through a sibling temporary file and ``os.replace`` with the process
umask applied, and never onto the transcript. A bad line or a failed write
exits 1 and leaves any prior output file unchanged::

    in   {"type": "assistant", "message": {"id": "msg_a", "model": "m", "content": [...],
          "usage": {"input_tokens": 2, "cache_creation_input_tokens": 9,
                    "cache_read_input_tokens": 0, "output_tokens": 1}}}
    in   same msg_a line with "output_tokens": 8
    out  {"message_id": "msg_a", "model": "m", "input_tokens": 2,
          "cache_creation_input_tokens": 9, "cache_read_input_tokens": 0, "output_tokens": 8}
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from token_table_support.config.constants import (
    CARRIAGE_RETURN,
    IDENTIFIER_PATTERN,
    IDENTIFIER_RULE,
    LINE_TERMINATOR,
    MAXIMUM_TOKEN_COUNT,
    NEW_FILE_MODE_BEFORE_UMASK,
    TEXT_ENCODING,
)
from token_table_support.strict_json import decode_strict_json

logger = logging.getLogger("extract_usage")


class UsageExtractionRunFatal(ValueError):
    """Stop the whole extraction when a transcript line cannot be used safely."""


@dataclass(frozen=True)
class UsageRecord:
    message_id: str
    model: str
    uncached_input_tokens: int
    cache_write_tokens: int
    cache_read_tokens: int
    generated_tokens: int

    def to_json_line(self) -> str:
        """Render the record with the contract's six keys in contract order.

        Returns:
            One JSON object on one line, with no line ending.
        """
        return json.dumps(
            {
                "message_id": self.message_id,
                "model": self.model,
                "input_tokens": self.uncached_input_tokens,
                "cache_creation_input_tokens": self.cache_write_tokens,
                "cache_read_input_tokens": self.cache_read_tokens,
                "output_tokens": self.generated_tokens,
            },
            ensure_ascii=True,
        )


def _require_object(candidate: object, field_name: str, line_number: int) -> dict[str, object]:
    if not isinstance(candidate, dict):
        raise UsageExtractionRunFatal(f"line {line_number}: {field_name} must be an object")
    return candidate


def _require_label(all_message_fields: dict[str, object], field_name: str, line_number: int) -> str:
    candidate = all_message_fields.get(field_name)
    if not isinstance(candidate, str) or not candidate:
        raise UsageExtractionRunFatal(f"line {line_number}: message.{field_name} must be a nonempty string")
    return candidate


def _require_grammar(label: str, field_name: str, line_number: int) -> str:
    if IDENTIFIER_PATTERN.fullmatch(label) is None:
        raise UsageExtractionRunFatal(f"line {line_number}: message.{field_name} must match {IDENTIFIER_RULE}")
    return label


def _require_count(all_usage_fields: dict[str, object], field_name: str, line_number: int) -> int:
    if field_name not in all_usage_fields:
        raise UsageExtractionRunFatal(f"line {line_number}: usage.{field_name} is missing")
    candidate = all_usage_fields[field_name]
    if isinstance(candidate, bool) or not isinstance(candidate, int) or candidate < 0:
        raise UsageExtractionRunFatal(f"line {line_number}: usage.{field_name} must be a nonnegative integer")
    if candidate > MAXIMUM_TOKEN_COUNT:
        raise UsageExtractionRunFatal(f"line {line_number}: usage.{field_name} exceeds {MAXIMUM_TOKEN_COUNT}")
    return candidate


def parse_record(all_envelope_fields: dict[str, object], line_number: int) -> UsageRecord | None:
    """Read the usage record of one assistant envelope.

    Args:
        all_envelope_fields: One decoded transcript line whose type is assistant.
        line_number: One-based line number, for failure messages.

    Returns:
        The record, or None for a ``<synthetic>`` API-error placeholder.

    Raises:
        UsageExtractionRunFatal: The message, its id, its model, its usage, or a
            token count is missing, malformed, or out of bounds.
    """
    all_message_fields = _require_object(all_envelope_fields.get("message"), "message", line_number)
    model = _require_label(all_message_fields, "model", line_number)
    if model == "<synthetic>":
        return None
    _require_grammar(model, "model", line_number)
    message_id = _require_grammar(_require_label(all_message_fields, "id", line_number), "id", line_number)
    if "usage" not in all_message_fields:
        raise UsageExtractionRunFatal(f"line {line_number}: message.usage is missing")
    all_usage_fields = _require_object(all_message_fields["usage"], "message.usage", line_number)
    return UsageRecord(
        message_id=message_id,
        model=model,
        uncached_input_tokens=_require_count(all_usage_fields, "input_tokens", line_number),
        cache_write_tokens=_require_count(all_usage_fields, "cache_creation_input_tokens", line_number),
        cache_read_tokens=_require_count(all_usage_fields, "cache_read_input_tokens", line_number),
        generated_tokens=_require_count(all_usage_fields, "output_tokens", line_number),
    )


def extract_records(transcript_text: str) -> list[UsageRecord]:
    """Reduce transcript text to one record per distinct message id.

    Args:
        transcript_text: The full JSONL text of a transcript or stream-json run.

    Returns:
        Records in first-occurrence order, each holding its id's last snapshot.

    Raises:
        UsageExtractionRunFatal: A line is malformed, one id carries two
            models, or no record remains.
    """
    records_by_message_id: dict[str, UsageRecord] = {}
    for each_line_number, each_framed_line in enumerate(transcript_text.split(LINE_TERMINATOR), start=1):
        each_line = each_framed_line.removesuffix(CARRIAGE_RETURN)
        if not each_line.strip(" \t"):
            continue
        try:
            decoded_line = decode_strict_json(each_line)
        except json.JSONDecodeError as error:
            raise UsageExtractionRunFatal(f"line {each_line_number}: malformed JSON: {error.msg}") from error
        except ValueError as error:
            raise UsageExtractionRunFatal(f"line {each_line_number}: unusable JSON: {error}") from error
        all_envelope_fields = _require_object(decoded_line, "transcript line", each_line_number)
        if all_envelope_fields.get("type") != "assistant":
            continue
        record = parse_record(all_envelope_fields, each_line_number)
        if record is None:
            continue
        earlier_record = records_by_message_id.get(record.message_id)
        if earlier_record is not None and earlier_record.model != record.model:
            raise UsageExtractionRunFatal(
                f"line {each_line_number}: message.id {record.message_id} seen with models "
                f"{earlier_record.model} and {record.model}"
            )
        records_by_message_id[record.message_id] = record
    if not records_by_message_id:
        raise UsageExtractionRunFatal("transcript has no assistant usage records")
    return list(records_by_message_id.values())


def render_records(all_records: list[UsageRecord]) -> str:
    """Render records as JSONL.

    Args:
        all_records: Records in the order to write.

    Returns:
        One line per record, each ending with a newline.
    """
    return "".join(each_record.to_json_line() + "\n" for each_record in all_records)


def _process_umask() -> int:
    current_umask = os.umask(0)
    os.umask(current_umask)
    return current_umask


def write_records_file(records_text: str, records_path: Path) -> None:
    """Replace the records file with the records text in one step.

    Args:
        records_text: The complete JSONL text to write.
        records_path: The records file to create or replace. It ends with mode
            0o666 less the process umask.

    Raises:
        UsageExtractionRunFatal: Encoding, writing, or replacing failed; no
            temporary file remains and any prior records file is unchanged.
    """
    try:
        records_bytes = records_text.encode("ascii")
    except UnicodeEncodeError as error:
        raise UsageExtractionRunFatal(f"cannot encode records: {error}") from error
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=records_path.parent, prefix=f".{records_path.name}.", delete=False
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            if hasattr(os, "fchmod"):
                os.fchmod(
                    temporary_file.fileno(), NEW_FILE_MODE_BEFORE_UMASK & ~_process_umask()
                )
            temporary_file.write(records_bytes)
        os.replace(temporary_path, records_path)
    except OSError as error:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise UsageExtractionRunFatal(f"cannot write {records_path}: {error}") from error


def _refuse_records_path_on_transcript(transcript_path: Path, records_path: Path) -> None:
    try:
        is_same_path = transcript_path.resolve() == records_path.resolve()
        if not is_same_path and transcript_path.exists() and records_path.exists():
            is_same_path = os.path.samefile(transcript_path, records_path)
    except OSError as error:
        raise UsageExtractionRunFatal(f"cannot compare {transcript_path} with {records_path}: {error}") from error
    if is_same_path:
        raise UsageExtractionRunFatal(f"--output {records_path} is the transcript itself")


def read_transcript(transcript_path: Path) -> str:
    """Read a transcript as strict UTF-8 with every line ending left in place.

    Args:
        transcript_path: Transcript or stream-json JSONL file.

    Returns:
        The decoded text, carriage returns included.

    Raises:
        UsageExtractionRunFatal: The file cannot be read or is not UTF-8.
    """
    try:
        return transcript_path.read_bytes().decode(TEXT_ENCODING)
    except (OSError, UnicodeDecodeError) as error:
        raise UsageExtractionRunFatal(f"cannot read {transcript_path}: {error}") from error


def main() -> int:
    """Run the command line.

    Returns:
        0 after the records file is written, 1 when the transcript is unusable
        or the records file cannot be written.
    """
    parser = argparse.ArgumentParser(description="Reduce a transcript to usage records.")
    parser.add_argument("transcript", type=Path, help="Transcript or stream-json JSONL file.")
    parser.add_argument("--output", type=Path, required=True, help="Usage records JSONL file to write.")
    parsed = parser.parse_args()
    logging.basicConfig(format="%(name)s: %(message)s", stream=sys.stderr)
    try:
        _refuse_records_path_on_transcript(parsed.transcript, parsed.output)
        records_text = render_records(extract_records(read_transcript(parsed.transcript)))
        write_records_file(records_text, parsed.output)
    except UsageExtractionRunFatal as error:
        logger.error("%s: %s", parsed.transcript, error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
