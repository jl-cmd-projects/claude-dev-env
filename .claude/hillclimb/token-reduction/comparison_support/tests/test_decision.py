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
    SAMPLE_ACCOUNT_DIGEST,
    SEPARATED_BASELINE,
    SEPARATED_TREATMENT,
    add_arm,
    add_provenance_line,
    build_pair_root,
    run_pair,
    tasks_of,
)
from token_table_support.provenance_log import load_provenance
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


def test_records_digest_changes_with_any_byte_the_comparison_reads(tmp_path: Path) -> None:
    all_digests = set()
    for each_name, each_first, all_fails in (("a", 1000, {}), ("b", 1001, {}), ("c", 1000, {"task-1": 1})):
        build_pair_root(
            tmp_path / each_name,
            tasks_of([each_first, *SEPARATED_BASELINE[1:]]),
            tasks_of(SEPARATED_TREATMENT),
            treatment_fails=all_fails,
        )
        all_digests.add(compare(load_arm_pair(tmp_path / each_name, "h", "base", "treat")).records_digest)
    records_path = tmp_path / "a" / "usage_records" / "h" / "treat" / "task-1" / "t1.jsonl"
    original_bytes = records_path.read_bytes()
    for each_old, each_new in ((b'"output_tokens": 0', b'"output_tokens": 1'), (b'"m1"', b'"m2"')):
        records_path.write_bytes(original_bytes.replace(each_old, each_new))
        all_digests.add(compare(load_arm_pair(tmp_path / "a", "h", "base", "treat")).records_digest)
    records_path.write_bytes(original_bytes)
    assert len(all_digests) == 5
    assert all(len(each) == 64 for each in all_digests)


def test_records_digest_ignores_trials_of_a_third_arm(tmp_path: Path) -> None:
    all_manifest_rows = build_pair_root(tmp_path, tasks_of(SEPARATED_BASELINE), tasks_of(SEPARATED_TREATMENT))
    digest_before = _compare(tmp_path).records_digest
    add_arm(tmp_path, all_manifest_rows, "other", tasks_of(SEPARATED_TREATMENT))
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    assert _compare(tmp_path).records_digest == digest_before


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


def _pair_with_accounts(root: Path, baseline_account: str | None, treatment_account: str | None) -> Comparison:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(root, all_manifest_rows, "base", tasks_of(SEPARATED_BASELINE), account_digest=baseline_account)
    add_arm(root, all_manifest_rows, "treat", tasks_of(SEPARATED_TREATMENT), account_digest=treatment_account)
    write_jsonl(root / "trials.jsonl", all_manifest_rows)
    return _compare(root)


def test_arms_on_one_shared_account_are_judged(tmp_path: Path) -> None:
    comparison = _pair_with_accounts(tmp_path, "0d6e4079e367", "0d6e4079e367")
    assert comparison.has_shared_account
    assert comparison.verdict == SHIP_ELIGIBLE_VERDICT


def test_arms_on_two_different_accounts_are_insufficient_data(tmp_path: Path) -> None:
    comparison = _pair_with_accounts(tmp_path, "0d6e4079e367", "dc814dd1fe68")
    assert not comparison.has_shared_account
    assert comparison.verdict == INSUFFICIENT_DATA_VERDICT


def test_arm_without_provenance_is_unrecorded_and_insufficient_data(tmp_path: Path) -> None:
    comparison = _pair_with_accounts(tmp_path, "0d6e4079e367", None)
    assert comparison.treatment.account_counts == (("unrecorded", 5),)
    assert comparison.verdict == INSUFFICIENT_DATA_VERDICT


