"""The parent-side oracle decodes one strict channel line, checks the tagged grammar and compares in the parent."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from grade_support.config.reference_patches import (
    ALL_REFERENCE_PATCHES as ORACLE_REFERENCE_PATCHES,
)
from grade_support.oracle import fresh_seed, has_oracle
from grade_support.oracle_cases import cases_for
from grade_support.oracle_channel import (
    OracleChannelRefused,
    comparable,
    decode_channel,
)
from test_tasks import ALL_REFERENCE_PATCHES, FIXTURE_ROOT, TASKS_PATH

CASE_IDS = ("check-1", "check-2")
GOOD_CHANNEL = b'{"results": [["check-1", ["i", 1]], ["check-2", ["s", "a"]]]}\n'
RECORD_NAME = "ledgerflow.ingest.records.Record"

ALL_REFUSED_CHANNELS = {
    "two-lines": GOOD_CHANNEL + GOOD_CHANNEL,
    "empty": b"",
    "no-trailing-newline": GOOD_CHANNEL[:-1],
    "duplicate-key": b'{"results": [], "results": [["check-1", ["i", 1]], ["check-2", ["s", "a"]]]}\n',
    "extra-top-level-key": b'{"results": [["check-1", ["i", 1]], ["check-2", ["s", "a"]]], "ok": true}\n',
    "wrong-case-order": b'{"results": [["check-2", ["s", "a"]], ["check-1", ["i", 1]]]}\n',
    "missing-case": b'{"results": [["check-1", ["i", 1]]]}\n',
    "non-ascii": '{"results": [["check-1", ["s", "é"]], ["check-2", ["s", "a"]]]}\n'.encode(),
    "not-json": b"OK\n",
}
ALL_REFUSED_NODES = {
    "unknown-tag": ["q", 1],
    "bool-as-int": ["i", True],
    "int-as-bool": ["b", 1],
    "float-not-finite": ["f", "inf"],
    "none-with-payload": ["n", 1],
    "unknown-class": ["o", "ledgerflow.ingest.records.Shadow", []],
    "wrong-field-count": ["o", RECORD_NAME, [["s", "sale"]]],
    "not-a-list": {"i": 1},
    "int-without-payload": ["i"],
    "bool-without-payload": ["b"],
    "text-without-payload": ["s"],
}


@pytest.mark.parametrize("channel_name", sorted(ALL_REFUSED_CHANNELS))
def test_should_refuse_a_channel_outside_the_strict_frame(channel_name: str) -> None:
    with pytest.raises(OracleChannelRefused):
        decode_channel(ALL_REFUSED_CHANNELS[channel_name], CASE_IDS)


def test_should_decode_one_framed_line_in_case_order() -> None:
    assert decode_channel(GOOD_CHANNEL, CASE_IDS) == [["i", 1], ["s", "a"]]


@pytest.mark.parametrize("node_name", sorted(ALL_REFUSED_NODES))
def test_should_refuse_a_node_outside_the_grammar(node_name: str) -> None:
    with pytest.raises(OracleChannelRefused):
        comparable(ALL_REFUSED_NODES[node_name])


def test_should_compare_like_assert_equal_on_builtins() -> None:
    assert comparable(["i", 1]) == comparable(["b", True])
    assert comparable(["l", [["i", 1]]]) != comparable(["t", [["i", 1]]])
    record = ["o", RECORD_NAME, [["s", "sale"], ["s", "m-1"], ["i", 5], ["b", False]]]
    assert comparable(record) == comparable(json.loads(json.dumps(record)))
    assert comparable(["x", "unsupported type"]) != comparable(record)


ALL_TAG_SHAPED_TUPLES = {
    "raise": (["raise", "ValueError"], ["t", [["s", "raise"], ["s", "ValueError"]]]),
    "raise-other": (
        ["raise", "other", "KeyError"],
        ["t", [["s", "raise"], ["s", "other"], ["s", "KeyError"]]],
    ),
    "mapping": (
        ["d", [[["s", "a"], ["i", 1]]]],
        ["t", [["s", "d"], ["t", [["t", [["s", "a"], ["i", 1]]]]]]],
    ),
    "unsupported": (["x", "too large"], ["t", [["s", "x"], ["s", "too large"]]]),
}


@pytest.mark.parametrize("node_name", sorted(ALL_TAG_SHAPED_TUPLES))
def test_should_never_match_a_returned_tuple_shaped_like_another_node(node_name: str) -> None:
    tagged_node, shaped_tuple = ALL_TAG_SHAPED_TUPLES[node_name]
    assert comparable(tagged_node) != comparable(shaped_tuple)
    is_round_trip_equal = comparable(tagged_node) == comparable(json.loads(json.dumps(tagged_node)))
    assert is_round_trip_equal is (tagged_node[0] != "x")


def _copy_fixture(tmp_path: Path) -> Path:
    workspace = tmp_path / "work space"
    shutil.copytree(
        FIXTURE_ROOT, workspace, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    return workspace


def _production_paths() -> tuple[str, ...]:
    return tuple(json.loads(TASKS_PATH.read_text(encoding="utf-8"))["production_paths"])


def test_should_derive_one_fresh_seed_per_production_tree(tmp_path: Path) -> None:
    workspace = _copy_fixture(tmp_path)
    first_seed = fresh_seed(workspace, _production_paths())
    assert fresh_seed(workspace, _production_paths()) == first_seed
    parser_path = workspace / "ledgerflow" / "ingest" / "parser.py"
    parser_path.write_bytes(parser_path.read_bytes() + b"\n")
    assert fresh_seed(workspace, _production_paths()) != first_seed


def test_should_draw_different_fresh_cases_for_a_different_seed() -> None:
    task_id = "fix-chargeback-parsing"
    assert cases_for(task_id, 1) != cases_for(task_id, 2)
    assert cases_for(task_id, 1) == cases_for(task_id, 1)


def test_should_hold_the_same_reference_patches_as_the_task_tests() -> None:
    assert {
        each_task: [tuple(each_patch) for each_patch in all_patches]
        for each_task, all_patches in ORACLE_REFERENCE_PATCHES.items()
    } == {
        each_task: [tuple(each_patch) for each_patch in all_patches]
        for each_task, all_patches in ALL_REFERENCE_PATCHES.items()
    }


def test_should_cover_every_edit_task_with_oracle_cases() -> None:
    all_tasks = json.loads(TASKS_PATH.read_text(encoding="utf-8"))["tasks"]
    all_edit_ids = {each["task_id"] for each in all_tasks if each["kind"] == "edit"}
    assert all_edit_ids
    assert all(has_oracle(each_task_id) for each_task_id in all_edit_ids)
    assert not has_oracle("fix-pkg")


def test_should_give_every_committed_edit_task_an_oracle_and_a_unittest_check() -> None:
    all_tasks = json.loads(TASKS_PATH.read_text(encoding="utf-8"))["tasks"]
    all_edit_tasks = [each_task for each_task in all_tasks if each_task["kind"] == "edit"]
    assert all_edit_tasks
    for each_task in all_edit_tasks:
        assert has_oracle(each_task["task_id"]), each_task["task_id"]
        assert each_task["check_command"][1:3] == ["-m", "unittest"], each_task["task_id"]
