"""Check the arm comparison command: report text, write, check and exit codes."""

from __future__ import annotations

from pathlib import Path

import pytest

from compare_arms import required_section_keys
from comparison_support.sections import SectionKey
from comparison_support.tests.sample_arms import (
    OVERLAPPING_TREATMENT,
    SEPARATED_BASELINE,
    SEPARATED_TREATMENT,
    add_arm,
    build_pair_root,
    run_compare,
    run_pair,
    tasks_of,
)
from token_table_support.config.constants import (
    DRIFT_EXIT_CODE,
    INVALID_INPUT_EXIT_CODE,
)
from token_table_support.tests.sample_tree import add_trial, make_record, write_jsonl

EXPECTED_REPORT = (
    "## h: base versus treat\n"
    "\n"
    "Model `model-a`, reasoning effort `high`. Unit: one trial, blocked by task."
    " Outcome: cumulative input tokens per trial (uncached, cache write and cache read)."
    " Pooled figures sum the per-task means.\n"
    "\n"
    "| task | baseline trials | treatment trials | baseline mean | treatment mean | baseline min"
    " | baseline max | baseline range | difference | reduction factor | exceeds baseline range"
    " | complete separation | Mann-Whitney p (treatment lower) | baseline passes | treatment passes |\n"
    "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |\n"
    "| task-1 | 5 | 5 | 1,200 | 120 | 1,000 | 1,400 | 400 | 1,080 | 10.00x | yes | yes"
    " | 1/252 (0.0040) | 5/5 | 5/5 |\n"
    "| task-2 | 5 | 5 | 1,200 | 1,160 | 1,000 | 1,400 | 400 | 40 | 1.03x | no | no"
    " | 47/126 (0.3730) | 5/5 | 4/5 |\n"
    "| all tasks | 10 | 10 | 2,400 | 1,280 | - | - | - | 1,120 | 1.88x | 1 of 2 | 1 of 2"
    " | - | 10/10 | 9/10 |\n"
    "\n"
    "- Pooled difference exceeds the range of the baseline run totals: yes"
    " (difference 1,120, run totals from 2,000 to 2,800, range 800)\n"
    "- Tasks whose difference exceeds their own baseline range, reported only: 1 of 2\n"
    "- Non-inferior task success: yes (pooled passes 9 against 10, largest task loss 1, allowed loss 1)\n"
    "- At least 5 trials per arm in every task: yes\n"
    "- Arms hold the same trial count in every task: yes\n"
    "- Arms agree on output_tokens_final: yes\n"
    "- Both arms ran on one recorded account_digest: yes (baseline a0a0a0a0a0a0 (10); treatment a0a0a0a0a0a0 (10))\n"
    "- Each arm ran one arm definition: yes\n"
    "- Both arms ran on one recorded grader_digest: yes (baseline c0c0c0c0c0c0 (10); treatment c0c0c0c0c0c0 (10))\n"
    "\n"
    "Records digest: `6310b6c8c7059c1c88932d1db331516cae5e639b0c1e82d3b2a815e79f335d61`\n"
    "\n"
    "Verdict: **ship-eligible**\n"
)


def _build_two_task_root(root: Path) -> list[dict[str, object]]:
    return build_pair_root(
        root,
        tasks_of(SEPARATED_BASELINE, SEPARATED_BASELINE),
        tasks_of(SEPARATED_TREATMENT, OVERLAPPING_TREATMENT),
        treatment_fails={"task-2": 1},
    )


def _assert_refused(root: Path, expected_text: str, *all_flags: str, treatment: str = "treat") -> None:
    completed = run_pair(root, *all_flags, treatment=treatment)
    assert completed.returncode == INVALID_INPUT_EXIT_CODE, completed.stderr
    assert completed.stdout == ""
    assert expected_text in completed.stderr
    assert "Traceback" not in completed.stderr


