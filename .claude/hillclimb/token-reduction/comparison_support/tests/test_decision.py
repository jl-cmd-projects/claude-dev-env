"""Check per-task figures, pooled figures and each verdict of the pre-registered rule."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from comparison_support.arm_samples import load_arm_pair
from comparison_support.config.constants import (
    INFERIOR_SUCCESS_VERDICT,
    INSUFFICIENT_DATA_VERDICT,
    NO_EFFECT_VERDICT,
    SHIP_ELIGIBLE_VERDICT,
)
from comparison_support.decision import Comparison, compare
from comparison_support.tests.sample_arms import (
    OVERLAPPING_TREATMENT,
    SEPARATED_BASELINE,
    SEPARATED_TREATMENT,
    add_arm,
    build_pair_root,
    run_pair,
    tasks_of,
)
from token_table_support.tests.sample_tree import add_trial, make_record, write_jsonl


def _compare(root: Path) -> Comparison:
    return compare(load_arm_pair(root, "h", "base", "treat"))


def test_per_task_figures(tmp_path: Path) -> None:
    build_pair_root(tmp_path, tasks_of(SEPARATED_BASELINE), tasks_of(SEPARATED_TREATMENT))
    task = _compare(tmp_path).all_tasks[0]
    assert (task.baseline_count, task.treatment_count) == (5, 5)
    assert task.baseline_mean == 1200
    assert task.treatment_mean == 120
    assert (task.baseline_min, task.baseline_max, task.baseline_range) == (1000, 1400, 400)
    assert task.difference == 1080
    assert task.reduction_factor == 10
    assert task.exceeds_baseline_range
    assert task.is_completely_separated
    assert task.mann_whitney_p == Fraction(1, 252)


def test_ship_eligible_when_pooled_difference_exceeds_run_range(tmp_path: Path) -> None:
    build_pair_root(
        tmp_path,
        tasks_of(SEPARATED_BASELINE, SEPARATED_BASELINE, SEPARATED_BASELINE),
        tasks_of(SEPARATED_TREATMENT, SEPARATED_TREATMENT, OVERLAPPING_TREATMENT),
    )
    comparison = _compare(tmp_path)
    assert comparison.exceeding_task_count == 2
    assert comparison.separated_task_count == 2
    assert comparison.baseline_mean_sum == 3600
    assert comparison.treatment_mean_sum == 120 + 120 + 1160
    assert comparison.pooled_reduction_factor == Fraction(3600, 1400)
    assert comparison.baseline_run_totals == (3000, 3300, 3600, 3900, 4200)
    assert comparison.baseline_run_range == 1200
    assert comparison.verdict == SHIP_ELIGIBLE_VERDICT


def test_no_effect_when_pooled_difference_is_inside_run_range(tmp_path: Path) -> None:
    build_pair_root(
        tmp_path,
        tasks_of(SEPARATED_BASELINE, SEPARATED_BASELINE, SEPARATED_BASELINE),
        tasks_of(SEPARATED_TREATMENT, OVERLAPPING_TREATMENT, OVERLAPPING_TREATMENT),
    )
    assert _compare(tmp_path).verdict == NO_EFFECT_VERDICT


def test_difference_equal_to_range_does_not_exceed(tmp_path: Path) -> None:
    build_pair_root(tmp_path, tasks_of([1000, 1000, 1000, 1000, 1400]), tasks_of([680, 680, 680, 680, 680]))
    task = _compare(tmp_path).all_tasks[0]
    assert task.difference == task.baseline_range == 400
    assert not task.exceeds_baseline_range
    assert _compare(tmp_path).verdict == NO_EFFECT_VERDICT


def test_pooled_difference_equal_to_run_range_is_no_effect_and_one_more_token_ships(tmp_path: Path) -> None:
    all_baseline = tasks_of([1000, 1000, 1000, 1000, 1400], [2000, 2000, 2000, 2000, 2600])
    build_pair_root(tmp_path / "equal", all_baseline, tasks_of([1000] * 5, [1200] * 5))
    equal = compare(load_arm_pair(tmp_path / "equal", "h", "base", "treat"))
    assert equal.pooled_difference == equal.baseline_run_range == 1000
    assert equal.verdict == NO_EFFECT_VERDICT
    build_pair_root(tmp_path / "above", all_baseline, tasks_of([1000] * 5, [1199] * 5))
    assert compare(load_arm_pair(tmp_path / "above", "h", "base", "treat")).verdict == SHIP_ELIGIBLE_VERDICT


def test_halved_tokens_ship_when_request_count_spread_exceeds_each_task_mean(tmp_path: Path) -> None:
    all_baseline = tasks_of(*([4000, 5000, 6000, 7000, 8000][each:] + [4000, 5000, 6000, 7000, 8000][:each] for each in range(5)))
    all_treatment = {each_task: [each // 2 for each in all_inputs] for each_task, all_inputs in all_baseline.items()}
    build_pair_root(tmp_path, all_baseline, all_treatment)
    comparison = _compare(tmp_path)
    assert comparison.exceeding_task_count == 0
    assert comparison.baseline_run_range == 0
    assert comparison.verdict == SHIP_ELIGIBLE_VERDICT


def test_baseline_tasks_with_unequal_trial_counts_are_insufficient_data(tmp_path: Path) -> None:
    build_pair_root(
        tmp_path,
        tasks_of(SEPARATED_BASELINE + [1500], SEPARATED_BASELINE),
        tasks_of(SEPARATED_TREATMENT, SEPARATED_TREATMENT),
    )
    comparison = _compare(tmp_path)
    assert not comparison.has_balanced_baseline
    assert comparison.verdict == INSUFFICIENT_DATA_VERDICT


def test_sample_checksum_changes_with_one_token_and_with_one_outcome(tmp_path: Path) -> None:
    all_checksums = set()
    for each_name, each_first, all_fails in (("a", 1000, {}), ("b", 1001, {}), ("c", 1000, {"task-1": 1})):
        build_pair_root(
            tmp_path / each_name,
            tasks_of([each_first, *SEPARATED_BASELINE[1:]]),
            tasks_of(SEPARATED_TREATMENT),
            treatment_fails=all_fails,
        )
        all_checksums.add(compare(load_arm_pair(tmp_path / each_name, "h", "base", "treat")).sample_checksum)
    assert len(all_checksums) == 3


def test_negative_pooled_difference_is_no_effect(tmp_path: Path) -> None:
    build_pair_root(tmp_path, tasks_of(SEPARATED_TREATMENT), tasks_of(SEPARATED_BASELINE))
    comparison = _compare(tmp_path)
    assert comparison.pooled_difference < 0
    assert comparison.all_tasks[0].mann_whitney_p == 1
    assert comparison.verdict == NO_EFFECT_VERDICT


def test_pooled_loss_of_one_pass_is_non_inferior(tmp_path: Path) -> None:
    build_pair_root(
        tmp_path,
        tasks_of(SEPARATED_BASELINE, SEPARATED_BASELINE),
        tasks_of(SEPARATED_TREATMENT, SEPARATED_TREATMENT),
        treatment_fails={"task-1": 1},
    )
    comparison = _compare(tmp_path)
    assert (comparison.baseline_pass_count, comparison.treatment_pass_count) == (10, 9)
    assert comparison.is_non_inferior
    assert comparison.verdict == SHIP_ELIGIBLE_VERDICT


def test_pooled_loss_of_two_passes_is_inferior_success(tmp_path: Path) -> None:
    build_pair_root(
        tmp_path,
        tasks_of(SEPARATED_BASELINE, SEPARATED_BASELINE),
        tasks_of(SEPARATED_TREATMENT, SEPARATED_TREATMENT),
        treatment_fails={"task-1": 1, "task-2": 1},
    )
    assert _compare(tmp_path).verdict == INFERIOR_SUCCESS_VERDICT


def test_one_task_losing_two_passes_is_inferior_even_when_pooled_loss_is_one(tmp_path: Path) -> None:
    build_pair_root(
        tmp_path,
        tasks_of(SEPARATED_BASELINE, SEPARATED_BASELINE),
        tasks_of(SEPARATED_TREATMENT, SEPARATED_TREATMENT),
        baseline_fails={"task-2": 1},
        treatment_fails={"task-1": 2},
    )
    comparison = _compare(tmp_path)
    assert (comparison.baseline_pass_count, comparison.treatment_pass_count) == (9, 8)
    assert comparison.largest_task_pass_loss == 2
    assert comparison.verdict == INFERIOR_SUCCESS_VERDICT


def test_four_trials_in_one_task_is_insufficient_data(tmp_path: Path) -> None:
    build_pair_root(
        tmp_path,
        tasks_of(SEPARATED_BASELINE, SEPARATED_BASELINE),
        tasks_of(SEPARATED_TREATMENT, SEPARATED_TREATMENT[:4]),
        treatment_fails={"task-1": 3},
    )
    assert _compare(tmp_path).verdict == INSUFFICIENT_DATA_VERDICT


def test_mixed_output_tokens_final_is_insufficient_data(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(tmp_path, all_manifest_rows, "base", tasks_of(SEPARATED_BASELINE))
    add_arm(tmp_path, all_manifest_rows, "treat", tasks_of(SEPARATED_TREATMENT), has_final_usage=False)
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    comparison = _compare(tmp_path)
    assert not comparison.has_matching_final_usage
    assert comparison.verdict == INSUFFICIENT_DATA_VERDICT


def test_unequal_trial_counts_per_task_are_reported_and_insufficient_data(tmp_path: Path) -> None:
    build_pair_root(tmp_path, tasks_of(SEPARATED_BASELINE + [1500]), tasks_of(SEPARATED_TREATMENT))
    comparison = _compare(tmp_path)
    task = comparison.all_tasks[0]
    assert (task.baseline_count, task.treatment_count) == (6, 5)
    assert task.mann_whitney_p == Fraction(1, 462)
    assert not comparison.has_matched_trial_counts
    assert comparison.verdict == INSUFFICIENT_DATA_VERDICT


def test_ten_treatment_trials_passing_half_against_five_passing_baseline_trials_is_insufficient_data(
    tmp_path: Path,
) -> None:
    build_pair_root(
        tmp_path,
        tasks_of(SEPARATED_BASELINE, SEPARATED_BASELINE),
        tasks_of(SEPARATED_TREATMENT * 2, SEPARATED_TREATMENT * 2),
        treatment_fails={"task-1": 5, "task-2": 5},
    )
    comparison = _compare(tmp_path)
    assert (comparison.baseline_pass_count, comparison.treatment_pass_count) == (10, 10)
    assert comparison.largest_task_pass_loss == 0
    assert comparison.verdict == INSUFFICIENT_DATA_VERDICT


def test_ten_passing_baseline_trials_against_five_passing_treatment_trials_is_insufficient_data(
    tmp_path: Path,
) -> None:
    build_pair_root(
        tmp_path,
        tasks_of(SEPARATED_BASELINE * 2, SEPARATED_BASELINE * 2),
        tasks_of(SEPARATED_TREATMENT, SEPARATED_TREATMENT),
    )
    comparison = _compare(tmp_path)
    assert comparison.largest_task_pass_loss == 5
    assert comparison.verdict == INSUFFICIENT_DATA_VERDICT


def test_ten_trial_treatment_passing_half_reports_insufficient_data_end_to_end(tmp_path: Path) -> None:
    build_pair_root(
        tmp_path,
        tasks_of(SEPARATED_BASELINE),
        tasks_of(SEPARATED_BASELINE * 2),
        treatment_fails={"task-1": 5},
    )
    completed = run_pair(tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert "- Arms hold the same trial count in every task: no" in completed.stdout
    assert completed.stdout.endswith("Verdict: **insufficient-data**\n")


def test_aggregate_model_usage_records_count_toward_cumulative_input(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(tmp_path, all_manifest_rows, "base", tasks_of(SEPARATED_BASELINE))
    add_arm(tmp_path, all_manifest_rows, "treat", tasks_of(SEPARATED_TREATMENT[1:]))
    add_trial(
        tmp_path,
        all_manifest_rows,
        [
            make_record("m1", uncached=10, write=20, read=30),
            make_record("modelusage.side", model="side", uncached=1, write=2, read=37),
        ],
        arm="treat",
        task_id="task-1",
        trial_id="t9",
        outcome="pass",
    )
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    task = _compare(tmp_path).all_tasks[0]
    assert task.treatment_min == 100
    assert task.treatment_mean == Fraction(110 + 120 + 130 + 140 + 100, 5)


def test_zero_treatment_mean_leaves_factor_undefined(tmp_path: Path) -> None:
    build_pair_root(tmp_path, tasks_of(SEPARATED_BASELINE), tasks_of([0, 0, 0, 0, 0]))
    comparison = _compare(tmp_path)
    assert comparison.all_tasks[0].reduction_factor is None
    assert comparison.pooled_reduction_factor is None
    assert comparison.verdict == SHIP_ELIGIBLE_VERDICT
