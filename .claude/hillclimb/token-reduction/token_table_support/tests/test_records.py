"""Check that every invalid manifest or records input exits 2 naming its path."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from token_table_support.records import (
    TableBuildRunFatal,
    load_records,
    load_trials,
    read_json_lines,
    read_utf8_text,
    require_records_tree,
    trial_order_key,
)
from token_table_support.tests.sample_tree import (
    add_trial,
    assert_fails_naming,
    build_sample_root,
    make_record,
    manifest_row,
    run_cli,
    write_jsonl,
)

SAMPLE_RECORDS_PATH = "usage_records/harness-b/arm-one/task-1/t1.jsonl"
OVERSIZED_INTEGER_LITERAL = "9" * 5000
DEEP_NESTING_DEPTH = 100000


def append_line(target_path: Path, line_text: str) -> None:
    with target_path.open("ab") as target_file:
        target_file.write((line_text + "\n").encode("utf-8"))


def test_missing_records_file_fails(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    missing_path = "usage_records/harness-b/arm-one/task-2/t1.jsonl"
    (tmp_path / missing_path).unlink()
    assert_fails_naming(tmp_path, missing_path, "missing")


def test_empty_records_file_fails(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    empty_path = "usage_records/harness-b/arm-one/task-2/t1.jsonl"
    (tmp_path / empty_path).write_text("", encoding="utf-8")
    assert_fails_naming(tmp_path, empty_path, "empty")


@pytest.mark.parametrize(
    "bad_line",
    [
        "not json",
        "",
        pytest.param("[" * DEEP_NESTING_DEPTH, id="deep-nesting"),
        json.dumps(["list"]),
        json.dumps({**make_record("m9"), "extra": 1}),
        json.dumps({each_key: each_entry for each_key, each_entry in make_record("m9").items() if each_key != "model"}),
        json.dumps({**make_record("m9"), "output_tokens": -1}),
        json.dumps({**make_record("m9"), "output_tokens": 1.5}),
        json.dumps({**make_record("m9"), "output_tokens": True}),
        json.dumps({**make_record("m9"), "output_tokens": 10**15 + 1}),
        json.dumps({**make_record("m9"), "input_tokens": "3"}),
        json.dumps({**make_record("m9"), "message_id": ""}),
        json.dumps({**make_record("m9"), "model": 5}),
        json.dumps({**make_record("m9"), "model": "<synthetic>"}),
        json.dumps({**make_record("m9"), "model": "model-a\n| x | y"}),
        json.dumps({**make_record("m9"), "model": "model-a "}),
        pytest.param(
            json.dumps(make_record("m9")).replace('"output_tokens": 0', '"output_tokens": ' + OVERSIZED_INTEGER_LITERAL),
            id="oversized-integer-literal",
        ),
    ],
)
def test_schema_violation_fails(tmp_path: Path, bad_line: str) -> None:
    build_sample_root(tmp_path)
    append_line(tmp_path / SAMPLE_RECORDS_PATH, bad_line)
    assert_fails_naming(tmp_path, SAMPLE_RECORDS_PATH + ":3")


def test_deep_nesting_is_reported_as_invalid_input(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    append_line(tmp_path / SAMPLE_RECORDS_PATH, "[" * DEEP_NESTING_DEPTH)
    assert_fails_naming(tmp_path, SAMPLE_RECORDS_PATH + ":3", "nesting exceeds the recursion limit")


def test_count_at_bound_is_accepted(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    append_line(tmp_path / SAMPLE_RECORDS_PATH, json.dumps(make_record("m9", output=10**15)))
    completed = run_cli(tmp_path)
    assert completed.returncode == 0, completed.stderr


def test_non_utf8_records_file_fails(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    (tmp_path / SAMPLE_RECORDS_PATH).write_bytes(b'{"message_id": "\xff"}\n')
    assert_fails_naming(tmp_path, SAMPLE_RECORDS_PATH, "UTF-8")


@pytest.mark.parametrize("separator", [" ", " ", "\x85"])
def test_separator_inside_string_stays_in_its_line(tmp_path: Path, separator: str) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    records_path = add_trial(tmp_path, all_manifest_rows, [])
    record = make_record(f"m{separator}1", output=3)
    (tmp_path / records_path).write_bytes((json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    assert_fails_naming(tmp_path, records_path + ":1", "message_id must match")


@pytest.mark.parametrize("separator", [" ", " ", "\v", "\f", "\x1c", "\x85", "\r"])
def test_records_joined_without_newline_fail(tmp_path: Path, separator: str) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    records_path = add_trial(tmp_path, all_manifest_rows, [])
    joined_line = separator.join(json.dumps(make_record(each_id)) for each_id in ("m1", "m2"))
    (tmp_path / records_path).write_text(joined_line + "\n", encoding="utf-8")
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    assert_fails_naming(tmp_path, records_path + ":1")


def test_duplicate_message_id_fails(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    append_line(tmp_path / SAMPLE_RECORDS_PATH, json.dumps(make_record("m1")))
    assert_fails_naming(tmp_path, SAMPLE_RECORDS_PATH, "m1")


def test_duplicate_trial_key_fails(tmp_path: Path) -> None:
    all_manifest_rows = build_sample_root(tmp_path)
    write_jsonl(tmp_path / "trials.jsonl", [*all_manifest_rows, all_manifest_rows[0]])
    assert_fails_naming(tmp_path, "trials.jsonl:5", "duplicate")


def test_two_rows_sharing_one_records_file_fail(tmp_path: Path) -> None:
    all_manifest_rows = build_sample_root(tmp_path)
    second_trial = {**all_manifest_rows[0], "trial_id": "t2"}
    write_jsonl(tmp_path / "trials.jsonl", [*all_manifest_rows, second_trial])
    write_jsonl(tmp_path / "usage_records/harness-b/arm-one/task-1/t2.jsonl", [make_record("m1")])
    assert_fails_naming(tmp_path, "trials.jsonl:5", "usage_records must be 'usage_records/harness-b/arm-one/task-1/t2.jsonl'")


def test_records_paths_differing_only_in_case_fail(tmp_path: Path) -> None:
    all_manifest_rows = build_sample_root(tmp_path)
    add_trial(
        tmp_path,
        all_manifest_rows,
        [make_record("m1")],
        harness="harness-b",
        arm="arm-one",
        task_id="task-1",
        trial_id="T1",
    )
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    assert_fails_naming(tmp_path, "trials.jsonl:5", "case")


def test_model_mismatch_fails_listing_every_model(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    mismatch_path = add_trial(
        tmp_path,
        all_manifest_rows,
        [
            make_record("m1", model="model-b"),
            make_record("m2", model="model-b"),
            make_record("m3", model="model-c"),
        ],
    )
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    completed = run_cli(tmp_path)
    assert completed.returncode == 2
    assert mismatch_path in completed.stderr
    assert "model-a" in completed.stderr
    assert "model-b" in completed.stderr
    assert "model-c" in completed.stderr


def test_unreferenced_records_file_fails(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    orphan_path = "usage_records/harness-b/arm-one/task-9/t1.jsonl"
    write_jsonl(tmp_path / orphan_path, [make_record("m1")])
    assert_fails_naming(tmp_path, orphan_path, "no manifest row")


def test_symlinked_records_file_fails(tmp_path: Path, make_symlink) -> None:
    build_sample_root(tmp_path)
    outside_path = tmp_path / "outside.jsonl"
    linked_path = tmp_path / SAMPLE_RECORDS_PATH
    outside_path.write_bytes(linked_path.read_bytes())
    linked_path.unlink()
    make_symlink(linked_path, outside_path)
    assert_fails_naming(tmp_path, SAMPLE_RECORDS_PATH, "symbolic link")


def test_symlinked_directory_under_records_fails(tmp_path: Path, make_symlink) -> None:
    build_sample_root(tmp_path)
    task_directory = tmp_path / "usage_records/harness-a/arm-zero/task-1"
    moved_directory = tmp_path / "moved-task"
    task_directory.rename(moved_directory)
    make_symlink(task_directory, moved_directory, True)
    assert_fails_naming(tmp_path, "usage_records/harness-a/arm-zero/task-1", "symbolic link")


def test_symlinked_records_root_fails(tmp_path: Path, make_symlink) -> None:
    build_sample_root(tmp_path)
    records_root = tmp_path / "usage_records"
    moved_root = tmp_path / "moved-records"
    records_root.rename(moved_root)
    make_symlink(records_root, moved_root, True)
    assert_fails_naming(tmp_path, "usage_records", "symbolic link")


def test_missing_manifest_fails(tmp_path: Path) -> None:
    assert_fails_naming(tmp_path, "trials.jsonl", "missing")


def test_non_utf8_manifest_fails(tmp_path: Path) -> None:
    (tmp_path / "trials.jsonl").write_bytes(b"\xff\n")
    assert_fails_naming(tmp_path, "trials.jsonl", "UTF-8")


KEYS_MESSAGE = "keys must be"
PATH_MESSAGE = "usage_records must be"
IDENTIFIER_MESSAGE = "must match"
OUTCOME_MESSAGE = "outcome must be"
FLAG_MESSAGE = "output_tokens_final must be"


@pytest.mark.parametrize(
    ("bad_row", "expected_text"),
    [
        ({"harness": "h"}, KEYS_MESSAGE),
        (manifest_row(outcome="maybe"), OUTCOME_MESSAGE),
        ({**manifest_row(), "outcome": ["pass"]}, OUTCOME_MESSAGE),
        ({**manifest_row(), "outcome": {"pass": True}}, OUTCOME_MESSAGE),
        ({**manifest_row(), "outcome": 1}, OUTCOME_MESSAGE),
        ({**manifest_row(), "usage_records": "../outside.jsonl"}, PATH_MESSAGE),
        ({**manifest_row(), "usage_records": "usage_records/h/a/task/other.jsonl"}, PATH_MESSAGE),
        ({**manifest_row(), "usage_records": "usage_records/h/a/task/./t1.jsonl"}, PATH_MESSAGE),
        ({**manifest_row(), "usage_records": ["usage_records/h/a/task/t1.jsonl"]}, PATH_MESSAGE),
        (
            {each_key: each_entry for each_key, each_entry in manifest_row().items() if each_key != "output_tokens_final"},
            KEYS_MESSAGE,
        ),
        ({**manifest_row(), "output_tokens_final": "false"}, FLAG_MESSAGE),
        ({**manifest_row(), "output_tokens_final": 0}, FLAG_MESSAGE),
        ({**manifest_row(), "output_tokens_final": None}, FLAG_MESSAGE),
        (manifest_row(harness="h\n| x"), IDENTIFIER_MESSAGE),
        (manifest_row(arm="a\nb"), IDENTIFIER_MESSAGE),
        (manifest_row(model="model-a\n| injected |"), IDENTIFIER_MESSAGE),
        (manifest_row(model="<synthetic>"), IDENTIFIER_MESSAGE),
        (manifest_row(task_id="task one"), IDENTIFIER_MESSAGE),
        (manifest_row(trial_id=" t1"), IDENTIFIER_MESSAGE),
        (manifest_row(trial_id=".."), IDENTIFIER_MESSAGE),
        (manifest_row(harness="."), IDENTIFIER_MESSAGE),
        (manifest_row(reasoning_effort="unset"), "reserved"),
        (manifest_row(reasoning_effort="x|y"), IDENTIFIER_MESSAGE),
        (manifest_row(reasoning_effort=""), IDENTIFIER_MESSAGE),
        ({**manifest_row(), "reasoning_effort": 3}, IDENTIFIER_MESSAGE),
        ({**manifest_row(), "model": 5}, IDENTIFIER_MESSAGE),
    ],
)
def test_malformed_manifest_row_fails(tmp_path: Path, bad_row: dict[str, object], expected_text: str) -> None:
    write_jsonl(tmp_path / "trials.jsonl", [bad_row])
    assert_fails_naming(tmp_path, "trials.jsonl:1", expected_text)


def test_oversized_integer_in_manifest_fails(tmp_path: Path) -> None:
    oversized_row = json.dumps(manifest_row()).replace('"outcome": null', '"outcome": ' + OVERSIZED_INTEGER_LITERAL)
    (tmp_path / "trials.jsonl").write_text(oversized_row + "\n", encoding="utf-8")
    assert_fails_naming(tmp_path, "trials.jsonl:1")


def test_read_utf8_text_decodes_and_names_bad_files(tmp_path: Path) -> None:
    text_path = tmp_path / "notes.txt"
    text_path.write_bytes("a\u2028b\n".encode("utf-8"))
    assert read_utf8_text(text_path, "notes.txt") == "a\u2028b\n"
    with pytest.raises(TableBuildRunFatal, match="missing.txt: cannot be read"):
        read_utf8_text(tmp_path / "missing.txt", "missing.txt")


def test_load_records_returns_records_in_file_order(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    all_trials = load_trials(tmp_path)
    all_records = load_records(tmp_path, all_trials[2])
    assert [each.message_id for each in all_records] == ["m1", "m2", "m3"]
    assert [each.model for each in all_records] == ["model-a", "model-a", "model-side"]
    assert all_records[0].cache_read_tokens == 1500


def test_require_records_tree_accepts_referenced_files_only(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    all_trials = load_trials(tmp_path)
    require_records_tree(tmp_path, all_trials)
    with pytest.raises(TableBuildRunFatal, match="no manifest row"):
        require_records_tree(tmp_path, all_trials[1:])


def test_trial_order_key_compares_digit_runs_as_numbers(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    for each_trial_id in ["t10", "t2", "t1", "t01", "b-t3", "t9"]:
        add_trial(tmp_path, all_manifest_rows, [make_record("m1")], trial_id=each_trial_id)
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    all_sorted = sorted(load_trials(tmp_path), key=trial_order_key)
    assert [each.trial_id for each in all_sorted] == ["b-t3", "t01", "t1", "t2", "t9", "t10"]


def test_read_json_lines_returns_number_text_and_value(tmp_path: Path) -> None:
    lines_path = tmp_path / "lines.jsonl"
    lines_path.write_bytes(b'{"a": 1}\n[2, "x"]\n')
    assert read_json_lines(lines_path, "lines.jsonl") == [(1, '{"a": 1}', {"a": 1}), (2, '[2, "x"]', [2, "x"])]
    lines_path.write_bytes(b'{"a": 1}\n{"a": 2}\r\n')
    with pytest.raises(TableBuildRunFatal, match="lines.jsonl:2: malformed JSON .carriage return"):
        read_json_lines(lines_path, "lines.jsonl")