def test_prints_the_expected_report(tmp_path: Path) -> None:
    _build_two_task_root(tmp_path)
    completed = run_pair(tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == EXPECTED_REPORT


def test_report_is_independent_of_manifest_row_order(tmp_path: Path) -> None:
    all_manifest_rows = _build_two_task_root(tmp_path)
    write_jsonl(tmp_path / "trials.jsonl", list(reversed(all_manifest_rows)))
    assert run_pair(tmp_path).stdout == EXPECTED_REPORT


def test_write_is_idempotent_and_check_passes(tmp_path: Path) -> None:
    _build_two_task_root(tmp_path)
    assert run_pair(tmp_path, "--write").returncode == 0
    comparisons_path = tmp_path / "comparisons.md"
    first_bytes = comparisons_path.read_bytes()
    assert first_bytes == ("# Arm comparisons\n\n" + EXPECTED_REPORT).encode("utf-8")
    assert b"\r" not in first_bytes
    assert run_pair(tmp_path, "--write").returncode == 0
    assert comparisons_path.read_bytes() == first_bytes
    check_result = run_compare(tmp_path, "--check")
    assert check_result.returncode == 0, check_result.stdout + check_result.stderr


def test_write_appends_a_second_comparison_and_keeps_the_first(tmp_path: Path) -> None:
    all_manifest_rows = _build_two_task_root(tmp_path)
    assert run_pair(tmp_path, "--write").returncode == 0
    for each_task_id in ("task-1", "task-2"):
        for each_index, each_input in enumerate(SEPARATED_TREATMENT):
            add_trial(
                tmp_path,
                all_manifest_rows,
                [make_record("m1", uncached=each_input)],
                arm="alt",
                task_id=each_task_id,
                trial_id=f"t{each_index + 1}",
                outcome="pass",
            )
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    assert run_pair(tmp_path, "--write", treatment="alt").returncode == 0
    written = (tmp_path / "comparisons.md").read_text(encoding="utf-8")
    assert written.index("## h: base versus alt") < written.index("## h: base versus treat")
    assert written.endswith(EXPECTED_REPORT)
    assert "Verdict: **ship-eligible**" in written
    assert run_compare(tmp_path, "--check").returncode == 0


def test_write_replaces_the_section_after_records_change(tmp_path: Path) -> None:
    all_manifest_rows = _build_two_task_root(tmp_path)
    assert run_pair(tmp_path, "--write").returncode == 0
    all_manifest_rows[15]["outcome"] = "pass"
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    drift_result = run_compare(tmp_path, "--check")
    assert drift_result.returncode == DRIFT_EXIT_CODE
    assert "--- comparisons.md" in drift_result.stdout
    assert "+++ regenerated" in drift_result.stdout
    assert "+| all tasks | 10 | 10 |" in drift_result.stdout
    assert run_pair(tmp_path, "--write").returncode == 0
    assert run_compare(tmp_path, "--check").returncode == 0
    assert (tmp_path / "comparisons.md").read_text(encoding="utf-8").count("## h: base versus treat") == 1


def test_check_without_a_comparisons_file_reports_drift(tmp_path: Path) -> None:
    _build_two_task_root(tmp_path)
    completed = run_compare(tmp_path, "--check")
    assert completed.returncode == DRIFT_EXIT_CODE
    assert "comparisons.md" in completed.stderr


def test_check_of_a_section_the_rule_now_refuses_is_invalid_input(tmp_path: Path) -> None:
    all_manifest_rows = _build_two_task_root(tmp_path)
    assert run_pair(tmp_path, "--write").returncode == 0
    all_manifest_rows[0]["outcome"] = None
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    completed = run_compare(tmp_path, "--check")
    assert completed.returncode == INVALID_INPUT_EXIT_CODE
    assert "trials.jsonl:1: outcome is null" in completed.stderr


def test_refusals_exit_two_naming_the_row(tmp_path: Path) -> None:
    all_manifest_rows = _build_two_task_root(tmp_path)
    _assert_refused(tmp_path, "arm 'missing'", treatment="missing")
    _assert_refused(tmp_path, "differ", treatment="base")
    all_manifest_rows[12]["outcome"] = None
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    _assert_refused(tmp_path, "trials.jsonl:13: outcome is null")
    _assert_refused(tmp_path, "trials.jsonl:13", "--write")
    assert not (tmp_path / "comparisons.md").exists()


def test_comparisons_symbolic_link_is_refused(tmp_path: Path, make_symlink) -> None:
    _build_two_task_root(tmp_path)
    (tmp_path / "target.md").write_text("# Arm comparisons\n", encoding="utf-8")
    make_symlink(tmp_path / "comparisons.md", tmp_path / "target.md")
    _assert_refused(tmp_path, "comparisons.md: is a symbolic link", "--write")


def test_triple_is_required_without_check(tmp_path: Path) -> None:
    _build_two_task_root(tmp_path)
    assert run_compare(tmp_path).returncode == INVALID_INPUT_EXIT_CODE
    assert run_compare(tmp_path, "--check", "--harness", "h").returncode == INVALID_INPUT_EXIT_CODE


@pytest.mark.parametrize(
    ("relative_path", "old_bytes", "new_bytes"),
    [
        ("usage_records/h/treat/task-1/t1.jsonl", b'"output_tokens": 0', b'"output_tokens": 1'),
        ("usage_records/h/treat/task-1/t1.jsonl", b'"message_id": "m1"', b'"message_id": "m9"'),
        ("usage_records/h/base/task-2/t3.jsonl", b'"output_tokens": 0}', b'"output_tokens": 0} '),
        ("run_logs/h/base.jsonl", b'"grader_digest": "c0c0c0c0c0c0"}', b'"grader_digest": "c0c0c0c0c0c0", "wall_seconds": 1}'),
        ("trials.jsonl", b'"reasoning_effort": "high"', b'"reasoning_effort":  "high"'),
    ],
    ids=["output-plus-one", "message-id", "trailing-space", "provenance-rewrite", "manifest-spacing"],
)
def test_check_fails_on_any_byte_change_in_a_file_the_section_reads(
    tmp_path: Path, relative_path: str, old_bytes: bytes, new_bytes: bytes
) -> None:
    _build_two_task_root(tmp_path)
    assert run_pair(tmp_path, "--write").returncode == 0
    target_path = tmp_path / relative_path
    original_bytes = target_path.read_bytes()
    changed_bytes = original_bytes.replace(old_bytes, new_bytes, 1)
    assert changed_bytes != original_bytes
    target_path.write_bytes(changed_bytes)
    completed = run_compare(tmp_path, "--check")
    assert completed.returncode == DRIFT_EXIT_CODE, completed.stderr
    assert "-Records digest: `" in completed.stdout
    target_path.write_bytes(original_bytes)
    assert run_compare(tmp_path, "--check").returncode == 0


def test_check_refuses_a_crlf_records_file(tmp_path: Path) -> None:
    _build_two_task_root(tmp_path)
    assert run_pair(tmp_path, "--write").returncode == 0
    records_path = tmp_path / "usage_records/h/treat/task-1/t1.jsonl"
    records_path.write_bytes(records_path.read_bytes().replace(b"\n", b"\r\n"))
    completed = run_compare(tmp_path, "--check")
    assert completed.returncode == INVALID_INPUT_EXIT_CODE
    assert "carriage return" in completed.stderr


def test_write_without_arms_emits_the_title_line_when_no_section_exists(tmp_path: Path) -> None:
    _build_two_task_root(tmp_path)
    completed = run_compare(tmp_path, "--write")
    assert completed.returncode == 0, completed.stderr
    assert (tmp_path / "comparisons.md").read_bytes() == b"# Arm comparisons\n"
    assert run_compare(tmp_path, "--check").returncode == 0


def test_write_without_arms_regenerates_every_committed_section(tmp_path: Path) -> None:
    all_manifest_rows = _build_two_task_root(tmp_path)
    assert run_pair(tmp_path, "--write").returncode == 0
    all_manifest_rows[15]["outcome"] = "pass"
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    assert run_compare(tmp_path, "--check").returncode == DRIFT_EXIT_CODE
    assert run_compare(tmp_path, "--write").returncode == 0
    assert run_compare(tmp_path, "--check").returncode == 0
    assert "| all tasks | 10 | 10 |" in (tmp_path / "comparisons.md").read_text(encoding="utf-8")


def test_write_takes_all_three_arm_flags_or_none(tmp_path: Path) -> None:
    _build_two_task_root(tmp_path)
    completed = run_compare(tmp_path, "--write", "--harness", "h")
    assert completed.returncode == INVALID_INPUT_EXIT_CODE
    assert not (tmp_path / "comparisons.md").exists()


def test_committed_comparisons_match_committed_records() -> None:
    eval_root = Path(__file__).resolve().parent
    completed = run_compare(eval_root, "--check")
    assert completed.returncode == 0, completed.stdout + completed.stderr


def _build_baseline_and_treatment_root(root: Path, treatment: str = "lean") -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(root, all_manifest_rows, "baseline", tasks_of(SEPARATED_BASELINE))
    add_arm(root, all_manifest_rows, treatment, tasks_of(SEPARATED_TREATMENT))
    write_jsonl(root / "trials.jsonl", all_manifest_rows)


def test_check_fails_when_a_treatment_arm_with_trials_has_no_section(tmp_path: Path) -> None:
    _build_baseline_and_treatment_root(tmp_path)
    (tmp_path / "comparisons.md").write_bytes(b"# Arm comparisons\n")
    completed = run_compare(tmp_path, "--check")
    assert completed.returncode == DRIFT_EXIT_CODE
    assert "lacks the section '## h: baseline versus lean' of an arm with trials" in completed.stderr


def test_check_fails_when_a_required_section_is_deleted(tmp_path: Path) -> None:
    _build_baseline_and_treatment_root(tmp_path)
    assert run_compare(tmp_path, "--write").returncode == 0
    assert "## h: baseline versus lean" in (tmp_path / "comparisons.md").read_text(encoding="utf-8")
    assert run_compare(tmp_path, "--check").returncode == 0
    (tmp_path / "comparisons.md").write_bytes(b"# Arm comparisons\n")
    assert run_compare(tmp_path, "--check").returncode == DRIFT_EXIT_CODE


def test_harness_without_a_baseline_arm_requires_no_section(tmp_path: Path) -> None:
    _build_two_task_root(tmp_path)
    (tmp_path / "comparisons.md").write_bytes(b"# Arm comparisons\n")
    assert run_compare(tmp_path, "--check").returncode == 0


def test_required_section_keys_pair_each_treatment_with_its_harness_baseline(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(tmp_path, all_manifest_rows, "baseline", tasks_of(SEPARATED_BASELINE))
    add_arm(tmp_path, all_manifest_rows, "lean", tasks_of(SEPARATED_TREATMENT))
    add_arm(tmp_path, all_manifest_rows, "solo", tasks_of(SEPARATED_TREATMENT), harness="other")
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    assert required_section_keys(tmp_path) == {SectionKey("h", "baseline", "lean")}
