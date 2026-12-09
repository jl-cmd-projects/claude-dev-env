"""Check the results table command: output, write, check and exit codes."""

from __future__ import annotations

import errno
import logging
import os
import sys
from pathlib import Path

import pytest

import build_table
from comparison_support.tests.sample_arms import write_ladder_file
from token_table_support.aggregate import build_rows
from token_table_support.config.constants import INVALID_INPUT_EXIT_CODE
from token_table_support.records import load_trials
from token_table_support.records_digest import table_records_digest
from token_table_support.render import render_table
from token_table_support.tests.sample_tree import (
    HEADER_LINE,
    add_trial,
    assert_fails_naming,
    build_sample_root,
    make_record,
    run_cli,
    write_jsonl,
)
from trial_support.provenance import grader_source_paths


def test_prints_sorted_table_with_expected_cells(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    completed = run_cli(tmp_path)
    assert completed.returncode == 0, completed.stderr
    all_lines = completed.stdout.split("\n")
    assert all_lines[0] == HEADER_LINE
    assert all_lines[2] == (
        "| harness-a | arm-zero | - | model-z | unset | 1 | 1 | 1.0 | 11"
        " | 7 | 3 | 1 | 11 | 11 to 11 | - | 1 | ungraded | unrecorded (1) | unrecorded (1) |"
    )
    assert all_lines[3] == (
        "| harness-b | arm-one | - | model-a | high | 2 | 3 | 2.0 | 1,336"
        " | 4 | 907 | 1,333 | 2,244 | 1,505 to 3,023 | - | 22 | 1/2 | unrecorded (3) | unrecorded (3) |"
    )
    assert all_lines[4] == ""
    assert all_lines[5].startswith("Records digest: `") and len(all_lines[5]) == len("Records digest: ``") + 64
    assert all_lines[6] == ""
    assert len(all_lines) == 7
    assert completed.stdout.endswith("`\n")


def test_rounding_is_half_up(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_trial(tmp_path, all_manifest_rows, [make_record("m1", uncached=1, output=2499)])
    add_trial(
        tmp_path,
        all_manifest_rows,
        [make_record("m1", uncached=2, output=2500), make_record("m2")],
        trial_id="t2",
    )
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    completed = run_cli(tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.split("\n")[2] == (
        "| h | a | - | model-a | high | 1 | 2 | 1.5 | 2"
        " | 2 | 0 | 0 | 2 | 1 to 2 | - | 2,500 | ungraded | unrecorded (2) | unrecorded (2) |"
    )


def test_partial_output_arm_marks_output_cell(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    add_trial(
        tmp_path,
        all_manifest_rows,
        [make_record("m1", output=1234)],
        has_final_usage=False,
    )
    add_trial(
        tmp_path,
        all_manifest_rows,
        [make_record("m1", output=5)],
        arm="b",
    )
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    completed = run_cli(tmp_path)
    assert completed.returncode == 0, completed.stderr
    all_lines = completed.stdout.split("\n")
    assert "| 1,234 (partial) | ungraded |" in all_lines[2]
    assert "| 5 | ungraded |" in all_lines[3]
    assert "(partial)" not in all_lines[3]


def test_row_order_is_independent_of_manifest_order(tmp_path: Path) -> None:
    all_manifest_rows = build_sample_root(tmp_path)
    forward_output = run_cli(tmp_path).stdout
    write_jsonl(tmp_path / "trials.jsonl", list(reversed(all_manifest_rows)))
    reversed_output = run_cli(tmp_path).stdout
    forward_table, forward_digest = forward_output.split("\n\n")
    reversed_table, reversed_digest = reversed_output.split("\n\n")
    assert forward_table == reversed_table
    assert forward_digest != reversed_digest
    assert forward_output.index("harness-a") < forward_output.index("harness-b")


def test_write_then_check_passes(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    write_result = run_cli(tmp_path, "--write")
    assert write_result.returncode == 0, write_result.stderr
    assert (tmp_path / "results.md").read_bytes() == run_cli(tmp_path).stdout.encode("utf-8")
    check_result = run_cli(tmp_path, "--check")
    assert check_result.returncode == 0, check_result.stderr
    assert run_cli(tmp_path, "--write").returncode == 0
    assert run_cli(tmp_path, "--check").returncode == 0


def test_one_token_edit_makes_check_fail_with_diff(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    assert run_cli(tmp_path, "--write").returncode == 0
    edited_path = tmp_path / "usage_records/harness-a/arm-zero/task-1/t1.jsonl"
    write_jsonl(
        edited_path,
        [make_record("m1", model="model-z", uncached=7, write=3, read=1, output=2)],
    )
    check_result = run_cli(tmp_path, "--check")
    assert check_result.returncode == 1
    assert "--- results.md" in check_result.stdout
    assert "+++ regenerated" in check_result.stdout
    assert "-| harness-a |" in check_result.stdout
    assert "+| harness-a |" in check_result.stdout


def test_check_fails_when_results_file_is_missing(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    check_result = run_cli(tmp_path, "--check")
    assert check_result.returncode == 1
    assert "results.md" in check_result.stdout + check_result.stderr


def test_drift_diff_frames_lines_on_newline_only(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    assert run_cli(tmp_path, "--write").returncode == 0
    results_path = tmp_path / "results.md"
    results_path.write_bytes(results_path.read_bytes() + "tail more\n".encode("utf-8"))
    check_result = run_cli(tmp_path, "--check")
    assert check_result.returncode == 1
    assert "-tail more\n" in check_result.stdout


def test_non_utf8_results_file_is_invalid_input(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    (tmp_path / "results.md").write_bytes(b"\xff\xfe table\n")
    assert_fails_naming(tmp_path, "results.md", "UTF-8", "--check")


def test_empty_manifest_renders_header_only(tmp_path: Path) -> None:
    (tmp_path / "trials.jsonl").write_text("", encoding="utf-8")
    completed = run_cli(tmp_path)
    assert completed.returncode == 0, completed.stderr
    all_lines = completed.stdout.split("\n")
    assert all_lines[0] == HEADER_LINE
    assert all_lines[1].startswith("| --- | --- |")
    assert all_lines[2] == ""
    assert all_lines[3].startswith("Records digest: `")
    assert all_lines[4:] == [""]


def test_render_table_does_not_include_root_path(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    all_trials = load_trials(tmp_path)
    rendered = render_table(build_rows(tmp_path, all_trials), table_records_digest(tmp_path, all_trials))
    assert str(tmp_path) not in rendered
    assert tmp_path.name not in rendered


def test_write_and_check_together_are_rejected(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    completed = run_cli(tmp_path, "--write", "--check")
    assert completed.returncode == 2
    assert not (tmp_path / "results.md").exists()


def test_committed_results_match_committed_records() -> None:
    eval_root = Path(__file__).resolve().parent
    completed = run_cli(eval_root, "--check")
    assert completed.returncode == 0, completed.stdout + completed.stderr


@pytest.mark.parametrize("mode_flag", ["--write", "--check"])
def test_results_path_that_is_a_directory_is_invalid_input(tmp_path: Path, mode_flag: str) -> None:
    build_sample_root(tmp_path)
    (tmp_path / "results.md").mkdir()
    assert_fails_naming(tmp_path, "results.md", "", mode_flag)
    assert (tmp_path / "results.md").is_dir()


@pytest.mark.parametrize("mode_flag", ["--write", "--check"])
@pytest.mark.parametrize("has_target", [True, False])
def test_symlinked_results_file_is_refused(tmp_path: Path, mode_flag: str, has_target: bool, make_symlink) -> None:
    build_sample_root(tmp_path)
    target_path = tmp_path / "elsewhere.md"
    if has_target:
        target_path.write_bytes(run_cli(tmp_path).stdout.encode("utf-8"))
    make_symlink(tmp_path / "results.md", target_path)
    target_before = target_path.read_bytes() if has_target else None
    assert_fails_naming(tmp_path, "results.md", "symbolic link", mode_flag)
    assert (target_path.read_bytes() if has_target else None) == target_before
    assert target_path.exists() == has_target


def test_filesystem_error_exits_two_naming_the_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    long_name = "usage_records/" + "t" * 300 + ".jsonl"

    def refuse_long_name(root: Path) -> list[object]:
        raise OSError(errno.ENAMETOOLONG, os.strerror(errno.ENAMETOOLONG), long_name)

    monkeypatch.setattr(build_table, "load_trials", refuse_long_name)
    monkeypatch.setattr(sys, "argv", ["build_table.py", "--root", str(tmp_path)])
    with caplog.at_level(logging.ERROR, logger="build_table"):
        assert build_table.main() == INVALID_INPUT_EXIT_CODE
    assert long_name in caplog.text
    assert os.strerror(errno.ENAMETOOLONG) in caplog.text


def _write_provenance(root: Path, harness: str, arm: str, all_lines: list[dict[str, object]]) -> Path:
    log_path = root / "run_logs" / harness / f"{arm}.jsonl"
    write_jsonl(log_path, all_lines)
    return log_path


def test_accounts_cell_lists_every_account_digest_of_a_mixed_arm(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    _write_provenance(
        tmp_path,
        "harness-b",
        "arm-one",
        [
            {"task_id": "task-1", "trial_id": "t1", "account_digest": "0d6e4079e367"},
            {"task_id": "task-2", "trial_id": "t1", "account_digest": "0d6e4079e367", "arm_digest": "53ab9be6d6aa"},
            {"task_id": "task-2", "trial_id": "t2", "account_digest": "dc814dd1fe68"},
            {"task_id": "task-9", "trial_id": "t1", "account_digest": "ffffffffffff"},
        ],
    )
    completed = run_cli(tmp_path)
    assert completed.returncode == 0, completed.stderr
    all_lines = completed.stdout.split("\n")
    assert all_lines[2].endswith("| ungraded | unrecorded (1) | unrecorded (1) |")
    assert all_lines[3].endswith("| 1/2 | 0d6e4079e367 (2), dc814dd1fe68 (1) | unrecorded (3) |")


def test_graders_cell_lists_every_grader_digest_and_unrecorded_lines(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    _write_provenance(
        tmp_path,
        "harness-b",
        "arm-one",
        [
            {"task_id": "task-1", "trial_id": "t1", "account_digest": "0d6e4079e367", "grader_digest": "aaaaaaaaaaaa"},
            {"task_id": "task-2", "trial_id": "t1", "account_digest": "0d6e4079e367", "grader_digest": "aaaaaaaaaaaa"},
            {"task_id": "task-2", "trial_id": "t2", "account_digest": "0d6e4079e367"},
        ],
    )
    completed = run_cli(tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.split("\n")[3].endswith("| 0d6e4079e367 (3) | aaaaaaaaaaaa (2), unrecorded (1) |")


def test_check_fails_when_a_provenance_account_digest_changes(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    log_path = _write_provenance(
        tmp_path, "harness-a", "arm-zero", [{"task_id": "task-1", "trial_id": "t1", "account_digest": "0d6e4079e367"}]
    )
    assert run_cli(tmp_path, "--write").returncode == 0
    assert run_cli(tmp_path, "--check").returncode == 0
    log_path.write_bytes(log_path.read_bytes().replace(b"0d6e4079e367", b"dc814dd1fe68"))
    completed = run_cli(tmp_path, "--check")
    assert completed.returncode == 1
    assert "dc814dd1fe68 (1)" in completed.stdout


@pytest.mark.parametrize(
    ("log_bytes", "expected_text"),
    [
        (b'{"task_id": "task-1", "trial_id": "t1"}\n', "account_digest must match"),
        (b'{"task_id": "task-1", "trial_id": "t1", "account_digest": "a b"}\n', "account_digest must match"),
        (b'{"task_id": "task-1", "trial_id": "t1", "account_digest": "a", "arm_digest": 7}\n', "arm_digest must match"),
        (b'{"task_id": "task-1", "trial_id": "t1", "account_digest": "a"}\r\n', "carriage return"),
        (b"[1]\n", "must be a JSON object"),
        (
            (
                b'{"task_id": "task-1", "trial_id": "t1", "account_digest": "a"}\n'
                b'{"task_id": "task-1", "trial_id": "t1", "account_digest": "b"}\n'
            ),
            "repeats task 'task-1' trial 't1'",
        ),
    ],
)
def test_unusable_provenance_log_is_invalid_input(tmp_path: Path, log_bytes: bytes, expected_text: str) -> None:
    build_sample_root(tmp_path)
    log_path = tmp_path / "run_logs" / "harness-a" / "arm-zero.jsonl"
    log_path.parent.mkdir(parents=True)
    log_path.write_bytes(log_bytes)
    assert_fails_naming(tmp_path, "run_logs/harness-a/arm-zero.jsonl", expected_text)


def test_symlinked_provenance_log_is_invalid_input(tmp_path: Path, make_symlink) -> None:
    build_sample_root(tmp_path)
    target_path = tmp_path / "elsewhere.jsonl"
    target_path.write_bytes(b'{"task_id": "task-1", "trial_id": "t1", "account_digest": "a"}\n')
    (tmp_path / "run_logs" / "harness-a").mkdir(parents=True)
    make_symlink(tmp_path / "run_logs" / "harness-a" / "arm-zero.jsonl", target_path)
    assert_fails_naming(tmp_path, "run_logs/harness-a/arm-zero.jsonl", "symbolic link")


@pytest.mark.parametrize(
    ("old_bytes", "new_bytes"),
    [
        (b'"output_tokens": 8', b'"output_tokens": 9'),
        (b'"message_id": "m2"', b'"message_id": "m9"'),
        (b'"input_tokens": 2,', b'"input_tokens": 3,'),
        (b"\n", b'\n{"message_id": "m7", "model": "model-a", "input_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "output_tokens": 0}\n'),
    ],
    ids=["output-plus-one", "message-id", "input-plus-one", "extra-zero-token-record"],
)
def test_check_fails_on_a_record_change_that_keeps_every_rounded_cell(
    tmp_path: Path, old_bytes: bytes, new_bytes: bytes
) -> None:
    build_sample_root(tmp_path)
    assert run_cli(tmp_path, "--write").returncode == 0
    records_path = tmp_path / "usage_records/harness-b/arm-one/task-1/t1.jsonl"
    original_bytes = records_path.read_bytes()
    records_path.write_bytes(original_bytes.replace(old_bytes, new_bytes, 1))
    assert records_path.read_bytes() != original_bytes
    completed = run_cli(tmp_path, "--check")
    assert completed.returncode == 1, completed.stderr
    assert "-Records digest: `" in completed.stdout and "+Records digest: `" in completed.stdout
    records_path.write_bytes(original_bytes)
    assert run_cli(tmp_path, "--check").returncode == 0


def _add_ladder_arm(
    root: Path, all_manifest_rows: list[dict[str, object]], arm: str, model: str, reasoning_effort: str
) -> None:
    add_trial(
        root,
        all_manifest_rows,
        [make_record("m1", model=model, uncached=10, write=20, read=30, output=4)],
        harness="claude-code",
        arm=arm,
        task_id="task-1",
        model=model,
        reasoning_effort=reasoning_effort,
        outcome="pass",
    )


def _build_ladder_table_root(root: Path) -> list[dict[str, object]]:
    all_manifest_rows: list[dict[str, object]] = []
    _add_ladder_arm(root, all_manifest_rows, "lean-s2", "claude-opus-5-5", "medium")
    _add_ladder_arm(root, all_manifest_rows, "baseline-s2", "claude-opus-5-5", "medium")
    _add_ladder_arm(root, all_manifest_rows, "lean-s1", "claude-sonnet-5-5", "medium")
    _add_ladder_arm(root, all_manifest_rows, "baseline-s1", "claude-sonnet-5-5", "medium")
    _add_ladder_arm(root, all_manifest_rows, "baseline", "claude-fable-5-2", "high")
    _add_ladder_arm(root, all_manifest_rows, "plain", "claude-fable-5-2", "high")
    write_jsonl(root / "trials.jsonl", all_manifest_rows)
    (root / "arms.json").write_bytes(
        b'{"arms": [{"harness": "claude-code", "arm": "plain", "ladder_step": 3}]}\n'
    )
    write_ladder_file(root)
    return all_manifest_rows


def test_shows_one_row_per_arm_per_ladder_step_with_its_model_and_effort(tmp_path: Path) -> None:
    _build_ladder_table_root(tmp_path)
    completed = run_cli(tmp_path)
    assert completed.returncode == 0, completed.stderr
    all_leading_cells = [each_line.split(" | ")[:5] for each_line in completed.stdout.split("\n")[2:8]]
    assert all_leading_cells == [
        ["| claude-code", "baseline", "-", "claude-fable-5-2", "high"],
        ["| claude-code", "baseline-s1", "1", "claude-sonnet-5-5", "medium"],
        ["| claude-code", "lean-s1", "1", "claude-sonnet-5-5", "medium"],
        ["| claude-code", "baseline-s2", "2", "claude-opus-5-5", "medium"],
        ["| claude-code", "lean-s2", "2", "claude-opus-5-5", "medium"],
        ["| claude-code", "plain", "3", "claude-fable-5-2", "high"],
    ]


def test_check_fails_on_a_one_token_change_in_a_ladder_record(tmp_path: Path) -> None:
    _build_ladder_table_root(tmp_path)
    assert run_cli(tmp_path, "--write").returncode == 0
    assert run_cli(tmp_path, "--check").returncode == 0
    records_path = tmp_path / "usage_records/claude-code/lean-s1/task-1/t1.jsonl"
    records_path.write_bytes(records_path.read_bytes().replace(b'"output_tokens": 4', b'"output_tokens": 5'))
    check_result = run_cli(tmp_path, "--check")
    assert check_result.returncode == 1
    assert "-| claude-code | lean-s1 | 1 |" in check_result.stdout
    assert "+| claude-code | lean-s1 | 1 |" in check_result.stdout


def test_a_ladder_pair_without_the_ladder_file_is_invalid_input(tmp_path: Path) -> None:
    _build_ladder_table_root(tmp_path)
    (tmp_path / "ladder.json").unlink()
    assert_fails_naming(tmp_path, "ladder.json", "is missing")


def test_arms_file_step_that_disagrees_with_the_arm_name_is_invalid_input(tmp_path: Path) -> None:
    _build_ladder_table_root(tmp_path)
    (tmp_path / "arms.json").write_bytes(
        b'{"arms": [{"harness": "claude-code", "arm": "lean-s1", "ladder_step": 2}]}\n'
    )
    assert_fails_naming(tmp_path, "arms.json", "has ladder_step 2 while its name ends in step 1")


def test_table_layout_stays_outside_the_grader_import_closure() -> None:
    eval_root = Path(__file__).resolve().parent
    all_names = {each_path.relative_to(eval_root).as_posix() for each_path in grader_source_paths(eval_root)}
    assert "token_table_support/config/constants.py" in all_names
    assert not all_names & {
        "token_table_support/config/table_layout.py",
        "token_table_support/render.py",
        "comparison_support/ladder.py",
    }


def test_names_the_first_request_column_apart_from_the_uncached_input_column(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    all_lines = run_cli(tmp_path).stdout.split("\n")
    all_titles = [each.strip() for each in all_lines[0].strip("|").split("|")]
    all_cells = [each.strip() for each in all_lines[3].strip("|").split("|")]
    cell_by_title = dict(zip(all_titles, all_cells))
    assert "initial context length (mean)" not in all_titles
    assert "uncached input" not in all_titles
    assert cell_by_title["first request input (mean)"] == "1,336"
    assert cell_by_title["uncached input per trial (mean)"] == "4"
    assert cell_by_title["cache write per trial (mean)"] == "907"
    assert cell_by_title["cache read per trial (mean)"] == "1,333"
    assert cell_by_title["cumulative input per trial (mean)"] == "2,244"
    assert cell_by_title["cumulative input per trial (range)"] == "1,505 to 3,023"
    assert cell_by_title["output per trial (mean)"] == "22"
