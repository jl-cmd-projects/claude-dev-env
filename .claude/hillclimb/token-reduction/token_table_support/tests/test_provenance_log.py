"""Check the provenance log reader and the per-arm account counts."""

from __future__ import annotations

from pathlib import Path

import pytest

from token_table_support.provenance_log import (
    ProvenanceEntry,
    account_counts_text,
    arm_provenance,
    load_provenance,
    provenance_log_path,
)
from token_table_support.records import TableBuildRunFatal, load_trials
from token_table_support.tests.sample_tree import add_trial, make_record, write_jsonl


def _arm_root(root: Path, all_log_lines: list[dict[str, object]]) -> None:
    all_manifest_rows: list[dict[str, object]] = []
    for each_trial_id in ("t1", "t2", "t3"):
        add_trial(root, all_manifest_rows, [make_record("m1")], trial_id=each_trial_id)
    write_jsonl(root / "trials.jsonl", all_manifest_rows)
    write_jsonl(root / provenance_log_path("h", "a"), all_log_lines)


def test_log_path_is_run_logs_harness_arm() -> None:
    assert provenance_log_path("claude-code", "baseline") == "run_logs/claude-code/baseline.jsonl"


def test_missing_log_reads_as_empty(tmp_path: Path) -> None:
    assert load_provenance(tmp_path, "h", "a") == {}


def test_log_lines_key_by_task_and_trial_with_optional_arm_digest(tmp_path: Path) -> None:
    _arm_root(
        tmp_path,
        [
            {"task_id": "task", "trial_id": "t1", "account_digest": "aaa", "wall_seconds": 1.5},
            {"task_id": "task", "trial_id": "t2", "account_digest": "bbb", "arm_digest": "d1"},
        ],
    )
    assert load_provenance(tmp_path, "h", "a") == {
        ("task", "t1"): ProvenanceEntry("aaa", None),
        ("task", "t2"): ProvenanceEntry("bbb", "d1"),
    }


def test_arm_provenance_counts_accounts_and_marks_missing_lines_unrecorded(tmp_path: Path) -> None:
    _arm_root(
        tmp_path,
        [
            {"task_id": "task", "trial_id": "t1", "account_digest": "bbb", "arm_digest": "d1"},
            {"task_id": "task", "trial_id": "t2", "account_digest": "aaa"},
            {"task_id": "other", "trial_id": "t1", "account_digest": "zzz", "arm_digest": "d9"},
        ],
    )
    provenance = arm_provenance(tmp_path, load_trials(tmp_path))
    assert provenance.account_counts == (("aaa", 1), ("bbb", 1), ("unrecorded", 1))
    assert provenance.all_arm_digests == frozenset({"d1"})
    assert provenance.all_accounts == frozenset({"aaa", "bbb", "unrecorded"})
    assert account_counts_text(provenance.account_counts) == "aaa (1), bbb (1), unrecorded (1)"


def test_log_that_is_a_directory_is_refused(tmp_path: Path) -> None:
    (tmp_path / provenance_log_path("h", "a")).mkdir(parents=True)
    with pytest.raises(TableBuildRunFatal, match="is not a regular file"):
        load_provenance(tmp_path, "h", "a")
