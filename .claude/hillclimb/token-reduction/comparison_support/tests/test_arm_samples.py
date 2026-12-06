"""Check that the comparison refuses arm pairs the rule cannot judge."""

from __future__ import annotations

from pathlib import Path

import pytest

from comparison_support.arm_samples import ComparisonRunFatal, load_arm_pair
from comparison_support.config.constants import INSUFFICIENT_DATA_VERDICT
from comparison_support.decision import compare
from comparison_support.tests.sample_arms import (
    SEPARATED_BASELINE,
    SEPARATED_TREATMENT,
    add_arm,
    build_pair_root,
    tasks_of,
)
from token_table_support.records import TableBuildRunFatal
from token_table_support.tests.sample_tree import add_trial, make_record, write_jsonl


def _refusal(root: Path, treatment: str = "treat") -> str:
    with pytest.raises(TableBuildRunFatal) as caught:
        load_arm_pair(root, "h", "base", treatment)
    return str(caught.value)


def _pair_with_treatment_fields(root: Path, **all_row_fields: object) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(root, all_manifest_rows, "base", tasks_of(SEPARATED_BASELINE))
    add_arm(root, all_manifest_rows, "treat", tasks_of(SEPARATED_TREATMENT), **all_row_fields)
    write_jsonl(root / "trials.jsonl", all_manifest_rows)


def test_refusal_type_is_a_table_build_refusal() -> None:
    assert issubclass(ComparisonRunFatal, TableBuildRunFatal)


def test_model_mismatch_loads_and_the_rule_says_insufficient_data(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(tmp_path, all_manifest_rows, "base", tasks_of(SEPARATED_BASELINE))
    for each_index, each_input in enumerate(SEPARATED_TREATMENT):
        add_trial(
            tmp_path,
            all_manifest_rows,
            [make_record("m1", model="model-b", uncached=each_input)],
            arm="treat",
            task_id="task-1",
            trial_id=f"t{each_index + 1}",
            model="model-b",
            outcome="pass",
        )
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    comparison = compare(load_arm_pair(tmp_path, "h", "base", "treat"))
    assert (comparison.baseline.model, comparison.treatment.model) == ("model-a", "model-b")
    assert not comparison.has_shared_settings
    assert comparison.verdict == INSUFFICIENT_DATA_VERDICT


def test_effort_mismatch_loads_and_the_rule_says_insufficient_data(tmp_path: Path) -> None:
    _pair_with_treatment_fields(tmp_path, reasoning_effort="low")
    comparison = compare(load_arm_pair(tmp_path, "h", "base", "treat"))
    assert not comparison.has_shared_settings
    assert comparison.verdict == INSUFFICIENT_DATA_VERDICT


def test_task_set_mismatch_names_the_extra_row(tmp_path: Path) -> None:
    build_pair_root(
        tmp_path,
        tasks_of(SEPARATED_BASELINE),
        {"task-1": SEPARATED_TREATMENT, "task-extra": SEPARATED_TREATMENT},
    )
    message = _refusal(tmp_path)
    assert message.startswith("trials.jsonl:11: task 'task-extra'")
    assert "'base'" in message


def test_ungraded_trial_names_its_row(tmp_path: Path) -> None:
    all_manifest_rows = build_pair_root(tmp_path, tasks_of(SEPARATED_BASELINE), tasks_of(SEPARATED_TREATMENT))
    all_manifest_rows[7]["outcome"] = None
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    assert _refusal(tmp_path).startswith("trials.jsonl:8: outcome is null")


def test_missing_arm_is_refused(tmp_path: Path) -> None:
    build_pair_root(tmp_path, tasks_of(SEPARATED_BASELINE), tasks_of(SEPARATED_TREATMENT))
    assert "arm 'absent'" in _refusal(tmp_path, treatment="absent")


def test_same_arm_twice_is_refused(tmp_path: Path) -> None:
    build_pair_root(tmp_path, tasks_of(SEPARATED_BASELINE), tasks_of(SEPARATED_TREATMENT))
    assert "differ" in _refusal(tmp_path, treatment="base")


def test_inconsistent_arm_is_refused_by_the_table_loader(tmp_path: Path) -> None:
    all_manifest_rows = build_pair_root(tmp_path, tasks_of(SEPARATED_BASELINE), tasks_of(SEPARATED_TREATMENT))
    all_manifest_rows[2]["output_tokens_final"] = False
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    assert _refusal(tmp_path).startswith("trials.jsonl:3: output_tokens_final False")


def test_order_of_manifest_rows_does_not_change_samples(tmp_path: Path) -> None:
    all_manifest_rows = build_pair_root(
        tmp_path, tasks_of(SEPARATED_BASELINE, SEPARATED_BASELINE), tasks_of(SEPARATED_TREATMENT, [1, 2, 3, 4, 5])
    )
    forward_pair = load_arm_pair(tmp_path, "h", "base", "treat")
    write_jsonl(tmp_path / "trials.jsonl", list(reversed(all_manifest_rows)))
    reversed_pair = load_arm_pair(tmp_path, "h", "base", "treat")
    assert forward_pair.baseline.inputs_by_task == reversed_pair.baseline.inputs_by_task
    assert forward_pair.treatment.inputs_by_task == reversed_pair.treatment.inputs_by_task


def test_trials_order_by_trial_number_so_t10_follows_t9(tmp_path: Path) -> None:
    all_inputs = [1000 + each_index for each_index in range(10)]
    build_pair_root(tmp_path, tasks_of(all_inputs), tasks_of(all_inputs))
    pair = load_arm_pair(tmp_path, "h", "base", "treat")
    assert pair.baseline.inputs_by_task["task-1"] == tuple(all_inputs)
    assert pair.treatment.inputs_by_task["task-1"] == tuple(all_inputs)
