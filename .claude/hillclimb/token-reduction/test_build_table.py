"""Check the results table command: output, write, check and exit codes."""

from __future__ import annotations

import errno
import logging
import os
import sys
from pathlib import Path

import pytest

import build_table
from token_table_support.aggregate import build_rows
from token_table_support.config.constants import INVALID_INPUT_EXIT_CODE
from token_table_support.records import load_trials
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


def test_prints_sorted_table_with_expected_cells(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    completed = run_cli(tmp_path)
    assert completed.returncode == 0, completed.stderr
    all_lines = completed.stdout.split("\n")
    assert all_lines[0] == HEADER_LINE
    assert all_lines[2] == (
        "| harness-a | arm-zero | model-z | unset | 1 | 1 | 1.0 | 11"
        " | 7 | 3 | 1 | 11 | 11 to 11 | 1 | ungraded |"
    )
    assert all_lines[3] == (
        "| harness-b | arm-one | model-a | high | 2 | 3 | 2.0 | 1,336"
        " | 4 | 907 | 1,333 | 2,244 | 1,505 to 3,023 | 22 | 1/2 |"
    )
    assert all_lines[4] == ""
    assert len(all_lines) == 5
    assert completed.stdout.endswith("|\n")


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
        "| h | a | model-a | high | 1 | 2 | 1.5 | 2"
        " | 2 | 0 | 0 | 2 | 1 to 2 | 2,500 | ungraded |"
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
    assert forward_output == reversed_output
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
    assert all_lines[2:] == [""]


def test_render_table_does_not_include_root_path(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    rendered = render_table(build_rows(tmp_path, load_trials(tmp_path)))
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
