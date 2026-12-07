"""Check the locked commit: records first, one appended line, rollback on failure."""

from __future__ import annotations

import json
import multiprocessing
import os
from pathlib import Path

import pytest

from token_table_support.records import load_records, load_trials, require_records_tree
from trial_support import platform_seam
from trial_support.definitions import Arm, TrialItemBlocked
from trial_support.manifest import (
    commit_trial,
    held_manifest_lock,
    is_trial_done,
    manifest_keys,
    manifest_lock_path,
    manifest_row,
    provenance_line_key,
    records_relative_path,
    replace_file,
)
from trial_support.tests.windows_emulation import (
    EMULATED_BINARY_FLAG,
    FakeLockingModule,
    act_as_windows,
    emulate_crt_text_descriptors,
    install_fake_msvcrt,
)

ARM = Arm("claude-code", "baseline", "claude-fable-5-2", "high", (), "", None, 60)
RECORDS_TEXT = (
    '{"message_id": "msg_a", "model": "claude-fable-5-2", "input_tokens": 1,'
    ' "cache_creation_input_tokens": 2, "cache_read_input_tokens": 3, "output_tokens": 4}\n'
)
CONCURRENT_WRITER_COUNT = 8


def _root(tmp_path: Path) -> Path:
    (tmp_path / "trials.jsonl").write_text("")
    return tmp_path


def _commit_one(root_name: str, trial_number: int) -> None:
    commit_trial(Path(root_name), manifest_row(ARM, "task-1", f"t{trial_number}", "pass", True), RECORDS_TEXT)


def test_records_path_is_the_one_the_table_builder_requires() -> None:
    assert records_relative_path(ARM, "task-1", "t3") == "usage_records/claude-code/baseline/task-1/t3.jsonl"
    assert manifest_row(ARM, "task-1", "t3", "pass", False)["usage_records"] == records_relative_path(ARM, "task-1", "t3")


def test_commit_writes_records_then_one_row(tmp_path: Path) -> None:
    root = _root(tmp_path)
    commit_trial(root, manifest_row(ARM, "task-1", "t1", "fail", False), RECORDS_TEXT)
    all_trials = load_trials(root)
    require_records_tree(root, all_trials)
    assert load_records(root, all_trials[0])[0].generated_tokens == 4
    assert (root / "trials.jsonl").read_text().count("\n") == 1
    assert is_trial_done(root, manifest_keys(root), ARM, "task-1", "t1")


def test_concurrent_commits_append_whole_lines(tmp_path: Path) -> None:
    root = _root(tmp_path)
    context = multiprocessing.get_context("spawn")
    all_processes = [
        context.Process(target=_commit_one, args=(str(root), each_number))
        for each_number in range(1, CONCURRENT_WRITER_COUNT + 1)
    ]
    for each_process in all_processes:
        each_process.start()
    for each_process in all_processes:
        each_process.join()
    assert [each_process.exitcode for each_process in all_processes] == [0] * CONCURRENT_WRITER_COUNT
    all_rows = [json.loads(each_line) for each_line in (root / "trials.jsonl").read_text().splitlines()]
    assert sorted(each_row["trial_id"] for each_row in all_rows) == sorted(
        f"t{each_number}" for each_number in range(1, CONCURRENT_WRITER_COUNT + 1)
    )
    require_records_tree(root, load_trials(root))


def test_duplicate_key_is_refused_and_keeps_the_first_records(tmp_path: Path) -> None:
    root = _root(tmp_path)
    commit_trial(root, manifest_row(ARM, "task-1", "t1", "pass", True), RECORDS_TEXT)
    with pytest.raises(TrialItemBlocked, match="already holds"):
        commit_trial(root, manifest_row(ARM, "task-1", "t1", "fail", True), RECORDS_TEXT.replace('"output_tokens": 4', '"output_tokens": 9'))
    assert load_records(root, load_trials(root)[0])[0].generated_tokens == 4


