"""Check the shared identifier grammar, strict JSON and letter-case collisions."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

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
DEEPLY_NESTED_OBJECT = '{"a": ' * 100000 + "1" + "}" * 100000


def append_line(target_path: Path, line_text: str) -> None:
    with target_path.open("ab") as target_file:
        target_file.write((line_text + "\n").encode("utf-8"))


@pytest.mark.parametrize("bad_message_id", ["msg x|y", "msg a", "m\ud800", "..", "a" * 129, "msg/a"])
def test_message_id_outside_grammar_fails(tmp_path: Path, bad_message_id: str) -> None:
    build_sample_root(tmp_path)
    append_line(tmp_path / SAMPLE_RECORDS_PATH, json.dumps(make_record(bad_message_id)))
    assert_fails_naming(tmp_path, SAMPLE_RECORDS_PATH + ":3", "message_id must match")


@pytest.mark.parametrize("field_name", ["harness", "arm", "task_id", "trial_id", "model", "reasoning_effort"])
@pytest.mark.parametrize("length", [129, 250])
def test_identifier_longer_than_cap_fails(tmp_path: Path, field_name: str, length: int) -> None:
    write_jsonl(tmp_path / "trials.jsonl", [manifest_row(**{field_name: "x" * length})])
    assert_fails_naming(tmp_path, "trials.jsonl:1", "must match")


def test_identifiers_at_cap_are_accepted(tmp_path: Path) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    longest = "x" * 128
    add_trial(
        tmp_path,
        all_manifest_rows,
        [make_record(longest, model=longest)],
        harness=longest,
        arm=longest,
        task_id=longest,
        trial_id=longest,
        model=longest,
        reasoning_effort=longest,
    )
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    completed = run_cli(tmp_path)
    assert completed.returncode == 0, completed.stderr


@pytest.mark.parametrize(
    "duplicated_line",
    [
        json.dumps(make_record("m9"))[:-1] + ', "output_tokens": 7}',
        json.dumps(make_record("m9"))[:-1] + ', "message_id": "m8"}',
    ],
)
def test_duplicate_key_in_record_fails(tmp_path: Path, duplicated_line: str) -> None:
    build_sample_root(tmp_path)
    append_line(tmp_path / SAMPLE_RECORDS_PATH, duplicated_line)
    assert_fails_naming(tmp_path, SAMPLE_RECORDS_PATH + ":3", "duplicate")


@pytest.mark.parametrize(
    "duplicated_line",
    [
        json.dumps(manifest_row())[:-1] + ', "outcome": "pass"}',
        json.dumps({**manifest_row(), "outcome": None}).replace('"outcome": null', '"outcome": {"a": 1, "a": 2}'),
    ],
)
def test_duplicate_key_in_manifest_fails_at_any_depth(tmp_path: Path, duplicated_line: str) -> None:
    (tmp_path / "trials.jsonl").write_bytes((duplicated_line + "\n").encode("utf-8"))
    assert_fails_naming(tmp_path, "trials.jsonl:1", "duplicate")


def test_deeply_nested_manifest_line_fails(tmp_path: Path) -> None:
    (tmp_path / "trials.jsonl").write_bytes((DEEPLY_NESTED_OBJECT + "\n").encode("utf-8"))
    assert_fails_naming(tmp_path, "trials.jsonl:1", "nest")


def test_deeply_nested_records_line_fails(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    append_line(tmp_path / SAMPLE_RECORDS_PATH, DEEPLY_NESTED_OBJECT)
    assert_fails_naming(tmp_path, SAMPLE_RECORDS_PATH + ":3", "nest")


@pytest.mark.parametrize(
    "variant_fields",
    [
        {"harness": "Harness-b", "arm": "arm-one", "task_id": "task-9"},
        {"harness": "harness-b", "arm": "ARM-one", "task_id": "task-9"},
        {"harness": "HARNESS-B", "arm": "Arm-One", "task_id": "task-1", "trial_id": "t7"},
    ],
)
def test_harness_and_arm_differing_only_in_case_fail(tmp_path: Path, variant_fields: dict[str, str]) -> None:
    all_manifest_rows = build_sample_root(tmp_path)
    add_trial(tmp_path, all_manifest_rows, [make_record("m1")], **variant_fields)
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    assert_fails_naming(tmp_path, "trials.jsonl:5", "case")


def test_trial_keys_differing_only_in_case_fail(tmp_path: Path) -> None:
    all_manifest_rows = build_sample_root(tmp_path)
    add_trial(
        tmp_path,
        all_manifest_rows,
        [make_record("m1")],
        harness="harness-b",
        arm="arm-one",
        task_id="TASK-1",
        trial_id="t1",
    )
    write_jsonl(tmp_path / "trials.jsonl", all_manifest_rows)
    assert_fails_naming(tmp_path, "trials.jsonl:5", "case")


@pytest.mark.parametrize("effort_spelling", ["UNSET", "Unset", "unSet"])
def test_unset_effort_under_casefold_is_reserved(tmp_path: Path, effort_spelling: str) -> None:
    write_jsonl(tmp_path / "trials.jsonl", [manifest_row(reasoning_effort=effort_spelling)])
    assert_fails_naming(tmp_path, "trials.jsonl:1", "reserved")


def test_crlf_manifest_fails(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    manifest_path = tmp_path / "trials.jsonl"
    manifest_path.write_bytes(manifest_path.read_bytes().replace(b"\n", b"\r\n"))
    assert_fails_naming(tmp_path, "trials.jsonl:1", "carriage return")


def test_crlf_records_file_fails(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    records_path = tmp_path / SAMPLE_RECORDS_PATH
    records_path.write_bytes(records_path.read_bytes().replace(b"\n", b"\r\n"))
    assert_fails_naming(tmp_path, f"{SAMPLE_RECORDS_PATH}:1", "carriage return")
