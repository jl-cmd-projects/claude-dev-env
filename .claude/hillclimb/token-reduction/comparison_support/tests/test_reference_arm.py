"""Check comparisons against a pre-registered reference arm that an arm names in ``arms.json``."""

from __future__ import annotations

from pathlib import Path

import pytest

from compare_arms import required_section_keys
from comparison_support.arm_samples import ComparisonRunFatal, load_arm_pair
from comparison_support.config.constants import (
    INFERIOR_SUCCESS_VERDICT,
    INSUFFICIENT_DATA_VERDICT,
    SHIP_ELIGIBLE_VERDICT,
)
from comparison_support.decision import Comparison, compare
from comparison_support.ladder import load_reference_arms
from comparison_support.ladder_summary import render_ladder_summary
from comparison_support.sections import SectionKey, section_heading
from comparison_support.tests.sample_arms import (
    REFERENCE_INPUTS,
    add_arm,
    build_reference_root,
    run_compare,
    tasks_of,
    write_arms_file,
)
from token_table_support.config.constants import INVALID_INPUT_EXIT_CODE
from token_table_support.records import TableBuildRunFatal
from token_table_support.tests.sample_tree import write_jsonl

REFERENCE_KEY = SectionKey("h", "lean-prefix-s1", "batched-turns-s1")


def _compare_reference(root: Path) -> Comparison:
    return compare(load_arm_pair(root, "h", "lean-prefix-s1", "batched-turns-s1"))


def _comparisons_text(root: Path) -> str:
    return (root / "comparisons.md").read_text(encoding="utf-8")


def test_should_read_each_declared_reference_arm(tmp_path: Path) -> None:
    build_reference_root(tmp_path)
    assert load_reference_arms(tmp_path) == {
        ("h", "batched-turns-s1"): "lean-prefix-s1"
    }


def test_should_read_no_reference_arms_without_an_arms_file(tmp_path: Path) -> None:
    assert load_reference_arms(tmp_path) == {}


@pytest.mark.parametrize(
    ("reference_arm", "expected_text"),
    [
        ("", "reference_arm must match"),
        (7, "reference_arm must match"),
        ("bad name", "reference_arm must match"),
        ("x-s1", "names its own arm"),
    ],
)
def test_should_refuse_a_reference_arm_that_is_not_another_arm_name(
    tmp_path: Path, reference_arm: object, expected_text: str
) -> None:
    write_arms_file(
        tmp_path,
        [
            {
                "harness": "h",
                "arm": "x-s1",
                "ladder_step": 1,
                "reference_arm": reference_arm,
            }
        ],
    )
    with pytest.raises(TableBuildRunFatal, match=expected_text):
        load_reference_arms(tmp_path)


def test_should_require_the_reference_pair_beside_the_baseline_pair(
    tmp_path: Path,
) -> None:
    build_reference_root(tmp_path)
    all_keys = required_section_keys(tmp_path)
    assert REFERENCE_KEY in all_keys
    assert SectionKey("h", "baseline-s1", "batched-turns-s1") in all_keys
    assert SectionKey("h", "baseline-s1", "lean-prefix-s1") in all_keys
    assert SectionKey("h", "lean-prefix-s1", "output-hygiene-s1") not in all_keys


def test_should_judge_the_increment_against_the_reference_run_total_range(
    tmp_path: Path,
) -> None:
    build_reference_root(tmp_path)
    assert load_arm_pair(tmp_path, "h", "lean-prefix-s1", "batched-turns-s1").is_reference_pair
    comparison = _compare_reference(tmp_path)
    assert comparison.baseline.arm == "lean-prefix-s1"
    assert comparison.pooled_difference == 60
    assert comparison.baseline_run_range == 40
    assert comparison.verdict == SHIP_ELIGIBLE_VERDICT


def test_should_keep_a_baseline_pair_out_of_the_reference_role(tmp_path: Path) -> None:
    build_reference_root(tmp_path)
    assert not load_arm_pair(tmp_path, "h", "baseline-s1", "batched-turns-s1").is_reference_pair


def test_should_refuse_a_treatment_pair_no_reference_arm_declares(
    tmp_path: Path,
) -> None:
    build_reference_root(tmp_path)
    with pytest.raises(
        ComparisonRunFatal, match="comparison pairs the step's baseline arm"
    ):
        load_arm_pair(tmp_path, "h", "lean-prefix-s1", "output-hygiene-s1")
    with pytest.raises(
        ComparisonRunFatal, match="comparison pairs the step's baseline arm"
    ):
        load_arm_pair(tmp_path, "h", "batched-turns-s1", "lean-prefix-s1")


