"""Frame and validate harness telemetry lines, reconcile sums, and write records and a summary.

Framing, strict JSON, the identifier grammar, the token bound, the record
shape and the atomic write all come from ``extract_usage.py`` and
``token_table_support``, so a records file an extractor here writes loads in
the table builder unchanged. Each extractor also writes a one-line summary
that names the harness, whether output counts are final, whether the harness
reports a cache-write count, the request count, the models and reasoning
efforts the telemetry names, the session totals each request sum was
reconciled against, and the summed contract totals.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from extract_usage import (
    UsageExtractionRunFatal,
    UsageRecord,
    render_records,
    write_records_file,
)
from token_table_support.config.constants import (
    CARRIAGE_RETURN,
    IDENTIFIER_PATTERN,
    IDENTIFIER_RULE,
    LINE_TERMINATOR,
    MAXIMUM_TOKEN_COUNT,
)
from token_table_support.strict_json import decode_strict_json

from harness_extractors.config.constants import SUMMARY_TOTAL_KEYS


@dataclass(frozen=True)
class HarnessExtraction:
    harness: str
    all_records: tuple[UsageRecord, ...]
    is_output_final: bool
    is_cache_write_reported: bool
    all_reasoning_efforts: tuple[str, ...]
    all_reconciliation_sources: tuple[str, ...]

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
        all_totals = dict(zip(SUMMARY_TOTAL_KEYS, all_summed_columns, strict=True))
        summary = {
            "harness": self.harness,
            "output_tokens_final": self.is_output_final,
            "cache_write_reported": self.is_cache_write_reported,
            "request_count": len(self.all_records),
            "models": list(all_models),
            "reasoning_efforts": list(self.all_reasoning_efforts),
            "reconciled_against": list(self.all_reconciliation_sources),
            "totals": all_totals,
        }
        return json.dumps(summary, ensure_ascii=True) + LINE_TERMINATOR


def iter_telemetry_objects(
    telemetry_text: str,
) -> Iterator[tuple[int, dict[str, object]]]:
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
        yield (
            each_line_number,
            require_object(decoded_line, "telemetry line", each_line_number),
        )


def require_object(candidate: object, field_path: str, line_number: int) -> dict[str, object]:
    """Return the candidate when it is a JSON object.

    Raises:
        UsageExtractionRunFatal: The candidate is not an object.
    """
    if not isinstance(candidate, dict):
        raise UsageExtractionRunFatal(f"line {line_number}: {field_path} must be an object")
    return candidate


def require_text(candidate: object, field_path: str, line_number: int) -> str:
    """Return the candidate when it is a nonempty string.

    Raises:
        UsageExtractionRunFatal: The candidate is not a nonempty string.
    """
    if not isinstance(candidate, str) or not candidate:
        raise UsageExtractionRunFatal(f"line {line_number}: {field_path} must be a nonempty string")
    return candidate


def require_identifier(candidate: object, field_path: str, line_number: int) -> str:
    """Return the candidate when it is a string matching the shared identifier grammar.

    Raises:
        UsageExtractionRunFatal: The candidate is not a string, or breaks the grammar.
    """
    label = require_text(candidate, field_path, line_number)
    if IDENTIFIER_PATTERN.fullmatch(label) is None:
        raise UsageExtractionRunFatal(f"line {line_number}: {field_path} must match {IDENTIFIER_RULE}")
    return label


def require_count(all_fields: Mapping[str, object], field_name: str, field_path: str, line_number: int) -> int:
    """Return one token count when it is a nonnegative integer within the shared bound.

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
    all_counts = {
        each_key: require_count(all_usage_fields, each_key, field_path, line_number) for each_key in all_required_keys
    }
    for each_key in sorted(all_allowed_keys - set(all_counts)):
        if each_key in all_usage_fields:
            all_counts[each_key] = require_count(all_usage_fields, each_key, field_path, line_number)
    return all_counts


def add_counts(all_running_counts: dict[str, int], all_request_counts: Mapping[str, int]) -> None:
    """Add one request's counts into the running sums, key by key."""
    for each_key, each_count in all_request_counts.items():
        all_running_counts[each_key] = all_running_counts.get(each_key, 0) + each_count


def reconcile_counts(
    all_summed_counts: Mapping[str, int],
    all_reported_counts: Mapping[str, int],
    source_name: str,
) -> None:
    """Require every count a session total reports to equal the per-request sum.

    Args:
        all_summed_counts: Per-request counts summed key by key.
        all_reported_counts: The session total the telemetry reports.
        source_name: Names the total in the failure message.

    Raises:
        UsageExtractionRunFatal: A reported count differs from its sum.
    """
    for each_key in sorted(all_reported_counts):
        summed_count = all_summed_counts.get(each_key, 0)
        if summed_count != all_reported_counts[each_key]:
            raise UsageExtractionRunFatal(
                f"{source_name}: {each_key} is {all_reported_counts[each_key]},"
                f" but the per-request counts sum to {summed_count}"
            )


def refuse_overlapping_paths(all_input_paths: Iterable[Path], all_output_paths: Iterable[Path]) -> None:
    """Refuse an output path that names an input or another output.

    Raises:
        UsageExtractionRunFatal: Two paths resolve to one file, or a path
            cannot be compared.
    """
    all_inputs = list(all_input_paths)
    all_outputs = list(all_output_paths)
    for each_output_index, each_output in enumerate(all_outputs):
        for each_other in all_inputs + all_outputs[:each_output_index]:
            try:
                is_same_path = each_output.resolve() == each_other.resolve()
                if not is_same_path and each_output.exists() and each_other.exists():
                    is_same_path = os.path.samefile(each_output, each_other)
            except OSError as error:
                raise UsageExtractionRunFatal(f"cannot compare {each_output} with {each_other}: {error}") from error
            if is_same_path:
                raise UsageExtractionRunFatal(f"output {each_output} is the same file as {each_other}")


def write_extraction(extraction: HarnessExtraction, records_path: Path, summary_path: Path) -> None:
    """Write the records file, then the summary file, each through its own atomic replace.

    Raises:
        UsageExtractionRunFatal: Either file cannot be encoded or written.
    """
    write_records_file(render_records(list(extraction.all_records)), records_path)
    write_records_file(extraction.summary_line(), summary_path)