def test_baseline_with_one_trial_on_a_second_account_is_insufficient_data(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(tmp_path, all_manifest_rows, "base", tasks_of(SEPARATED_BASELINE[:4]), account_digest="0d6e4079e367")
    add_trial(tmp_path, all_manifest_rows, [make_record("m1", uncached=1400)], arm="base", task_id="task-1", trial_id="t5", outcome="pass")
    add_provenance_line(tmp_path, "h", "base", "task-1", "t5", "dc814dd1fe68")
    add_arm(tmp_path, all_manifest_rows, "treat", tasks_of(SEPARATED_TREATMENT), account_digest="0d6e4079e367")
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    comparison = _compare(tmp_path)
    assert comparison.baseline.account_counts == (("0d6e4079e367", 4), ("dc814dd1fe68", 1))
    assert comparison.verdict == INSUFFICIENT_DATA_VERDICT
    completed = run_pair(tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert (
        "- Both arms ran on one recorded account_digest: no"
        " (baseline 0d6e4079e367 (4), dc814dd1fe68 (1); treatment 0d6e4079e367 (5))"
    ) in completed.stdout


def test_arm_whose_definition_changed_mid_arm_is_insufficient_data(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(tmp_path, all_manifest_rows, "base", tasks_of(SEPARATED_BASELINE))
    add_arm(tmp_path, all_manifest_rows, "treat", tasks_of(SEPARATED_TREATMENT[:3]), account_digest=None)
    for each_index, each_digest in ((1, "53ab9be6d6aa"), (2, "53ab9be6d6aa"), (3, "77cd00000000")):
        add_provenance_line(tmp_path, "h", "treat", "task-1", f"t{each_index}", "a0a0a0a0a0a0", arm_digest=each_digest)
    for each_index, each_input in ((4, 130), (5, 140)):
        add_trial(tmp_path, all_manifest_rows, [make_record("m1", uncached=each_input)], arm="treat", task_id="task-1", trial_id=f"t{each_index}", outcome="pass")
        add_provenance_line(tmp_path, "h", "treat", "task-1", f"t{each_index}", "a0a0a0a0a0a0")
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    comparison = _compare(tmp_path)
    assert comparison.treatment.all_arm_digests == frozenset({"53ab9be6d6aa", "77cd00000000"})
    assert comparison.has_shared_account
    assert not comparison.has_one_arm_definition_per_arm
    assert comparison.verdict == INSUFFICIENT_DATA_VERDICT


LEGACY_LINE_FIELDS = {
    "started_utc": "2026-12-05T17:01:15Z",
    "wall_seconds": 55.7,
    "terminal_subtype": "success",
    "num_turns": 14,
    "request_count": 5,
    "first_request_context_length": 65317,
    "claude_version": "2.1.337 (Claude Code)",
    "platform_system": "Windows",
    "platform_release": "11",
    "python_version": "3.13.16",
    "order_seed": 20261205,
}


def _baseline_with_one_recollected_trial(root: Path, *, is_legacy: bool) -> Comparison:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(root, all_manifest_rows, "base", tasks_of(SEPARATED_BASELINE[:4]), account_digest=None)
    all_extra_fields = LEGACY_LINE_FIELDS if is_legacy else {}
    for each_index in range(1, 5):
        add_provenance_line(root, "h", "base", "task-1", f"t{each_index}", SAMPLE_ACCOUNT_DIGEST, **all_extra_fields)
    add_trial(root, all_manifest_rows, [make_record("m1", uncached=1400)], arm="base", task_id="task-1", trial_id="t5", outcome="pass")
    add_provenance_line(root, "h", "base", "task-1", "t5", SAMPLE_ACCOUNT_DIGEST, arm_digest="53ab9be6d6aa")
    add_arm(root, all_manifest_rows, "treat", tasks_of(SEPARATED_TREATMENT))
    write_jsonl(root / "trials.jsonl", all_manifest_rows)
    return _compare(root)


def test_legacy_lines_beside_one_recollected_digest_keep_one_arm_definition(tmp_path: Path) -> None:
    comparison = _baseline_with_one_recollected_trial(tmp_path, is_legacy=True)
    assert not comparison.baseline.has_partial_arm_digests
    assert comparison.has_one_arm_definition_per_arm
    assert not comparison.has_shared_grader
    assert comparison.verdict == INSUFFICIENT_DATA_VERDICT


def test_arm_digest_on_one_line_and_missing_on_lines_that_are_not_legacy_is_insufficient_data(tmp_path: Path) -> None:
    comparison = _baseline_with_one_recollected_trial(tmp_path, is_legacy=False)
    assert comparison.baseline.has_partial_arm_digests
    assert not comparison.has_one_arm_definition_per_arm
    assert comparison.verdict == INSUFFICIENT_DATA_VERDICT


def test_arms_without_any_arm_digest_stay_comparable(tmp_path: Path) -> None:
    comparison = _pair_with_accounts(tmp_path, SAMPLE_ACCOUNT_DIGEST, SAMPLE_ACCOUNT_DIGEST)
    assert comparison.baseline.all_arm_digests == frozenset() == comparison.treatment.all_arm_digests
    assert comparison.verdict == SHIP_ELIGIBLE_VERDICT


def test_both_arms_direct_never_count_as_one_shared_account(tmp_path: Path) -> None:
    comparison = _pair_with_accounts(tmp_path, "direct", "direct")
    assert not comparison.has_shared_account
    assert comparison.verdict == INSUFFICIENT_DATA_VERDICT


def test_every_committed_baseline_line_without_an_arm_digest_is_legacy() -> None:
    eval_root = Path(__file__).resolve().parents[2]
    entry_by_trial = load_provenance(eval_root, "claude-code", "baseline")
    assert entry_by_trial
    assert all(each_entry.is_legacy for each_entry in entry_by_trial.values() if each_entry.arm_digest is None)


def _pair_with_graders(root: Path, baseline_grader: str | None, treatment_grader: str | None) -> Comparison:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(root, all_manifest_rows, "base", tasks_of(SEPARATED_BASELINE), grader_digest=baseline_grader)
    add_arm(root, all_manifest_rows, "treat", tasks_of(SEPARATED_TREATMENT), grader_digest=treatment_grader)
    write_jsonl(root / "trials.jsonl", all_manifest_rows)
    return _compare(root)


def test_should_judge_arms_graded_by_one_recorded_grader_digest(tmp_path: Path) -> None:
    comparison = _pair_with_graders(tmp_path, "cccccccccccc", "cccccccccccc")
    assert comparison.has_shared_grader
    assert comparison.verdict == SHIP_ELIGIBLE_VERDICT


def test_should_be_insufficient_data_when_the_arms_hold_two_grader_digests(tmp_path: Path) -> None:
    comparison = _pair_with_graders(tmp_path, "cccccccccccc", "bbbbbbbbbbbb")
    assert comparison.treatment.grader_counts == (("bbbbbbbbbbbb", 5),)
    assert not comparison.has_shared_grader
    assert comparison.verdict == INSUFFICIENT_DATA_VERDICT
    completed = run_pair(tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert (
        "- Both arms ran on one recorded grader_digest: no (baseline cccccccccccc (5); treatment bbbbbbbbbbbb (5))"
        in completed.stdout
    )


def test_should_be_insufficient_data_when_a_trial_has_no_grader_digest(tmp_path: Path) -> None:
    comparison = _pair_with_graders(tmp_path, None, None)
    assert comparison.baseline.grader_counts == (("unrecorded", 5),)
    assert comparison.verdict == INSUFFICIENT_DATA_VERDICT
