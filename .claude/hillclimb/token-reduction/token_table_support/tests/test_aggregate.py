"""Check per-trial totals, per-arm means and the arm agreement rule."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from token_table_support.aggregate import (
    build_rows,
    require_arm_agreement,
    trial_totals,
)
from token_table_support.records import TableBuildRunFatal, load_records, load_trials
from token_table_support.tests.sample_tree import (
    add_trial,
    assert_fails_naming,
    build_sample_root,
    make_record,
    run_cli,
    write_jsonl,
)

MAXIMUM_TOKEN_COUNT = 10**15


def test_cumulative_input_equals_split_sum_before_rounding(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    all_rows = build_rows(tmp_path, load_trials(tmp_path))
    for each_row in all_rows:
        assert each_row.mean_cumulative_input == (
            each_row.mean_uncached_input + each_row.mean_cache_write + each_row.mean_cache_read
        )
    arm_one_row = all_rows[1]
    assert arm_one_row.mean_cache_write == Fraction(2720, 3)
    assert arm_one_row.mean_cumulative_input == Fraction(6733, 3)


def test_sidechain_model_minority_is_accepted(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    assert run_cli(tmp_path).returncode == 0


def test_counts_at_bound_render_exactly(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    all_records = [
        make_record(
            f"m{each_index}",
            uncached=MAXIMUM_TOKEN_COUNT,
            write=MAXIMUM_TOKEN_COUNT,
            read=MAXIMUM_TOKEN_COUNT,
            output=MAXIMUM_TOKEN_COUNT,
        )
        for each_index in range(3)
    ]
    add_trial(tmp_path, all_manifest_rows, all_records)
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    completed = run_cli(tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert "| 9,000,000,000,000,000 |" in completed.stdout


@pytest.mark.parametrize(
    ("field_name", "other_value"),
    [("model", "model-other"), ("reasoning_effort", "low"), ("output_tokens_final", False)],
)
def test_arm_disagreement_fails(tmp_path: Path, field_name: str, other_value: object) -> None:
    all_manifest_rows = build_sample_root(tmp_path)
    all_manifest_rows[1][field_name] = other_value
    if field_name == "model":
        write_jsonl(
            tmp_path / "usage_records/harness-b/arm-one/task-2/t1.jsonl",
            [make_record("m1", model="model-other")],
        )
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    assert_fails_naming(tmp_path, "trials.jsonl", field_name)
    assert str(other_value) in run_cli(tmp_path).stderr


def test_trial_totals_sums_each_split_and_keeps_first_context(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    totals = trial_totals(load_records(tmp_path, load_trials(tmp_path)[0]))
    assert totals.request_count == 2
    assert totals.first_context_length == 1002
    assert (totals.uncached_input, totals.cache_write, totals.cache_read, totals.generated) == (5, 1200, 1000, 48)
    assert totals.cumulative_input == 2205


def test_require_arm_agreement_checks_each_arm_on_its_own(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_trial(tmp_path, all_manifest_rows, [make_record("m1")], arm="a", has_final_usage=True)
    add_trial(tmp_path, all_manifest_rows, [make_record("m1")], arm="b", has_final_usage=False)
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    require_arm_agreement(load_trials(tmp_path))
    add_trial(tmp_path, all_manifest_rows, [make_record("m1")], arm="b", trial_id="t2", has_final_usage=True)
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    with pytest.raises(TableBuildRunFatal, match="trials.jsonl:3: output_tokens_final True disagrees with False"):
        require_arm_agreement(load_trials(tmp_path))
