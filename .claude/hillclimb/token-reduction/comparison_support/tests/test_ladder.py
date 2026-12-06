"""Check how each arm's ladder step is named and how the baseline-too-weak thresholds are read."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from comparison_support.ladder import (
    ArmStep,
    arm_step,
    baseline_arm_of,
    load_baseline_too_weak_thresholds,
    load_defined_arms,
    load_ladder_steps,
    step_label,
)
from comparison_support.tests.sample_arms import write_arms_file, write_ladder_file
from token_table_support.records import TableBuildRunFatal

ALL_LEGACY_ARM_NAMES = (
    "baseline",
    "reduced-tool-schema",
    "no-mcp-servers",
    "reduced-tools-no-mcp",
)


@pytest.mark.parametrize("arm", ALL_LEGACY_ARM_NAMES)
def test_should_read_every_committed_arm_name_as_legacy(arm: str) -> None:
    assert arm_step("claude-code", arm, {}) == ArmStep(base_arm=arm, ladder_step=None)


@pytest.mark.parametrize(
    ("arm", "expected"),
    [
        ("baseline-s1", ArmStep("baseline", 1)),
        ("no-mcp-servers-s2", ArmStep("no-mcp-servers", 2)),
        ("reduced-tools-no-mcp-s3", ArmStep("reduced-tools-no-mcp", 3)),
        ("baseline-s12", ArmStep("baseline", 12)),
    ],
)
def test_should_fall_back_to_the_arm_name_suffix(arm: str, expected: ArmStep) -> None:
    assert arm_step("claude-code", arm, {}) == expected


@pytest.mark.parametrize(
    "arm", ["baseline-s0", "baseline-s", "baseline-s01", "baseline_s1", "baseline.s1"]
)
def test_should_not_read_a_step_from_a_suffix_outside_the_grammar(arm: str) -> None:
    assert arm_step("claude-code", arm, {}).ladder_step is None


def test_should_take_the_step_from_arms_json_before_the_name(tmp_path: Path) -> None:
    write_arms_file(
        tmp_path,
        [
            {"harness": "claude-code", "arm": "baseline", "model": "claude-fable-5-2"},
            {"harness": "claude-code", "arm": "plain", "ladder_step": 2},
            {"harness": "claude-code", "arm": "baseline-s1", "ladder_step": 1},
        ],
    )
    step_by_arm = load_ladder_steps(tmp_path)
    assert step_by_arm == {
        ("claude-code", "plain"): 2,
        ("claude-code", "baseline-s1"): 1,
    }
    assert arm_step("claude-code", "plain", step_by_arm) == ArmStep("plain", 2)
    assert arm_step("claude-code", "baseline-s1", step_by_arm) == ArmStep("baseline", 1)
    assert arm_step("claude-code", "baseline", step_by_arm) == ArmStep("baseline", None)


def test_should_refuse_an_arms_json_step_that_disagrees_with_the_name(
    tmp_path: Path,
) -> None:
    write_arms_file(
        tmp_path, [{"harness": "claude-code", "arm": "baseline-s1", "ladder_step": 2}]
    )
    with pytest.raises(
        TableBuildRunFatal, match="has ladder_step 2 while its name ends in step 1"
    ):
        arm_step("claude-code", "baseline-s1", load_ladder_steps(tmp_path))


def test_should_read_no_steps_without_an_arms_file(tmp_path: Path) -> None:
    assert load_ladder_steps(tmp_path) == {}


def test_should_read_the_committed_arms_file_as_legacy_only() -> None:
    eval_root = Path(__file__).resolve().parents[2]
    step_by_arm = load_ladder_steps(eval_root)
    assert all(
        arm_step(*each_key, step_by_arm).ladder_step is not None
        for each_key in step_by_arm
    )
    assert arm_step("claude-code", "baseline", step_by_arm) == ArmStep("baseline", None)


@pytest.mark.parametrize("ladder_step", [0, -1, True, "1", 1.0, None])
def test_should_refuse_a_ladder_step_that_is_not_a_positive_integer(
    tmp_path: Path, ladder_step: object
) -> None:
    write_arms_file(
        tmp_path, [{"harness": "claude-code", "arm": "x", "ladder_step": ladder_step}]
    )
    with pytest.raises(
        TableBuildRunFatal,
        match=r"arms\.json: arms\[0\]: ladder_step must be a positive integer",
    ):
        load_ladder_steps(tmp_path)


@pytest.mark.parametrize(
    "file_bytes", [b"[]\n", b'{"arms": {}}\n', b"{", b'{"arms": [1]}\n']
)
def test_should_refuse_a_malformed_arms_file(tmp_path: Path, file_bytes: bytes) -> None:
    (tmp_path / "arms.json").write_bytes(file_bytes)
    with pytest.raises(TableBuildRunFatal, match=r"^arms\.json"):
        load_ladder_steps(tmp_path)


def test_should_refuse_one_arm_listed_twice_with_a_step(tmp_path: Path) -> None:
    write_arms_file(
        tmp_path,
        [
            {"harness": "h", "arm": "x-s1", "ladder_step": 1},
            {"harness": "h", "arm": "x-s1", "ladder_step": 1},
        ],
    )
    with pytest.raises(TableBuildRunFatal, match="is listed twice"):
        load_ladder_steps(tmp_path)


def test_should_pair_each_treatment_with_the_baseline_of_its_own_step() -> None:
    all_arm_names = {
        "baseline",
        "lean",
        "baseline-s1",
        "lean-s1",
        "baseline-s2",
        "lean-s2",
        "lean-s3",
    }
    assert baseline_arm_of("h", "lean", all_arm_names, {}) == "baseline"
    assert baseline_arm_of("h", "lean-s1", all_arm_names, {}) == "baseline-s1"
    assert baseline_arm_of("h", "lean-s2", all_arm_names, {}) == "baseline-s2"
    assert baseline_arm_of("h", "lean-s3", all_arm_names, {}) is None
    assert baseline_arm_of("h", "baseline-s1", all_arm_names, {}) is None


def test_should_never_pair_a_ladder_arm_with_the_legacy_baseline() -> None:
    assert baseline_arm_of("h", "lean-s1", {"baseline", "lean-s1"}, {}) is None


def test_should_refuse_a_step_with_two_baseline_arms() -> None:
    step_by_arm = {("h", "baseline"): 1}
    with pytest.raises(TableBuildRunFatal, match="step 1 has two baseline arms"):
        baseline_arm_of(
            "h", "lean-s1", {"baseline", "baseline-s1", "lean-s1"}, step_by_arm
        )


@pytest.mark.parametrize(
    ("pooled_minimum", "task_minimum"),
    [("4/5", "3/5"), (0.8, 0.6), ("0.8", "0.6")],
)
def test_should_read_the_thresholds_exactly_from_a_number_or_a_fraction(
    tmp_path: Path, pooled_minimum: object, task_minimum: object
) -> None:
    write_ladder_file(tmp_path, pooled_minimum, task_minimum)
    thresholds = load_baseline_too_weak_thresholds(tmp_path)
    assert thresholds.pooled_pass_fraction_minimum == Fraction(4, 5)
    assert thresholds.task_pass_fraction_minimum == Fraction(3, 5)


def test_should_refuse_a_ladder_comparison_without_a_ladder_file(
    tmp_path: Path,
) -> None:
    with pytest.raises(TableBuildRunFatal, match=r"^ladder\.json: is missing"):
        load_baseline_too_weak_thresholds(tmp_path)


@pytest.mark.parametrize(
    ("pooled_minimum", "expected_text"),
    [
        (True, "must be a number or a fraction string"),
        ("four fifths", "must be a number or a fraction string"),
        ("1/0", "must be a number or a fraction string"),
        (None, "must be a number or a fraction string"),
        ("6/5", "must lie from 0 to 1"),
        (-0.1, "must lie from 0 to 1"),
    ],
)
def test_should_refuse_a_threshold_that_is_not_a_fraction_from_zero_to_one(
    tmp_path: Path, pooled_minimum: object, expected_text: str
) -> None:
    write_ladder_file(tmp_path, pooled_minimum)
    with pytest.raises(TableBuildRunFatal, match=expected_text):
        load_baseline_too_weak_thresholds(tmp_path)


@pytest.mark.parametrize(
    "file_bytes",
    [
        b"{}\n",
        b'{"baseline_too_weak": {"pooled_pass_fraction_minimum": "4/5"}}\n',
        b"{",
    ],
)
def test_should_refuse_a_ladder_file_without_both_thresholds(
    tmp_path: Path, file_bytes: bytes
) -> None:
    (tmp_path / "ladder.json").write_bytes(file_bytes)
    with pytest.raises(TableBuildRunFatal, match=r"^ladder\.json"):
        load_baseline_too_weak_thresholds(tmp_path)


def test_should_read_every_defined_arm_with_or_without_a_step(tmp_path: Path) -> None:
    write_arms_file(
        tmp_path,
        [
            {"harness": "claude-code", "arm": "baseline"},
            {"harness": "claude-code", "arm": "tidy-s1"},
            {"harness": "claude-code", "arm": "plain", "ladder_step": 2},
        ],
    )
    assert load_defined_arms(tmp_path) == {
        ("claude-code", "baseline"),
        ("claude-code", "tidy-s1"),
        ("claude-code", "plain"),
    }


def test_should_read_no_defined_arms_without_an_arms_file(tmp_path: Path) -> None:
    assert load_defined_arms(tmp_path) == set()


def test_should_label_a_ladder_step_and_a_legacy_arm() -> None:
    assert step_label(2) == "step 2"
    assert step_label(None) == "legacy"