def test_should_refuse_a_declared_reference_arm_without_trials(tmp_path: Path) -> None:
    build_reference_root(tmp_path)
    write_arms_file(
        tmp_path,
        [
            {
                "harness": "h",
                "arm": "batched-turns-s1",
                "ladder_step": 1,
                "reference_arm": "tidy-s2",
            }
        ],
    )
    with pytest.raises(TableBuildRunFatal, match="has no rows"):
        load_arm_pair(tmp_path, "h", "tidy-s2", "batched-turns-s1")


def test_should_refuse_a_reference_arm_without_trials_on_the_command_line(
    tmp_path: Path,
) -> None:
    build_reference_root(tmp_path)
    write_arms_file(
        tmp_path,
        [
            {
                "harness": "h",
                "arm": "output-hygiene-s1",
                "ladder_step": 1,
                "reference_arm": "unrun-s1",
            }
        ],
    )
    completed = run_compare(
        tmp_path,
        "--harness",
        "h",
        "--baseline",
        "unrun-s1",
        "--treatment",
        "output-hygiene-s1",
    )
    assert completed.returncode == INVALID_INPUT_EXIT_CODE
    assert "arm 'unrun-s1' has no rows" in completed.stderr
    assert SectionKey(
        "h", "unrun-s1", "output-hygiene-s1"
    ) not in required_section_keys(tmp_path)


@pytest.mark.parametrize(
    "all_stacked_fields",
    [
        {"model": "claude-opus-5-5"},
        {"reasoning_effort": "low"},
        {"account_digest": "b1b1b1b1b1b1"},
        {"grader_digest": "d1d1d1d1d1d1"},
    ],
    ids=["model", "effort", "account", "grader"],
)
def test_should_be_insufficient_data_when_the_reference_pair_does_not_share_its_setting(
    tmp_path: Path, all_stacked_fields: dict[str, object]
) -> None:
    build_reference_root(tmp_path, all_stacked_fields=all_stacked_fields)
    assert _compare_reference(tmp_path).verdict == INSUFFICIENT_DATA_VERDICT


def test_should_write_the_reference_pair_and_state_its_noise_floor(
    tmp_path: Path,
) -> None:
    build_reference_root(tmp_path)
    assert run_compare(tmp_path, "--write").returncode == 0
    written = _comparisons_text(tmp_path)
    assert "## h: lean-prefix-s1 versus batched-turns-s1\n" in written
    assert "## h: baseline-s1 versus batched-turns-s1\n" in written
    assert (
        "Reference pair: `batched-turns-s1` names `lean-prefix-s1` as its pre-registered reference arm,"
        " so `lean-prefix-s1` takes the baseline role and the noise floor is the range of"
        " `lean-prefix-s1`'s own run totals."
    ) in written
    assert run_compare(tmp_path, "--check").returncode == 0


def test_should_list_a_reference_pair_in_the_summary_with_no_ladder_failure_cell(
    tmp_path: Path,
) -> None:
    build_reference_root(tmp_path, stacked_fails={"task-1": 2})
    assert _compare_reference(tmp_path).verdict == INFERIOR_SUCCESS_VERDICT
    assert run_compare(tmp_path, "--write").returncode == 0
    written = _comparisons_text(tmp_path)
    assert (
        "| h | 1 | model-a | high | lean-prefix-s1 | batched-turns-s1 | inferior-success | - |"
        in written
    )
    section_start = written.index("## h: lean-prefix-s1 versus batched-turns-s1")
    section_text = written[section_start : written.index("\n## ", section_start)]
    assert "Ladder failure" not in section_text
    assert run_compare(tmp_path, "--check").returncode == 0


def _summary_section(key: SectionKey, verdict: str) -> str:
    return (
        f"{section_heading(key)}\n\nLadder step 1. Model `m`, reasoning effort `medium`. Unit: one trial.\n\n"
        f"Verdict: **{verdict}**\n"
    )


def test_should_leave_the_step_status_to_the_baseline_pairs() -> None:
    baseline_key = SectionKey("h", "baseline-s1", "batched-turns-s1")
    text_by_key = {
        baseline_key: _summary_section(baseline_key, SHIP_ELIGIBLE_VERDICT),
        REFERENCE_KEY: _summary_section(REFERENCE_KEY, INFERIOR_SUCCESS_VERDICT),
    }
    summary = render_ladder_summary(
        text_by_key,
        {baseline_key: 1, REFERENCE_KEY: 1},
        {("h", 1): frozenset({"batched-turns-s1"})},
        frozenset({REFERENCE_KEY}),
    )
    assert (
        "| h | 1 | m | medium | lean-prefix-s1 | batched-turns-s1 | inferior-success | - |"
        in summary
    )
    assert summary.endswith("- h step 1: passed\n")


