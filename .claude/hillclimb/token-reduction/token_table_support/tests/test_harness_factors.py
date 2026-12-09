"""Check the reduction-factor-per-harness section of the results table."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from comparison_support.tests.sample_arms import (
    SEPARATED_BASELINE,
    SEPARATED_TREATMENT,
    STACKED_INPUTS,
    add_arm,
    build_reference_root,
    tasks_of,
    write_arms_file,
    write_ladder_file,
)
from token_table_support.tests.sample_tree import (
    assert_fails_naming,
    run_cli,
    write_jsonl,
)

SECTION_TITLE_LINE = (
    "| harness | line | arm | ladder step | model | reasoning effort | input reduction vs step baseline"
    " | verdict | 100x target met | output per trial (mean) | step baseline output per trial (mean) |"
)
HEADLINE = "headline (zero configuration)"
COLD = "cold arm"
BEST = "best measured arm (selected after the run)"


def _declare(
    root: Path, harness: str, headline_arm: str, all_cold_arms: Sequence[str]
) -> None:
    shipped_document = {
        "harnesses": {
            harness: {"headline_arm": headline_arm, "cold_arms": list(all_cold_arms)}
        }
    }
    (root / "shipped_arms.json").write_bytes(
        (json.dumps(shipped_document) + "\n").encode("utf-8")
    )


def _section_lines(root: Path) -> list[list[str]]:
    completed = run_cli(root)
    assert completed.returncode == 0, completed.stderr
    all_lines = completed.stdout.split("\n")
    assert SECTION_TITLE_LINE in all_lines, completed.stdout
    first_index = all_lines.index(SECTION_TITLE_LINE) + 2
    all_section_lines: list[list[str]] = []
    for each_line in all_lines[first_index:]:
        if not each_line.startswith("| "):
            break
        all_section_lines.append(
            [each.strip() for each in each_line.strip("|").split("|")]
        )
    return all_section_lines


def test_a_declared_cold_arm_with_no_records_shows_not_run(tmp_path: Path) -> None:
    build_reference_root(tmp_path)
    _declare(tmp_path, "h", "cold-unattended-s1", ["cold-unattended-s1"])
    headline_line, best_line = _section_lines(tmp_path)
    assert headline_line == [
        "h",
        HEADLINE,
        "cold-unattended-s1",
        "-",
        "-",
        "-",
        "not run",
        "-",
        "no",
        "-",
        "-",
    ]
    assert best_line[:9] == [
        "h",
        BEST,
        "batched-turns-s1",
        "1",
        "model-a",
        "high",
        "2.61x",
        "ship-eligible",
        "no",
    ]


def test_the_headline_is_the_declared_cold_arm_and_never_the_best_arm(
    tmp_path: Path,
) -> None:
    build_reference_root(tmp_path)
    _declare(tmp_path, "h", "lean-prefix-s1", ["lean-prefix-s1"])
    headline_line, best_line = _section_lines(tmp_path)
    assert headline_line == [
        "h",
        HEADLINE,
        "lean-prefix-s1",
        "1",
        "model-a",
        "high",
        "2.31x",
        "ship-eligible",
        "no",
        "0",
        "0",
    ]
    assert best_line[2] == "batched-turns-s1"
    assert best_line[6] == "2.61x"


def test_a_second_cold_arm_with_records_gets_its_own_line_and_leaves_the_headline(
    tmp_path: Path,
) -> None:
    build_reference_root(tmp_path)
    _declare(
        tmp_path,
        "h",
        "lean-prefix-s1",
        ["lean-prefix-s1", "output-hygiene-s1", "cold-tools-s1"],
    )
    all_lines = _section_lines(tmp_path)
    assert [each[1:3] for each in all_lines] == [
        [HEADLINE, "lean-prefix-s1"],
        [COLD, "output-hygiene-s1"],
        [COLD, "cold-tools-s1"],
        [BEST, "batched-turns-s1"],
    ]
    assert all_lines[1][6:9] == ["2.61x", "ship-eligible", "no"]
    assert all_lines[2][6] == "not run"


def test_an_inferior_success_arm_never_becomes_the_best_arm(tmp_path: Path) -> None:
    build_reference_root(tmp_path)
    all_manifest_rows = [
        json.loads(each_line)
        for each_line in (tmp_path / "trials.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    add_arm(
        tmp_path,
        all_manifest_rows,
        "tiny-s1",
        tasks_of([10, 11, 12, 13, 14]),
        fails_by_task={"task-1": 2},
    )
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    _declare(tmp_path, "h", "lean-prefix-s1", ["lean-prefix-s1"])
    best_line = _section_lines(tmp_path)[-1]
    assert best_line[2] == "batched-turns-s1"


def test_a_no_effect_arm_never_becomes_the_best_arm(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(tmp_path, all_manifest_rows, "baseline-s1", tasks_of(SEPARATED_BASELINE))
    add_arm(
        tmp_path, all_manifest_rows, "near-s1", tasks_of([990, 1000, 1010, 1020, 1030])
    )
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    write_ladder_file(tmp_path)
    _declare(tmp_path, "h", "near-s1", ["near-s1"])
    headline_line, best_line = _section_lines(tmp_path)
    assert headline_line[6:9] == ["1.19x", "no-effect", "no"]
    assert best_line == ["h", BEST, "none", "-", "-", "-", "-", "-", "no", "-", "-"]


def test_legacy_arms_and_reference_pairs_never_supply_a_factor(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(tmp_path, all_manifest_rows, "baseline-s1", tasks_of(SEPARATED_BASELINE))
    add_arm(
        tmp_path,
        all_manifest_rows,
        "lean-prefix-s1",
        tasks_of([5000, 5010, 5020, 5030, 5040]),
    )
    add_arm(tmp_path, all_manifest_rows, "batched-turns-s1", tasks_of(STACKED_INPUTS))
    add_arm(tmp_path, all_manifest_rows, "baseline", tasks_of(SEPARATED_BASELINE))
    add_arm(tmp_path, all_manifest_rows, "plain", tasks_of([1, 2, 3, 4, 5]))
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    write_ladder_file(tmp_path)
    write_arms_file(
        tmp_path,
        [
            {
                "harness": "h",
                "arm": "batched-turns-s1",
                "ladder_step": 1,
                "reference_arm": "lean-prefix-s1",
            }
        ],
    )
    _declare(tmp_path, "h", "plain", ["plain"])
    headline_line, best_line = _section_lines(tmp_path)
    assert headline_line[2:9] == ["plain", "-", "model-a", "high", "-", "-", "no"]
    assert best_line[2] == "batched-turns-s1"
    assert best_line[6] == "2.61x"
    assert "10.91x" not in run_cli(tmp_path).stdout


def test_the_headline_meets_the_target_at_100x_and_a_ship_eligible_verdict(
    tmp_path: Path,
) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(
        tmp_path,
        all_manifest_rows,
        "baseline-s1",
        tasks_of([each * 100 for each in SEPARATED_BASELINE]),
    )
    add_arm(tmp_path, all_manifest_rows, "cold-s1", tasks_of(SEPARATED_TREATMENT))
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    write_ladder_file(tmp_path)
    _declare(tmp_path, "h", "cold-s1", ["cold-s1"])
    headline_line, best_line = _section_lines(tmp_path)
    assert headline_line[6:9] == ["1,000.00x", "ship-eligible", "yes"]
    assert best_line[2] == "cold-s1"
    assert best_line[8] == "no"


def test_a_harness_with_ladder_arms_and_no_declaration_shows_not_declared(
    tmp_path: Path,
) -> None:
    build_reference_root(tmp_path)
    _declare(tmp_path, "other", "cold-s1", ["cold-s1"])
    all_lines = _section_lines(tmp_path)
    assert [each[:3] for each in all_lines] == [
        ["h", HEADLINE, "not declared"],
        ["h", BEST, "batched-turns-s1"],
        ["other", HEADLINE, "cold-s1"],
        ["other", BEST, "none"],
    ]
    assert all_lines[0][6] == "-"


def test_partial_output_is_marked_beside_the_factor(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(
        tmp_path,
        all_manifest_rows,
        "baseline-s1",
        tasks_of(SEPARATED_BASELINE),
        has_final_usage=False,
    )
    add_arm(
        tmp_path,
        all_manifest_rows,
        "cold-s1",
        tasks_of(SEPARATED_TREATMENT),
        has_final_usage=False,
    )
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    write_ladder_file(tmp_path)
    _declare(tmp_path, "h", "cold-s1", ["cold-s1"])
    headline_line = _section_lines(tmp_path)[0]
    assert headline_line[9:] == ["0 (partial)", "0 (partial)"]


def test_one_token_change_in_a_record_changes_the_headline_and_fails_check(
    tmp_path: Path,
) -> None:
    build_reference_root(tmp_path)
    _declare(tmp_path, "h", "lean-prefix-s1", ["lean-prefix-s1"])
    assert run_cli(tmp_path, "--write").returncode == 0
    assert run_cli(tmp_path, "--check").returncode == 0
    records_path = tmp_path / "usage_records/h/lean-prefix-s1/task-1/t1.jsonl"
    records_path.write_bytes(
        records_path.read_bytes().replace(
            b'"input_tokens": 500', b'"input_tokens": 800'
        )
    )
    assert _section_lines(tmp_path)[0][6] == "2.07x"
    check_result = run_cli(tmp_path, "--check")
    assert check_result.returncode == 1
    assert f"-| h | {HEADLINE} | lean-prefix-s1 |" in check_result.stdout
    assert f"+| h | {HEADLINE} | lean-prefix-s1 |" in check_result.stdout


def test_no_declaration_file_leaves_the_table_without_a_section(tmp_path: Path) -> None:
    build_reference_root(tmp_path)
    completed = run_cli(tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert SECTION_TITLE_LINE not in completed.stdout


@pytest.mark.parametrize(
    ("declaration_bytes", "expected_text"),
    [
        (b"[1]\n", "must be an object whose 'harnesses' is an object"),
        (
            b'{"harnesses": {"h": {"headline_arm": "a-s1", "cold_arms": ["b-s1"]}}}\n',
            "must be one of cold_arms",
        ),
        (
            b'{"harnesses": {"h": {"headline_arm": "a-s1", "cold_arms": ["a-s1", "a-s1"]}}}\n',
            "lists an arm twice",
        ),
        (
            b'{"harnesses": {"h": {"headline_arm": "a b", "cold_arms": ["a b"]}}}\n',
            "must match",
        ),
        (
            b'{"harnesses": {"h": {"headline_arm": "a-s1"}}}\n',
            "cold_arms: must be a list",
        ),
        (b"{", "malformed JSON"),
        (b"\xff\xfe{}", "build_table: shipped_arms.json: not UTF-8 text"),
    ],
)
def test_a_malformed_declaration_is_invalid_input(
    tmp_path: Path, declaration_bytes: bytes, expected_text: str
) -> None:
    build_reference_root(tmp_path)
    (tmp_path / "shipped_arms.json").write_bytes(declaration_bytes)
    assert_fails_naming(tmp_path, "shipped_arms.json", expected_text)


def test_the_committed_declaration_names_the_claude_code_cold_arm() -> None:
    eval_root = Path(__file__).resolve().parents[2]
    shipped_document = json.loads(
        (eval_root / "shipped_arms.json").read_text(encoding="utf-8")
    )
    assert shipped_document == {
        "harnesses": {
            "claude-code": {
                "headline_arm": "cold-unattended-s1",
                "cold_arms": ["cold-unattended-s1"],
            }
        }
    }


def test_a_refused_headline_pair_shows_not_comparable(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(tmp_path, all_manifest_rows, "baseline-s1", tasks_of(SEPARATED_BASELINE))
    add_arm(tmp_path, all_manifest_rows, "cold-s1", {"task-9": SEPARATED_TREATMENT})
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    write_ladder_file(tmp_path)
    _declare(tmp_path, "h", "cold-s1", ["cold-s1"])
    headline_line = _section_lines(tmp_path)[0]
    assert headline_line[2:9] == ["cold-s1", "1", "model-a", "high", "not comparable", "-", "no"]
    assert headline_line[10] == "0"


def test_a_cold_arm_line_never_meets_the_target(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(tmp_path, all_manifest_rows, "baseline-s1", tasks_of([each * 100 for each in SEPARATED_BASELINE]))
    add_arm(tmp_path, all_manifest_rows, "cold-s1", tasks_of(SEPARATED_BASELINE))
    add_arm(tmp_path, all_manifest_rows, "cold-tools-s1", tasks_of(SEPARATED_TREATMENT))
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    write_ladder_file(tmp_path)
    _declare(tmp_path, "h", "cold-s1", ["cold-s1", "cold-tools-s1"])
    headline_line, cold_line, best_line = _section_lines(tmp_path)
    assert headline_line[6:9] == ["100.00x", "ship-eligible", "yes"]
    assert cold_line[2] == "cold-tools-s1"
    assert cold_line[6:9] == ["1,000.00x", "ship-eligible", "no"]
    assert best_line[2] == "cold-tools-s1"
