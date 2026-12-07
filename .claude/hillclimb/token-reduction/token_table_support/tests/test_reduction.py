"""Check the results table's per-row input reduction against the step's baseline arm."""

from __future__ import annotations

import re
from pathlib import Path

from comparison_support.tests.sample_arms import (
    SEPARATED_BASELINE,
    add_arm,
    build_reference_root,
    run_compare,
    tasks_of,
    write_arms_file,
    write_ladder_file,
)
from token_table_support.tests.sample_tree import (
    assert_fails_naming,
    run_cli,
    write_jsonl,
)

REDUCTION_TITLE = "input reduction vs step baseline"
POOLED_FACTOR_PATTERN = re.compile(
    r"^\| all tasks \|(?:[^|]*\|){8} (?P<factor>[^|]+) \|", re.MULTILINE
)


def _cell_by_arm(root: Path) -> dict[str, str]:
    completed = run_cli(root)
    assert completed.returncode == 0, completed.stderr
    all_lines = completed.stdout.split("\n")
    all_titles = [each.strip() for each in all_lines[0].strip("|").split("|")]
    assert REDUCTION_TITLE in all_titles
    title_index = all_titles.index(REDUCTION_TITLE)
    cell_by_arm: dict[str, str] = {}
    for each_line in all_lines[2:]:
        if not each_line.startswith("| "):
            break
        all_cells = [each.strip() for each in each_line.strip("|").split("|")]
        cell_by_arm[all_cells[1]] = all_cells[title_index]
    return cell_by_arm


def _pooled_factor_from_compare_arms(
    root: Path, harness: str, baseline: str, treatment: str
) -> str:
    completed = run_compare(
        root, "--harness", harness, "--baseline", baseline, "--treatment", treatment
    )
    assert completed.returncode == 0, completed.stderr
    pooled_match = POOLED_FACTOR_PATTERN.search(completed.stdout)
    assert pooled_match is not None, completed.stdout
    return pooled_match["factor"].strip()


def test_each_ladder_arm_shows_the_pooled_factor_compare_arms_reports(
    tmp_path: Path,
) -> None:
    build_reference_root(tmp_path)
    cell_by_arm = _cell_by_arm(tmp_path)
    for each_arm in ("lean-prefix-s1", "batched-turns-s1", "output-hygiene-s1"):
        assert cell_by_arm[each_arm] == _pooled_factor_from_compare_arms(
            tmp_path, "h", "baseline-s1", each_arm
        )
    assert cell_by_arm["lean-prefix-s1"] == "2.31x"
    assert cell_by_arm["batched-turns-s1"] == "2.61x"


def test_a_reference_pair_never_supplies_the_row_factor(tmp_path: Path) -> None:
    build_reference_root(tmp_path)
    reference_factor = _pooled_factor_from_compare_arms(
        tmp_path, "h", "lean-prefix-s1", "batched-turns-s1"
    )
    assert reference_factor == "1.13x"
    assert _cell_by_arm(tmp_path)["batched-turns-s1"] == "2.61x"


def test_baseline_and_legacy_rows_show_no_factor(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(tmp_path, all_manifest_rows, "baseline-s1", tasks_of(SEPARATED_BASELINE))
    add_arm(tmp_path, all_manifest_rows, "baseline", tasks_of(SEPARATED_BASELINE))
    add_arm(tmp_path, all_manifest_rows, "plain", tasks_of([100, 110, 120, 130, 140]))
    add_arm(tmp_path, all_manifest_rows, "lean-s2", tasks_of([100, 110, 120, 130, 140]))
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    write_ladder_file(tmp_path)
    cell_by_arm = _cell_by_arm(tmp_path)
    assert cell_by_arm == {
        "baseline": "-",
        "plain": "-",
        "baseline-s1": "-",
        "lean-s2": "-",
    }


def test_an_arm_the_comparison_refuses_shows_not_comparable(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(tmp_path, all_manifest_rows, "baseline-s1", tasks_of(SEPARATED_BASELINE))
    add_arm(
        tmp_path, all_manifest_rows, "lean-s1", {"task-9": [100, 110, 120, 130, 140]}
    )
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    write_ladder_file(tmp_path)
    assert _cell_by_arm(tmp_path)["lean-s1"] == "not comparable"


def test_one_token_change_in_a_record_changes_the_factor_and_fails_check(
    tmp_path: Path,
) -> None:
    build_reference_root(tmp_path)
    assert run_cli(tmp_path, "--write").returncode == 0
    assert run_cli(tmp_path, "--check").returncode == 0
    records_path = tmp_path / "usage_records/h/lean-prefix-s1/task-1/t1.jsonl"
    records_path.write_bytes(
        records_path.read_bytes().replace(
            b'"input_tokens": 500', b'"input_tokens": 800'
        )
    )
    assert _cell_by_arm(tmp_path)["lean-prefix-s1"] == "2.07x"
    check_result = run_cli(tmp_path, "--check")
    assert check_result.returncode == 1
    assert "-| h | lean-prefix-s1 |" in check_result.stdout
    assert "+| h | lean-prefix-s1 |" in check_result.stdout
    assert "| 2.07x |" in check_result.stdout


def test_an_arms_file_reference_leaves_the_arm_paired_with_its_step_baseline(
    tmp_path: Path,
) -> None:
    build_reference_root(tmp_path)
    write_arms_file(
        tmp_path,
        [
            {"harness": "h", "arm": "baseline-s1", "ladder_step": 1},
            {"harness": "h", "arm": "lean-prefix-s1", "ladder_step": 1},
            {
                "harness": "h",
                "arm": "batched-turns-s1",
                "ladder_step": 1,
                "reference_arm": "lean-prefix-s1",
            },
            {
                "harness": "h",
                "arm": "output-hygiene-s1",
                "ladder_step": 1,
                "reference_arm": "lean-prefix-s1",
            },
        ],
    )
    cell_by_arm = _cell_by_arm(tmp_path)
    assert cell_by_arm["output-hygiene-s1"] == "2.61x"


def test_an_arm_with_zero_summed_input_shows_undefined(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(tmp_path, all_manifest_rows, "baseline-s1", tasks_of(SEPARATED_BASELINE))
    add_arm(tmp_path, all_manifest_rows, "empty-s1", tasks_of([0, 0, 0, 0, 0]))
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    write_ladder_file(tmp_path)
    assert _cell_by_arm(tmp_path)["empty-s1"] == "undefined"


def test_two_baseline_arms_in_one_step_are_invalid_input(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(tmp_path, all_manifest_rows, "baseline-s1", tasks_of(SEPARATED_BASELINE))
    add_arm(tmp_path, all_manifest_rows, "baseline", tasks_of(SEPARATED_BASELINE))
    add_arm(tmp_path, all_manifest_rows, "lean-s1", tasks_of([100, 110, 120, 130, 140]))
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    write_ladder_file(tmp_path)
    write_arms_file(tmp_path, [{"harness": "h", "arm": "baseline", "ladder_step": 1}])
    assert_fails_naming(tmp_path, "baseline-s1", "has two baseline arms")


def test_a_refused_reference_arm_is_invalid_input(tmp_path: Path) -> None:
    build_reference_root(tmp_path)
    write_arms_file(
        tmp_path,
        [{"harness": "h", "arm": "batched-turns-s1", "ladder_step": 1, "reference_arm": "batched-turns-s1"}],
    )
    assert_fails_naming(tmp_path, "arms.json", "names its own arm")
