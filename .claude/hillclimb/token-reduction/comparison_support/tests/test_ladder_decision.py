"""Check same-step pairing and the baseline-too-weak verdict of the model-ladder comparison."""

from __future__ import annotations

from pathlib import Path

import pytest

from comparison_support.arm_samples import ComparisonRunFatal, load_arm_pair
from comparison_support.config.constants import (
    BASELINE_TOO_WEAK_VERDICT,
    INFERIOR_SUCCESS_VERDICT,
    INSUFFICIENT_DATA_VERDICT,
    SHIP_ELIGIBLE_VERDICT,
)
from comparison_support.decision import Comparison, compare
from comparison_support.tests.sample_arms import (
    SEPARATED_BASELINE,
    SEPARATED_TREATMENT,
    add_arm,
    build_ladder_pair_root,
    build_pair_root,
    one_fail_per_task,
    tasks_of,
    write_arms_file,
    write_ladder_file,
)
from token_table_support.records import TableBuildRunFatal
from token_table_support.tests.sample_tree import add_trial, make_record, write_jsonl

CLAUDE_CODE_TASK_COUNT = 7
FIVE_TASK_SUITE_COUNT = 5


def _compare_ladder(
    root: Path, baseline: str = "baseline-s1", treatment: str = "lean-s1"
) -> Comparison:
    return compare(load_arm_pair(root, "h", baseline, treatment))


def _same_fails_in_both_arms(
    root: Path, task_count: int, fails_by_task: dict[str, int]
) -> Comparison:
    build_ladder_pair_root(
        root, task_count, baseline_fails=fails_by_task, treatment_fails=fails_by_task
    )
    return _compare_ladder(root)


def test_should_judge_a_baseline_at_exactly_28_of_35_as_strong_enough(
    tmp_path: Path,
) -> None:
    comparison = _same_fails_in_both_arms(
        tmp_path, CLAUDE_CODE_TASK_COUNT, one_fail_per_task(CLAUDE_CODE_TASK_COUNT)
    )
    assert (comparison.baseline_pass_count, comparison.baseline_trial_count) == (28, 35)
    assert comparison.ladder_step == 1
    assert not comparison.is_baseline_too_weak
    assert comparison.verdict == SHIP_ELIGIBLE_VERDICT
    assert not comparison.is_ladder_failure


def test_should_call_a_baseline_at_27_of_35_too_weak_and_a_ladder_failure(
    tmp_path: Path,
) -> None:
    fails_by_task = one_fail_per_task(CLAUDE_CODE_TASK_COUNT) | {"task-1": 2}
    comparison = _same_fails_in_both_arms(
        tmp_path, CLAUDE_CODE_TASK_COUNT, fails_by_task
    )
    assert (comparison.baseline_pass_count, comparison.baseline_trial_count) == (27, 35)
    assert comparison.is_baseline_too_weak
    assert comparison.verdict == BASELINE_TOO_WEAK_VERDICT
    assert comparison.is_ladder_failure


def test_should_judge_a_task_at_exactly_3_of_5_as_strong_enough(tmp_path: Path) -> None:
    comparison = _same_fails_in_both_arms(
        tmp_path, CLAUDE_CODE_TASK_COUNT, {"task-4": 2}
    )
    assert comparison.weakest_baseline_task.task_id == "task-4"
    assert comparison.weakest_baseline_task.baseline_passes == 3
    assert comparison.verdict == SHIP_ELIGIBLE_VERDICT


def test_should_call_a_task_at_2_of_5_too_weak_even_with_32_of_35_pooled(
    tmp_path: Path,
) -> None:
    comparison = _same_fails_in_both_arms(
        tmp_path, CLAUDE_CODE_TASK_COUNT, {"task-4": 3}
    )
    assert (comparison.baseline_pass_count, comparison.baseline_trial_count) == (32, 35)
    assert comparison.weakest_baseline_task.baseline_passes == 2
    assert comparison.verdict == BASELINE_TOO_WEAK_VERDICT


def test_should_judge_a_five_task_suite_at_exactly_20_of_25_as_strong_enough(
    tmp_path: Path,
) -> None:
    comparison = _same_fails_in_both_arms(
        tmp_path, FIVE_TASK_SUITE_COUNT, one_fail_per_task(FIVE_TASK_SUITE_COUNT)
    )
    assert (comparison.baseline_pass_count, comparison.baseline_trial_count) == (20, 25)
    assert comparison.verdict == SHIP_ELIGIBLE_VERDICT


def test_should_call_a_five_task_suite_at_19_of_25_too_weak(tmp_path: Path) -> None:
    fails_by_task = one_fail_per_task(FIVE_TASK_SUITE_COUNT) | {"task-5": 2}
    comparison = _same_fails_in_both_arms(
        tmp_path, FIVE_TASK_SUITE_COUNT, fails_by_task
    )
    assert (comparison.baseline_pass_count, comparison.baseline_trial_count) == (19, 25)
    assert comparison.verdict == BASELINE_TOO_WEAK_VERDICT


