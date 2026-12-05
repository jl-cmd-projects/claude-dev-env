"""Check that ``modelusage.`` aggregate records count toward tokens only, and the manifest model membership rule."""

from __future__ import annotations

from pathlib import Path

from token_table_support.aggregate import trial_totals
from token_table_support.records import load_records, load_trials
from token_table_support.tests.sample_tree import (
    add_trial,
    assert_fails_naming,
    make_record,
    run_cli,
    write_jsonl,
)


def write_single_trial(root: Path, all_records: list[dict[str, object]]) -> str:
    all_manifest_rows: list[dict[str, object]] = []
    records_path = add_trial(root, all_manifest_rows, all_records)
    write_jsonl(root / "trials.jsonl", all_manifest_rows)
    return records_path


def test_aggregate_records_add_tokens_without_adding_requests(tmp_path: Path) -> None:
    write_single_trial(
        tmp_path,
        [
            make_record("modelusage.model-h", model="model-h", uncached=400, write=50, read=7, output=9),
            make_record("m1", uncached=2, write=100, read=0, output=8),
            make_record("m2", uncached=3, write=10, read=100, output=4),
        ],
    )
    totals = trial_totals(load_records(tmp_path, load_trials(tmp_path)[0]))
    assert totals.request_count == 2
    assert totals.first_context_length == 102
    assert (totals.uncached_input, totals.cache_write, totals.cache_read, totals.generated) == (405, 160, 107, 21)


def test_file_holding_only_aggregate_records_fails(tmp_path: Path) -> None:
    records_path = write_single_trial(tmp_path, [make_record("modelusage.model-a", uncached=4)])
    assert_fails_naming(tmp_path, records_path, "aggregate")


def test_sidechain_majority_trial_is_accepted(tmp_path: Path) -> None:
    write_single_trial(
        tmp_path,
        [
            make_record("m1", uncached=1),
            make_record("s1", model="model-side", uncached=1),
            make_record("s2", model="model-side", uncached=1),
            make_record("s3", model="model-side", uncached=1),
        ],
    )
    completed = run_cli(tmp_path)
    assert completed.returncode == 0, completed.stderr


def test_manifest_model_seen_only_in_an_aggregate_record_fails(tmp_path: Path) -> None:
    records_path = write_single_trial(
        tmp_path,
        [make_record("s1", model="model-side"), make_record("modelusage.model-a", uncached=4)],
    )
    completed = run_cli(tmp_path)
    assert completed.returncode == 2
    assert records_path in completed.stderr
    assert "model-side" in completed.stderr
