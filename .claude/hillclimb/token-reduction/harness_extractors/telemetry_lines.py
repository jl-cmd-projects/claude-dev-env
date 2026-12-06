"""Frame and validate harness telemetry lines, reconcile sums, and write records and a summary.

Framing, strict JSON, the identifier grammar, the token bound, the record
shape and the atomic write come from ``extract_usage.py`` and
``token_table_support``, so the table builder loads every records file::

    records  {"message_id": "resp_a", "model": "m", "input_tokens": 9, "cache_creation_input_tokens": 0,
              "cache_read_input_tokens": 3, "output_tokens": 2}
    summary  {"harness": "codex-cli", "output_tokens_final": true, "cache_write_reported": true,
              "request_count": 1, "models": ["m"], "reasoning_efforts": ["high"],
              "reconciled_against": ["thread_token_usage"], "stopped_before_result": false,
              "totals": {...the summed record counts...}}

``stopped_before_result`` is ``true`` only for a session the launcher stopped at
a cap before the harness wrote its session total. Its records hold every
request the stream finished, and nothing reconciles them. The smoke reads a
``turn-cap`` trial this way and grades it as a fail.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

from extract_usage import (
    UsageExtractionRunFatal,
    UsageRecord,
    render_records,
    write_records_file,
)
from harness_extractors.config.constants import ALL_SUMMARY_TOTAL_KEYS, PATH_PAIR_SIZE
from token_table_support.config.constants import (
    CARRIAGE_RETURN,
    IDENTIFIER_PATTERN,
    IDENTIFIER_RULE,
    LINE_TERMINATOR,
    MAXIMUM_TOKEN_COUNT,
)
from token_table_support.strict_json import decode_strict_json


@dataclass(frozen=True)
class HarnessExtraction:
    harness: str
    all_records: tuple[UsageRecord, ...]
    has_final_generation_counts: bool
    is_cache_write_reported: bool
    all_reasoning_efforts: tuple[str, ...]
    all_reconciliation_sources: tuple[str, ...]
    is_stopped_before_session_total: bool = False

    def summary_line(self) -> str:
        """Render the extraction summary as one ASCII JSON object.

        Returns:
            The summary with its newline.
        """
        all_models = tuple(dict.fromkeys(each_record.model for each_record in self.all_records))
        all_summed_columns = (
            sum(each_record.uncached_input_tokens for each_record in self.all_records),
            sum(each_record.cache_write_tokens for each_record in self.all_records),
            sum(each_record.cache_read_tokens for each_record in self.all_records),
            sum(each_record.generated_tokens for each_record in self.all_records),
        )
        summary = {
            "harness": self.harness,
            "output_tokens_final": self.has_final_generation_counts,
            "cache_write_reported": self.is_cache_write_reported,
            "request_count": len(self.all_records),
            "models": list(all_models),
            "reasoning_efforts": list(self.all_reasoning_efforts),
            "reconciled_against": list(self.all_reconciliation_sources),
            "stopped_before_result": self.is_stopped_before_session_total,
            "totals": dict(zip(ALL_SUMMARY_TOTAL_KEYS, all_summed_columns, strict=True)),
        }
        return json.dumps(summary, ensure_ascii=True) + LINE_TERMINATOR


def iter_telemetry_objects(telemetry_text: str) -> Iterator[tuple[int, dict[str, object]]]:
    """Decode each nonblank line of a JSONL telemetry text as one strict JSON object.

    Args:
        telemetry_text: The full text, split on ``"\\n"`` with one trailing
            ``"\\r"`` removed per line.

    Yields:
        The one-based line number and the decoded object.

    Raises:
        UsageExtractionRunFatal: A line is not JSON, repeats a key, nests past
            the recursion limit, or is not an object.
    """
    for each_line_number, each_framed_line in enumerate(telemetry_text.split(LINE_TERMINATOR), start=1):
        each_line = each_framed_line.removesuffix(CARRIAGE_RETURN)
        if not each_line.strip(" \t"):
            continue
        try:
            decoded_line = decode_strict_json(each_line)
        except json.JSONDecodeError as error:
            raise UsageExtractionRunFatal(f"line {each_line_number}: malformed JSON: {error.msg}") from error
        except ValueError as error:
            raise UsageExtractionRunFatal(f"line {each_line_number}: unusable JSON: {error}") from error
        yield each_line_number, require_object(decoded_line, "telemetry line", each_line_number)


def require_object(candidate: object, field_path: str, line_number: int) -> dict[str, object]:
    """Return the candidate when it is a JSON object.

    Args:
        candidate: The decoded value.
        field_path: Dotted path for the failure message.
        line_number: One-based line number for the failure message.

    Returns:
        The candidate.

    Raises:
        UsageExtractionRunFatal: The candidate is not an object.
    """
    if not isinstance(candidate, dict):
        raise UsageExtractionRunFatal(f"line {line_number}: {field_path} must be an object")
    return candidate


def require_text(candidate: object, field_path: str, line_number: int) -> str:
    """Return the candidate when it is a nonempty string.

    Args:
        candidate: The decoded value.
        field_path: Dotted path for the failure message.
        line_number: One-based line number for the failure message.

    Returns:
        The candidate.

    Raises:
        UsageExtractionRunFatal: The candidate is not a nonempty string.
    """
    if not isinstance(candidate, str) or not candidate:
        raise UsageExtractionRunFatal(f"line {line_number}: {field_path} must be a nonempty string")
    return candidate


def require_identifier(candidate: object, field_path: str, line_number: int) -> str:
    """Return the candidate when it is a string in the shared identifier grammar.

    Args:
        candidate: The decoded value.
        field_path: Dotted path for the failure message.
        line_number: One-based line number for the failure message.

    Returns:
        The candidate.

    Raises:
        UsageExtractionRunFatal: The candidate is not a nonempty string, or
            breaks the grammar.
    """
    label = require_text(candidate, field_path, line_number)
    if IDENTIFIER_PATTERN.fullmatch(label) is None:
        raise UsageExtractionRunFatal(f"line {line_number}: {field_path} must match {IDENTIFIER_RULE}")
    return label


def require_count(all_fields: Mapping[str, object], field_name: str, field_path: str, line_number: int) -> int:
    """Return one token count when it is a nonnegative integer within the shared bound.

    Args:
        all_fields: The object that holds the count.
        field_name: The count's key.
        field_path: Dotted path of the object for the failure message.
        line_number: One-based line number for the failure message.

    Returns:
        The count.

    Raises:
        UsageExtractionRunFatal: The count is missing, not an integer, a
            boolean, negative, or above ``MAXIMUM_TOKEN_COUNT``.
    """
    if field_name not in all_fields:
        raise UsageExtractionRunFatal(f"line {line_number}: {field_path}.{field_name} is missing")
    candidate = all_fields[field_name]
    if isinstance(candidate, bool) or not isinstance(candidate, int) or candidate < 0:
        raise UsageExtractionRunFatal(f"line {line_number}: {field_path}.{field_name} must be a nonnegative integer")
    if candidate > MAXIMUM_TOKEN_COUNT:
        raise UsageExtractionRunFatal(f"line {line_number}: {field_path}.{field_name} exceeds {MAXIMUM_TOKEN_COUNT}")
    return candidate


def read_usage_counts(
    candidate: object,
    all_required_keys: Iterable[str],
    all_allowed_keys: frozenset[str],
    field_path: str,
    line_number: int,
) -> dict[str, int]:
    """Read a usage object that holds only known count keys.

    Args:
        candidate: The decoded usage value.
        all_required_keys: Keys that must be present.
        all_allowed_keys: Every key the harness is known to write; any other
            key is telemetry drift and fails the line.
        field_path: Dotted path for failure messages.
        line_number: One-based line number for failure messages.

    Returns:
        Each present key with its count.

    Raises:
        UsageExtractionRunFatal: The value is not an object, holds an unknown
            key, lacks a required key, or holds a bad count.
    """
    all_usage_fields = require_object(candidate, field_path, line_number)
    all_unknown_keys = sorted(set(all_usage_fields) - all_allowed_keys)
    if all_unknown_keys:
        raise UsageExtractionRunFatal(f"line {line_number}: {field_path} holds unknown keys {all_unknown_keys}")
    all_present_keys = set(all_required_keys) | set(all_usage_fields)
    return {
        each_key: require_count(all_usage_fields, each_key, field_path, line_number)
        for each_key in sorted(all_present_keys)
    }


def add_counts(all_running_counts: dict[str, int], all_request_counts: Mapping[str, int]) -> None:
    """Add one request's counts into the running sums, key by key.

    Args:
        all_running_counts: The sums so far, updated in place.
        all_request_counts: The counts to add.
    """
    for each_key, each_count in all_request_counts.items():
        all_running_counts[each_key] = all_running_counts.get(each_key, 0) + each_count


def reconcile_counts(
    all_summed_counts: Mapping[str, int], all_reported_counts: Mapping[str, int], source_name: str
) -> None:
    """Require every count a session total reports to equal the per-request sum.

    Args:
        all_summed_counts: Per-request counts summed key by key.
        all_reported_counts: The session total the telemetry reports.
        source_name: Names the total in the failure message.

    Raises:
        UsageExtractionRunFatal: A reported count differs from its sum; the
            first differing key in sorted order is named.
    """
    for each_key in sorted(all_reported_counts):
        summed_count = all_summed_counts.get(each_key, 0)
        if summed_count != all_reported_counts[each_key]:
            raise UsageExtractionRunFatal(
                f"{source_name}: {each_key} is {all_reported_counts[each_key]},"
                f" but the per-request counts sum to {summed_count}"
            )


def _is_same_file(first_path: Path, second_path: Path) -> bool:
    try:
        if first_path.resolve() == second_path.resolve():
            return True
        return first_path.exists() and second_path.exists() and os.path.samefile(first_path, second_path)
    except OSError as error:
        raise UsageExtractionRunFatal(f"cannot compare {first_path} with {second_path}: {error}") from error


def refuse_overlapping_paths(all_source_paths: Iterable[Path], all_destination_paths: Iterable[Path]) -> None:
    """Refuse a destination path that names a source or another destination.

    Args:
        all_source_paths: Telemetry files the command reads.
        all_destination_paths: Files the command writes.

    Raises:
        UsageExtractionRunFatal: A destination and another path resolve to
            one file, or two paths cannot be compared.
    """
    all_sources = list(all_source_paths)
    all_destinations = list(all_destination_paths)
    all_pairs = [
        (each_destination, each_source) for each_destination in all_destinations for each_source in all_sources
    ]
    all_pairs.extend(combinations(all_destinations, PATH_PAIR_SIZE))
    for each_destination, each_other_path in all_pairs:
        if _is_same_file(each_destination, each_other_path):
            raise UsageExtractionRunFatal(f"{each_destination} and {each_other_path} are the same file")


def _read_prior_bytes(file_path: Path) -> bytes | None:
    try:
        return file_path.read_bytes() if file_path.exists() else None
    except OSError as error:
        raise UsageExtractionRunFatal(f"cannot read {file_path} before replacing it: {error}") from error


def _restore_prior_bytes(file_path: Path, prior_bytes: bytes | None) -> None:
    if prior_bytes is None:
        file_path.unlink(missing_ok=True)
        return
    restore_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=file_path.parent, prefix=f".{file_path.name}.", delete=False
        ) as restore_file:
            restore_path = Path(restore_file.name)
            restore_file.write(prior_bytes)
        os.replace(restore_path, file_path)
    except OSError:
        if restore_path is not None:
            restore_path.unlink(missing_ok=True)
        raise


def write_extraction(extraction: HarnessExtraction, records_path: Path, summary_path: Path) -> None:
    """Write the records file, then the summary file, so both change or neither does.

    Each file is written through a temporary file and ``os.replace``. When the
    summary write fails, the records file goes back to its prior bytes, or is
    removed when it did not exist, so new records never sit beside an old
    summary.

    Args:
        extraction: The records and summary fields to write.
        records_path: The records JSONL file to create or replace.
        summary_path: The summary file to create or replace.

    Raises:
        UsageExtractionRunFatal: A file cannot be read, encoded or written, or
            the records file cannot be put back after a failed summary write.
    """
    prior_records_bytes = _read_prior_bytes(records_path)
    write_records_file(render_records(list(extraction.all_records)), records_path)
    try:
        write_records_file(extraction.summary_line(), summary_path)
    except UsageExtractionRunFatal:
        try:
            _restore_prior_bytes(records_path, prior_records_bytes)
        except OSError as restore_error:
            raise UsageExtractionRunFatal(
                f"cannot write {summary_path}, and cannot put {records_path} back: {restore_error}"
            ) from restore_error
        raise