def test_should_put_insufficient_data_before_a_weak_baseline(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(
        tmp_path,
        all_manifest_rows,
        "baseline-s1",
        tasks_of(SEPARATED_BASELINE),
        fails_by_task={"task-1": 3},
    )
    add_arm(tmp_path, all_manifest_rows, "lean-s1", tasks_of(SEPARATED_TREATMENT[:4]))
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    write_ladder_file(tmp_path)
    comparison = _compare_ladder(tmp_path)
    assert comparison.is_baseline_too_weak
    assert comparison.verdict == INSUFFICIENT_DATA_VERDICT


def test_should_put_a_weak_baseline_before_inferior_success(tmp_path: Path) -> None:
    build_ladder_pair_root(
        tmp_path,
        FIVE_TASK_SUITE_COUNT,
        baseline_fails={"task-1": 3},
        treatment_fails={"task-1": 5},
    )
    comparison = _compare_ladder(tmp_path)
    assert not comparison.is_non_inferior
    assert comparison.verdict == BASELINE_TOO_WEAK_VERDICT


def test_should_keep_inferior_success_for_a_strong_baseline_and_count_it_a_ladder_failure(
    tmp_path: Path,
) -> None:
    build_ladder_pair_root(
        tmp_path, FIVE_TASK_SUITE_COUNT, treatment_fails={"task-1": 2}
    )
    comparison = _compare_ladder(tmp_path)
    assert comparison.verdict == INFERIOR_SUCCESS_VERDICT
    assert comparison.is_ladder_failure


def test_should_keep_the_old_verdict_for_a_legacy_pair_with_a_weak_baseline(
    tmp_path: Path,
) -> None:
    build_pair_root(
        tmp_path,
        tasks_of(SEPARATED_BASELINE),
        tasks_of(SEPARATED_TREATMENT),
        baseline_fails={"task-1": 3},
        treatment_fails={"task-1": 3},
    )
    comparison = compare(load_arm_pair(tmp_path, "h", "base", "treat"))
    assert comparison.ladder_step is None
    assert comparison.thresholds is None
    assert not comparison.is_baseline_too_weak
    assert comparison.verdict == SHIP_ELIGIBLE_VERDICT


def test_should_be_insufficient_data_when_the_model_differs_inside_a_step(
    tmp_path: Path,
) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(tmp_path, all_manifest_rows, "baseline-s1", tasks_of(SEPARATED_BASELINE))
    for each_index, each_input in enumerate(SEPARATED_TREATMENT):
        add_trial(
            tmp_path,
            all_manifest_rows,
            [make_record("m1", model="claude-opus-5-5", uncached=each_input)],
            arm="lean-s1",
            task_id="task-1",
            trial_id=f"t{each_index + 1}",
            model="claude-opus-5-5",
            outcome="pass",
        )
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    write_ladder_file(tmp_path)
    comparison = _compare_ladder(tmp_path)
    assert not comparison.has_shared_settings
    assert comparison.verdict == INSUFFICIENT_DATA_VERDICT
    assert not comparison.is_ladder_failure


def test_should_be_insufficient_data_when_the_effort_differs_inside_a_step(
    tmp_path: Path,
) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(
        tmp_path,
        all_manifest_rows,
        "baseline-s1",
        tasks_of(SEPARATED_BASELINE),
        reasoning_effort="medium",
    )
    add_arm(
        tmp_path,
        all_manifest_rows,
        "lean-s1",
        tasks_of(SEPARATED_TREATMENT),
        reasoning_effort="high",
    )
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    write_ladder_file(tmp_path)
    assert _compare_ladder(tmp_path).verdict == INSUFFICIENT_DATA_VERDICT


def test_should_refuse_a_pair_across_two_ladder_steps(tmp_path: Path) -> None:
    build_ladder_pair_root(tmp_path, 1, treatment="lean-s2")
    with pytest.raises(
        ComparisonRunFatal,
        match="arm 'lean-s2' is step 2 and arm 'baseline-s1' is step 1",
    ):
        load_arm_pair(tmp_path, "h", "baseline-s1", "lean-s2")


def test_should_refuse_a_ladder_arm_against_the_legacy_baseline(tmp_path: Path) -> None:
    build_ladder_pair_root(tmp_path, 1, baseline="baseline")
    with pytest.raises(
        ComparisonRunFatal, match="arm 'lean-s1' is step 1 and arm 'baseline' is legacy"
    ):
        load_arm_pair(tmp_path, "h", "baseline", "lean-s1")


def test_should_refuse_a_pair_whose_arms_json_steps_differ(tmp_path: Path) -> None:
    build_ladder_pair_root(tmp_path, 1, baseline="base-one", treatment="treat-one")
    write_arms_file(
        tmp_path,
        [
            {"harness": "h", "arm": "base-one", "ladder_step": 1},
            {"harness": "h", "arm": "treat-one", "ladder_step": 2},
        ],
    )
    with pytest.raises(
        ComparisonRunFatal, match="is step 2 and arm 'base-one' is step 1"
    ):
        load_arm_pair(tmp_path, "h", "base-one", "treat-one")


def test_should_refuse_a_ladder_pair_without_a_ladder_file(tmp_path: Path) -> None:
    build_ladder_pair_root(tmp_path, 1)
    (tmp_path / "ladder.json").unlink()
    with pytest.raises(TableBuildRunFatal, match=r"ladder\.json: is missing"):
        load_arm_pair(tmp_path, "h", "baseline-s1", "lean-s1")


@pytest.mark.parametrize(
    ("baseline", "treatment"),
    [("tidy-s1", "lean-s1"), ("lean-s1", "baseline-s1")],
    ids=["treatment-versus-treatment", "reversed"],
)
def test_should_refuse_a_ladder_pair_that_is_not_the_step_baseline_against_a_treatment(
    tmp_path: Path, baseline: str, treatment: str
) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    for each_arm in ("baseline-s1", "lean-s1", "tidy-s1"):
        add_arm(tmp_path, all_manifest_rows, each_arm, tasks_of(SEPARATED_BASELINE))
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    write_ladder_file(tmp_path)
    with pytest.raises(ComparisonRunFatal, match="comparison pairs the step's baseline arm with a treatment arm"):
        load_arm_pair(tmp_path, "h", baseline, treatment)