def test_should_write_no_reference_pair_when_arms_json_declares_none(tmp_path: Path) -> None:
    build_reference_root(tmp_path)
    write_arms_file(
        tmp_path,
        [
            {"harness": "h", "arm": each_arm, "ladder_step": 1}
            for each_arm in ("baseline-s1", "lean-prefix-s1", "batched-turns-s1", "output-hygiene-s1")
        ],
    )
    assert load_reference_arms(tmp_path) == {}
    assert REFERENCE_KEY not in required_section_keys(tmp_path)
    assert run_compare(tmp_path, "--write").returncode == 0
    written = _comparisons_text(tmp_path)
    assert "Reference pair" not in written
    assert "lean-prefix-s1 versus batched-turns-s1" not in written
    assert written.endswith("- h step 1: passed\n")


@pytest.mark.parametrize("reference_arm", ["baseline-s1", "baseline"])
def test_should_refuse_a_reference_arm_that_is_a_baseline(tmp_path: Path, reference_arm: str) -> None:
    write_arms_file(
        tmp_path,
        [{"harness": "h", "arm": "batched-turns-s1", "ladder_step": 1, "reference_arm": reference_arm}],
    )
    with pytest.raises(TableBuildRunFatal, match="names a baseline arm"):
        load_reference_arms(tmp_path)


def test_should_exit_two_when_a_declared_reference_with_trials_sits_on_another_step(tmp_path: Path) -> None:
    all_manifest_rows = build_reference_root(tmp_path)
    add_arm(tmp_path, all_manifest_rows, "lean-prefix-s2", tasks_of(REFERENCE_INPUTS))
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    write_arms_file(
        tmp_path,
        [{"harness": "h", "arm": "batched-turns-s1", "ladder_step": 1, "reference_arm": "lean-prefix-s2"}],
    )
    (tmp_path / "comparisons.md").write_bytes(b"# Arm comparisons\n")
    for each_flag in ("--write", "--check"):
        completed = run_compare(tmp_path, each_flag)
        assert completed.returncode == INVALID_INPUT_EXIT_CODE
        assert "a comparison pairs arms of one ladder step only" in completed.stderr


@pytest.mark.parametrize("arm", ["baseline-s1", "baseline"])
def test_should_refuse_a_baseline_arm_that_declares_a_reference(tmp_path: Path, arm: str) -> None:
    write_arms_file(tmp_path, [{"harness": "h", "arm": arm, "reference_arm": "lean-prefix-s1"}])
    with pytest.raises(TableBuildRunFatal, match="only a treatment arm names a reference"):
        load_reference_arms(tmp_path)


def test_should_refuse_reference_arms_that_form_a_cycle(tmp_path: Path) -> None:
    write_arms_file(
        tmp_path,
        [
            {"harness": "h", "arm": "batched-turns-s1", "reference_arm": "lean-prefix-s1"},
            {"harness": "h", "arm": "lean-prefix-s1", "reference_arm": "batched-turns-s1"},
        ],
    )
    with pytest.raises(TableBuildRunFatal, match="form a cycle"):
        load_reference_arms(tmp_path)


def test_should_accept_a_chain_of_reference_arms(tmp_path: Path) -> None:
    write_arms_file(
        tmp_path,
        [
            {"harness": "h", "arm": "output-hygiene-s1", "reference_arm": "batched-turns-s1"},
            {"harness": "h", "arm": "batched-turns-s1", "reference_arm": "lean-prefix-s1"},
        ],
    )
    assert load_reference_arms(tmp_path) == {
        ("h", "output-hygiene-s1"): "batched-turns-s1",
        ("h", "batched-turns-s1"): "lean-prefix-s1",
    }


def test_should_refuse_an_arm_that_declares_two_references(tmp_path: Path) -> None:
    write_arms_file(
        tmp_path,
        [
            {"harness": "h", "arm": "batched-turns-s1", "ladder_step": 1, "reference_arm": "lean-prefix-s1"},
            {"harness": "h", "arm": "batched-turns-s1", "reference_arm": "tidy-s1"},
        ],
    )
    with pytest.raises(TableBuildRunFatal, match="declares a reference_arm twice"):
        load_reference_arms(tmp_path)