@pytest.mark.parametrize("written_fraction", [None, 0.5])
def test_failed_append_removes_records_and_restores_the_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, written_fraction: float | None
) -> None:
    root = _root(tmp_path)
    commit_trial(root, manifest_row(ARM, "task-1", "t1", "pass", True), RECORDS_TEXT)
    manifest_before = (root / "trials.jsonl").read_bytes()
    original_write = os.write

    def failing_write(descriptor: int, line_bytes: bytes) -> int:
        if written_fraction is None:
            raise OSError("disk full")
        return original_write(descriptor, line_bytes[: int(len(line_bytes) * written_fraction)])

    monkeypatch.setattr("trial_support.manifest.os.write", failing_write)
    with pytest.raises(OSError):
        commit_trial(root, manifest_row(ARM, "task-1", "t2", "pass", True), RECORDS_TEXT)
    assert (root / "trials.jsonl").read_bytes() == manifest_before
    assert not (root / "usage_records/claude-code/baseline/task-1/t2.jsonl").exists()


def test_manifest_without_trailing_newline_is_refused(tmp_path: Path) -> None:
    root = _root(tmp_path)
    commit_trial(root, manifest_row(ARM, "task-1", "t1", "pass", True), RECORDS_TEXT)
    (root / "trials.jsonl").write_text((root / "trials.jsonl").read_text().rstrip("\n"))
    with pytest.raises(TrialItemBlocked, match="newline"):
        commit_trial(root, manifest_row(ARM, "task-1", "t2", "pass", True), RECORDS_TEXT)
    assert not (root / "usage_records/claude-code/baseline/task-1/t2.jsonl").exists()


def test_row_without_records_is_a_failure_and_records_without_row_is_pending(tmp_path: Path) -> None:
    root = _root(tmp_path)
    commit_trial(root, manifest_row(ARM, "task-1", "t1", "pass", True), RECORDS_TEXT)
    orphan_records = root / "usage_records/claude-code/baseline/task-1/t2.jsonl"
    orphan_records.write_text(RECORDS_TEXT)
    assert not is_trial_done(root, manifest_keys(root), ARM, "task-1", "t2")
    (root / "usage_records/claude-code/baseline/task-1/t1.jsonl").unlink()
    with pytest.raises(TrialItemBlocked, match="manifest-row-without-records"):
        is_trial_done(root, manifest_keys(root), ARM, "task-1", "t1")


def _act_as_windows_with_text_descriptors(monkeypatch: pytest.MonkeyPatch) -> tuple[FakeLockingModule, list[tuple[str, int]]]:
    fake_module = FakeLockingModule()
    install_fake_msvcrt(monkeypatch, fake_module)
    act_as_windows(monkeypatch)
    return fake_module, emulate_crt_text_descriptors(monkeypatch)


def test_windows_commit_locks_with_msvcrt_and_opens_the_manifest_in_binary_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _root(tmp_path)
    fake_module, all_opened = _act_as_windows_with_text_descriptors(monkeypatch)
    commit_trial(root, manifest_row(ARM, "task-1", "t1", "pass", True), RECORDS_TEXT)
    all_manifest_flags = [each_flags for each_name, each_flags in all_opened if each_name == "trials.jsonl"]
    assert len(all_manifest_flags) == 1 and all_manifest_flags[0] & EMULATED_BINARY_FLAG
    assert [each_call[1] for each_call in fake_module.all_calls] == [fake_module.LK_NBLCK, fake_module.LK_UNLCK]
    manifest_bytes = (root / "trials.jsonl").read_bytes()
    assert manifest_bytes.endswith(b"}\n") and b"\r" not in manifest_bytes
    assert b"\\" not in manifest_bytes


def test_windows_text_descriptors_leave_every_committed_file_lf_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _root(tmp_path)
    _act_as_windows_with_text_descriptors(monkeypatch)
    for each_trial_id, each_provenance_trial_id in (("t1", "t1"), ("t2", "t2"), ("t3", "t1")):
        provenance_fields = {"task_id": "task-1", "trial_id": each_provenance_trial_id}
        commit_trial(root, manifest_row(ARM, "task-1", each_trial_id, "pass", True), RECORDS_TEXT, provenance_fields)
    all_written = [root / "trials.jsonl", root / "run_logs/claude-code/baseline.jsonl"]
    all_written += sorted((root / "usage_records").rglob("*.jsonl"))
    assert len(all_written) == 5
    for each_path in all_written:
        assert b"\r" not in each_path.read_bytes(), each_path


