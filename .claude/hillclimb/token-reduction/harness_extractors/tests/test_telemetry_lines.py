"""Check the shared framing, count checks, reconciliation, path refusal and summary of the harness extractors."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from extract_usage import UsageExtractionRunFatal, UsageRecord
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
from token_table_support.config.constants import MAXIMUM_TOKEN_COUNT

PRIOR_RECORDS_BYTES = b"prior records \xff\n"
ALL_ALLOWED_KEYS = frozenset({"input_tokens", "output_tokens", "optional_tokens"})


def _sample_extraction() -> HarnessExtraction:
    return HarnessExtraction(
        harness="sample-harness",
        all_records=(
            UsageRecord("req-1", "model-a", 10, 0, 5, 2),
            UsageRecord("req-2", "model-b", 1, 3, 7, 4),
            UsageRecord("req-3", "model-a", 2, 0, 0, 1),
        ),
        has_final_generation_counts=False,
        is_cache_write_reported=True,
        all_reasoning_efforts=("high",),
        all_reconciliation_sources=("session.total",),
    )


def test_blank_lines_are_skipped_and_line_numbers_count_every_line() -> None:
    all_objects = list(iter_telemetry_objects('\n{"a": 1}\r\n \t\n{"b": 2}'))
    assert all_objects == [(2, {"a": 1}), (4, {"b": 2})]


def test_usage_counts_keep_present_optional_keys_and_refuse_unknown_ones() -> None:
    all_counts = read_usage_counts(
        {"input_tokens": 1, "output_tokens": 2, "optional_tokens": 3},
        ("input_tokens",),
        ALL_ALLOWED_KEYS,
        "u",
        1,
    )
    assert all_counts == {"input_tokens": 1, "output_tokens": 2, "optional_tokens": 3}
    with pytest.raises(UsageExtractionRunFatal, match=r"line 4: u holds unknown keys \['new_tokens'\]"):
        read_usage_counts(
            {"input_tokens": 1, "new_tokens": 0},
            ("input_tokens",),
            ALL_ALLOWED_KEYS,
            "u",
            4,
        )


def test_reconciliation_names_the_first_differing_key() -> None:
    all_running_counts: dict[str, int] = {}
    add_counts(all_running_counts, {"input_tokens": 2, "output_tokens": 1})
    add_counts(all_running_counts, {"input_tokens": 3, "output_tokens": 1})
    reconcile_counts(all_running_counts, {"input_tokens": 5, "output_tokens": 2}, "total")
    with pytest.raises(
        UsageExtractionRunFatal,
        match="total: output_tokens is 3, but the per-request counts sum to 2",
    ):
        reconcile_counts(all_running_counts, {"input_tokens": 5, "output_tokens": 3}, "total")


def test_reconciliation_treats_a_key_no_request_carried_as_zero() -> None:
    reconcile_counts({"input_tokens": 1}, {"input_tokens": 1, "cache_write_input_tokens": 0}, "total")
    with pytest.raises(UsageExtractionRunFatal, match="cache_write_input_tokens is 4"):
        reconcile_counts({"input_tokens": 1}, {"cache_write_input_tokens": 4}, "total")


def test_overlapping_paths_are_refused_whatever_the_spelling(tmp_path: Path) -> None:
    source_path = tmp_path / "telemetry.jsonl"
    source_path.write_bytes(b"{}\n")
    refuse_overlapping_paths([source_path], [tmp_path / "records.jsonl", tmp_path / "summary.json"])
    with pytest.raises(UsageExtractionRunFatal, match="are the same file"):
        refuse_overlapping_paths(
            [source_path],
            [tmp_path / "sub" / ".." / "telemetry.jsonl", tmp_path / "s.json"],
        )
    with pytest.raises(UsageExtractionRunFatal, match="are the same file"):
        refuse_overlapping_paths(iter([source_path]), [tmp_path / "a.json", tmp_path / "a.json"])


def test_summary_lists_models_in_first_seen_order_and_sums_the_record_columns() -> None:
    assert json.loads(_sample_extraction().summary_line()) == {
        "harness": "sample-harness",
        "output_tokens_final": False,
        "cache_write_reported": True,
        "request_count": 3,
        "models": ["model-a", "model-b"],
        "reasoning_efforts": ["high"],
        "reconciled_against": ["session.total"],
        "stopped_before_result": False,
        "totals": {
            "input_tokens": 13,
            "cache_creation_input_tokens": 3,
            "cache_read_input_tokens": 12,
            "output_tokens": 7,
        },
    }


def test_both_files_are_written_with_lf_and_no_temporary_file_remains(
    tmp_path: Path,
) -> None:
    records_path = tmp_path / "records.jsonl"
    summary_path = tmp_path / "summary.json"
    write_extraction(_sample_extraction(), records_path, summary_path)
    assert records_path.read_bytes().count(b"\n") == 3
    assert b"\r" not in records_path.read_bytes() + summary_path.read_bytes()
    assert summary_path.read_bytes().endswith(b"}\n")
    assert sorted(each_path.name for each_path in tmp_path.iterdir()) == [
        "records.jsonl",
        "summary.json",
    ]


def test_a_failed_summary_write_removes_records_that_did_not_exist_before(tmp_path: Path) -> None:
    records_path = tmp_path / "records.jsonl"
    with pytest.raises(UsageExtractionRunFatal, match="cannot write"):
        write_extraction(_sample_extraction(), records_path, tmp_path / "missing" / "summary.json")
    assert sorted(each_path.name for each_path in tmp_path.iterdir()) == []


def test_a_failed_summary_write_puts_the_prior_records_back(tmp_path: Path) -> None:
    records_path = tmp_path / "records.jsonl"
    records_path.write_bytes(PRIOR_RECORDS_BYTES)
    with pytest.raises(UsageExtractionRunFatal, match="cannot write"):
        write_extraction(_sample_extraction(), records_path, tmp_path / "missing" / "summary.json")
    assert records_path.read_bytes() == PRIOR_RECORDS_BYTES
    assert sorted(each_path.name for each_path in tmp_path.iterdir()) == ["records.jsonl"]


def test_object_and_text_checks_return_valid_values_and_name_the_field() -> None:
    assert require_object({"k": 1}, "body", 1) == {"k": 1}
    assert require_text("abc", "name", 1) == "abc"
    with pytest.raises(UsageExtractionRunFatal, match="line 2: body must be an object"):
        require_object([1], "body", 2)
    with pytest.raises(UsageExtractionRunFatal, match="line 3: name must be a nonempty string"):
        require_text("", "name", 3)


@pytest.mark.parametrize("label", ["..", "a" * 129, "a b", "a/b"])
def test_identifier_check_applies_the_shared_grammar(label: str) -> None:
    assert require_identifier("resp_A.1-x", "id", 1) == "resp_A.1-x"
    with pytest.raises(UsageExtractionRunFatal, match="line 5: id must match"):
        require_identifier(label, "id", 5)


@pytest.mark.parametrize("count", [-1, False, 2.0, "3", None, MAXIMUM_TOKEN_COUNT + 1])
def test_count_check_refuses_anything_but_a_bounded_nonnegative_integer(count: object) -> None:
    assert require_count({"n": MAXIMUM_TOKEN_COUNT}, "n", "usage", 1) == MAXIMUM_TOKEN_COUNT
    with pytest.raises(UsageExtractionRunFatal, match="line 6: usage.n (must be a nonnegative integer|exceeds)"):
        require_count({"n": count}, "n", "usage", 6)
