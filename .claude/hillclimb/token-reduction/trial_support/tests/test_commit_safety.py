"""Check that a commit validates through the table builder first and undoes every artifact on any exception."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from token_table_support.records import load_trials
from trial_support import provenance
from trial_support.definitions import Arm, TrialItemBlocked
from trial_support.manifest import commit_trial, manifest_row

ARM = Arm("claude-code", "baseline", "claude-fable-5-2", "high", (), "", None, 60)
PROVENANCE_PATH = "run_logs/claude-code/baseline.jsonl"
RECORDS_PATH = "usage_records/claude-code/baseline/task-1/t2.jsonl"


def _record_line(message_id: str, model: str = "claude-fable-5-2", input_tokens: int = 1) -> str:
    return json.dumps(
        {
            "message_id": message_id,
            "model": model,
            "input_tokens": input_tokens,
            "cache_creation_input_tokens": 2,
            "cache_read_input_tokens": 3,
            "output_tokens": 4,
        }
    ) + "\n"


RECORDS_TEXT = _record_line("msg_a")


def _committed_root(tmp_path: Path) -> Path:
    (tmp_path / "trials.jsonl").write_text("")
    commit_trial(tmp_path, manifest_row(ARM, "task-1", "t1", "pass", True), RECORDS_TEXT, {"task_id": "task-1", "trial_id": "t1"})
    return tmp_path


@pytest.mark.parametrize(
    ("records_text", "expected_text"),
    [
        (RECORDS_TEXT + _record_line("modelusage...", model=".."), "model must match"),
        (RECORDS_TEXT + _record_line("modelusage.side", model="side", input_tokens=10**15 + 1), "input_tokens must be an integer"),
        (_record_line("msg_s", model="side"), "no request record uses manifest model"),
    ],
    ids=["model-outside-grammar", "count-above-bound", "manifest-model-absent"],
)
def test_records_the_table_builder_refuses_are_never_written(tmp_path: Path, records_text: str, expected_text: str) -> None:
    root = _committed_root(tmp_path)
    manifest_before = (root / "trials.jsonl").read_bytes()
    provenance_before = (root / PROVENANCE_PATH).read_bytes()
    with pytest.raises(TrialItemBlocked, match=expected_text):
        commit_trial(root, manifest_row(ARM, "task-1", "t2", "pass", True), records_text, {"task_id": "task-1", "trial_id": "t2"})
    assert (root / "trials.jsonl").read_bytes() == manifest_before
    assert (root / PROVENANCE_PATH).read_bytes() == provenance_before
    assert not (root / RECORDS_PATH).exists()


def test_interrupt_during_the_row_append_undoes_every_artifact_even_when_one_undo_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _committed_root(tmp_path)
    manifest_before = (root / "trials.jsonl").read_bytes()
    provenance_before = (root / PROVENANCE_PATH).read_bytes()
    original_write = os.write
    original_unlink = Path.unlink

    def interrupted_row_write(descriptor: int, line_bytes: bytes) -> int:
        if b"usage_records" in line_bytes:
            original_write(descriptor, line_bytes[:10])
            raise KeyboardInterrupt
        return original_write(descriptor, line_bytes)

    def failing_records_unlink(self: Path, missing_ok: bool = False) -> None:
        if self.name == "t2.jsonl":
            raise PermissionError("held open")
        original_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr("trial_support.manifest.os.write", interrupted_row_write)
    monkeypatch.setattr(Path, "unlink", failing_records_unlink)
    with pytest.raises(KeyboardInterrupt):
        commit_trial(root, manifest_row(ARM, "task-1", "t2", "pass", True), RECORDS_TEXT, {"task_id": "task-1", "trial_id": "t2"})
    assert (root / "trials.jsonl").read_bytes() == manifest_before
    assert (root / PROVENANCE_PATH).read_bytes() == provenance_before


def test_provenance_line_of_a_killed_attempt_is_replaced_and_restored_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _committed_root(tmp_path)
    provenance_path = root / PROVENANCE_PATH
    with provenance_path.open("ab") as provenance_file:
        provenance_file.write(b'{"task_id": "task-1", "trial_id": "t2", "attempt": "killed"}\n')
    commit_trial(root, manifest_row(ARM, "task-1", "t2", "pass", True), RECORDS_TEXT, {"task_id": "task-1", "trial_id": "t2"})
    all_lines = [json.loads(each_line) for each_line in provenance_path.read_text().splitlines()]
    assert all_lines == [{"task_id": "task-1", "trial_id": "t1"}, {"task_id": "task-1", "trial_id": "t2"}]
    provenance_path.write_bytes(provenance_path.read_bytes() + b'{"task_id": "task-1", "trial_id": "t3", "attempt": "killed"}\n')
    provenance_before = provenance_path.read_bytes()

    def failing_row_write(descriptor: int, line_bytes: bytes) -> int:
        raise OSError("disk full")

    monkeypatch.setattr("trial_support.manifest.os.write", failing_row_write)
    with pytest.raises(TrialItemBlocked, match="disk full"):
        commit_trial(root, manifest_row(ARM, "task-1", "t3", "pass", True), RECORDS_TEXT, {"task_id": "task-1", "trial_id": "t3"})
    assert provenance_path.read_bytes() == provenance_before
    assert len(load_trials(root)) == 2


def test_provenance_module_keeps_no_uncalled_path_helper() -> None:
    assert not hasattr(provenance, "arm_provenance_path")


def test_row_whose_final_output_flag_disagrees_with_its_arm_is_never_written(tmp_path: Path) -> None:
    root = _committed_root(tmp_path)
    manifest_before = (root / "trials.jsonl").read_bytes()
    provenance_before = (root / PROVENANCE_PATH).read_bytes()
    with pytest.raises(TrialItemBlocked, match="output_tokens_final False disagrees with True"):
        commit_trial(root, manifest_row(ARM, "task-1", "t2", "pass", False), RECORDS_TEXT, {"task_id": "task-1", "trial_id": "t2"})
    assert (root / "trials.jsonl").read_bytes() == manifest_before
    assert (root / PROVENANCE_PATH).read_bytes() == provenance_before
    assert not (root / RECORDS_PATH).exists()
    assert len(load_trials(root)) == 1


def test_row_of_another_arm_with_its_own_final_output_flag_is_written(tmp_path: Path) -> None:
    root = _committed_root(tmp_path)
    other_arm = Arm("claude-code", "no-mcp-servers", "claude-fable-5-2", "high", (), "", None, 60)
    commit_trial(root, manifest_row(other_arm, "task-1", "t1", "pass", False), RECORDS_TEXT, {"task_id": "task-1", "trial_id": "t1"})
    assert [each.arm for each in load_trials(root)] == ["baseline", "no-mcp-servers"]