def test_text_descriptor_emulation_exposes_a_manifest_opened_without_the_binary_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _root(tmp_path)
    _act_as_windows_with_text_descriptors(monkeypatch)
    monkeypatch.setattr("trial_support.manifest.binary_open_flag", lambda: 0)
    commit_trial(root, manifest_row(ARM, "task-1", "t1", "pass", True), RECORDS_TEXT)
    assert b"}\r" in (root / "trials.jsonl").read_bytes()


def test_provenance_line_is_appended_with_the_row_and_removed_with_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _root(tmp_path)
    commit_trial(root, manifest_row(ARM, "task-1", "t1", "pass", True), RECORDS_TEXT, {"task_id": "task-1", "trial_id": "t1"})
    provenance_path = root / "run_logs" / "claude-code" / "baseline.jsonl"
    assert provenance_path.read_bytes() == b'{"task_id": "task-1", "trial_id": "t1"}\n'
    original_write = os.write

    def failing_row_write(descriptor: int, line_bytes: bytes) -> int:
        if b"usage_records" in line_bytes:
            raise OSError("disk full")
        return original_write(descriptor, line_bytes)

    monkeypatch.setattr("trial_support.manifest.os.write", failing_row_write)
    with pytest.raises(OSError, match="disk full"):
        commit_trial(root, manifest_row(ARM, "task-1", "t2", "pass", True), RECORDS_TEXT, {"task_id": "task-1", "trial_id": "t2"})
    assert provenance_path.read_bytes() == b'{"task_id": "task-1", "trial_id": "t1"}\n'
    assert not (root / "usage_records/claude-code/baseline/task-1/t2.jsonl").exists()
    assert len(load_trials(root)) == 1


@pytest.mark.parametrize(
    ("line_bytes", "expected_key"),
    [
        (b'{"task_id": "t-a", "trial_id": "t1", "account_digest": "x"}\n', ("t-a", "t1")),
        (b'{"task_id": "t-a"}', ("t-a", None)),
        (b"[1]\n", None),
        (b"not json\n", None),
        (b"\xff\n", None),
    ],
)
def test_provenance_line_key_reads_task_and_trial(line_bytes: bytes, expected_key: tuple[object, object] | None) -> None:
    assert provenance_line_key(line_bytes) == expected_key


def test_replace_file_swaps_the_bytes_and_leaves_no_temporary_file(tmp_path: Path) -> None:
    target_path = tmp_path / "log.jsonl"
    target_path.write_bytes(b"old\n")
    replace_file(target_path, b"new\n")
    assert target_path.read_bytes() == b"new\n"
    assert sorted(each.name for each in tmp_path.iterdir()) == ["log.jsonl"]


def test_manifest_lock_path_names_a_sidecar_keyed_by_the_resolved_eval_root(tmp_path: Path) -> None:
    first_root = tmp_path / "first"
    second_root = tmp_path / "second"
    lock_path = manifest_lock_path(first_root)
    assert lock_path.name.startswith("token-reduction-manifest-") and lock_path.suffix == ".lock"
    assert lock_path.parent != first_root
    assert lock_path == manifest_lock_path(first_root / ".." / "first")
    assert lock_path != manifest_lock_path(second_root)


def test_held_manifest_lock_keeps_a_second_holder_out_until_released(tmp_path: Path) -> None:
    with held_manifest_lock(tmp_path) as lock_path:
        descriptor = os.open(lock_path, os.O_RDWR | platform_seam.binary_open_flag())
        try:
            assert platform_seam.try_lock_exclusive(descriptor) is False
        finally:
            os.close(descriptor)
    descriptor = os.open(lock_path, os.O_RDWR | platform_seam.binary_open_flag())
    try:
        assert platform_seam.try_lock_exclusive(descriptor) is True
        platform_seam.unlock(descriptor)
    finally:
        os.close(descriptor)


def test_replace_file_that_fails_before_the_swap_keeps_the_target_and_leaves_no_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_path = tmp_path / "trials.jsonl"
    target_path.write_bytes(b"old\n")

    def fail_fsync(descriptor: int) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("trial_support.manifest.os.fsync", fail_fsync)
    with pytest.raises(OSError, match="No space left on device"):
        replace_file(target_path, b"new\n")
    assert target_path.read_bytes() == b"old\n"
    assert sorted(each.name for each in tmp_path.iterdir()) == ["trials.jsonl"]
