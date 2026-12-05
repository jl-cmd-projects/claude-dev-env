"""Check the records digest: label order, length framing and the files each table digests."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from token_table_support.records import TableBuildRunFatal, load_trials
from token_table_support.records_digest import (
    arm_pair_records_digest,
    digest_parts,
    read_part,
    table_records_digest,
)
from token_table_support.tests.sample_tree import build_sample_root, write_jsonl


def test_digest_is_sha256_over_sorted_label_length_and_bytes() -> None:
    expected = hashlib.sha256(b"a\n1\nxb\n2\nyz").hexdigest()
    assert digest_parts([("b", b"yz"), ("a", b"x")]) == expected


def test_length_framing_separates_byte_moves_between_parts() -> None:
    assert digest_parts([("a", b"xy"), ("b", b"z")]) != digest_parts([("a", b"x"), ("b", b"yz")])


def test_read_part_labels_by_relative_path_and_names_unreadable_files(tmp_path: Path) -> None:
    (tmp_path / "f.txt").write_bytes(b"abc")
    assert read_part(tmp_path, "f.txt") == ("f.txt", b"abc")
    with pytest.raises(TableBuildRunFatal, match="missing.txt: cannot be read"):
        read_part(tmp_path, "missing.txt")


def test_table_digest_covers_the_manifest_records_and_provenance_logs(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    all_trials = load_trials(tmp_path)
    digest_before = table_records_digest(tmp_path, all_trials)
    write_jsonl(tmp_path / "run_logs" / "harness-a" / "arm-zero.jsonl", [{"task_id": "task-1", "trial_id": "t1", "account_digest": "a"}])
    assert table_records_digest(tmp_path, all_trials) != digest_before


def test_pair_digest_covers_only_the_two_arms(tmp_path: Path) -> None:
    build_sample_root(tmp_path)
    all_trials = load_trials(tmp_path)
    all_arm_one = [each for each in all_trials if each.arm == "arm-one"]
    digest_before = arm_pair_records_digest(tmp_path, all_arm_one)
    write_jsonl(tmp_path / "run_logs" / "harness-a" / "arm-zero.jsonl", [{"task_id": "task-1", "trial_id": "t1", "account_digest": "a"}])
    assert arm_pair_records_digest(tmp_path, all_arm_one) == digest_before
    write_jsonl(tmp_path / "run_logs" / "harness-b" / "arm-one.jsonl", [{"task_id": "task-1", "trial_id": "t1", "account_digest": "a"}])
    assert arm_pair_records_digest(tmp_path, all_arm_one) != digest_before
