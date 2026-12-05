"""Every filesystem error of the runner ends the run with exit 3, never exit 1 or 2."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
import run_trials
from trial_support.config.constants import (
    FILESYSTEM_FATAL_EXIT_CODE,
    MISSING_TRIALS_EXIT_CODE,
)
from trial_support.tests.scripted_streams import (
    ScriptedLauncher,
    agreeing_stream,
    answer_grader,
    build_eval_root,
    two_request_events,
)

ORPHAN_RELATIVE = "usage_records/claude-code/baseline/task-1/t9.jsonl"


def _run(root: Path, lock_directory: Path, grader=answer_grader) -> int:
    run_directory = root.parent / "run"
    run_directory.mkdir(exist_ok=True)
    return run_trials.run_arms(
        root,
        ["baseline"],
        1,
        None,
        False,
        lambda is_direct: ScriptedLauncher(
            [agreeing_stream(two_request_events())], broker_account="acct"
        ),
        grader,
        lambda: "2.5.0",
        run_directory,
        7,
        lock_directory,
    )


@pytest.fixture
def eval_root(tmp_path: Path) -> Path:
    root = tmp_path / "eval"
    root.mkdir()
    return build_eval_root(root)


def test_records_directory_blocked_by_a_file_exits_3(
    eval_root: Path, tmp_path: Path
) -> None:
    blocker = eval_root / "usage_records" / "claude-code"
    blocker.parent.mkdir(parents=True)
    blocker.write_bytes(b"")
    assert _run(eval_root, tmp_path) == FILESYSTEM_FATAL_EXIT_CODE
    assert (eval_root / "trials.jsonl").read_bytes() == b""


def test_run_log_path_that_is_a_directory_exits_3(
    eval_root: Path, tmp_path: Path
) -> None:
    (eval_root / "run_logs" / "claude-code" / "baseline.jsonl").mkdir(parents=True)
    assert _run(eval_root, tmp_path) == FILESYSTEM_FATAL_EXIT_CODE
    assert (eval_root / "trials.jsonl").read_bytes() == b""
    assert not (
        eval_root / "usage_records/claude-code/baseline/task-1/t1.jsonl"
    ).exists()


def test_missing_lock_directory_exits_3(eval_root: Path, tmp_path: Path) -> None:
    assert (
        _run(eval_root, tmp_path / "no-such-lock-directory")
        == FILESYSTEM_FATAL_EXIT_CODE
    )


def test_orphan_records_file_that_cannot_be_removed_exits_3(
    eval_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    orphan = eval_root / ORPHAN_RELATIVE
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b"{}\n")
    original_unlink = Path.unlink

    def refuse_orphan(self: Path, missing_ok: bool = False) -> None:
        if self == orphan:
            raise PermissionError(13, "Permission denied", str(self))
        original_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse_orphan)
    assert _run(eval_root, tmp_path) == FILESYSTEM_FATAL_EXIT_CODE
    assert orphan.exists()


@pytest.mark.skipif(
    os.name != "nt",
    reason="only Windows refuses to remove a file another process holds open",
)
def test_orphan_records_file_held_open_by_another_process_exits_3(
    eval_root: Path, tmp_path: Path
) -> None:
    orphan = eval_root / ORPHAN_RELATIVE
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b"{}\n")
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import sys,time;f=open(sys.argv[1],'rb');print('open',flush=True);time.sleep(30)",
            str(orphan),
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout is not None and holder.stdout.readline().strip() == "open"
        assert _run(eval_root, tmp_path) == FILESYSTEM_FATAL_EXIT_CODE
    finally:
        holder.kill()
        holder.wait()


def test_grader_oserror_stays_one_missing_trial(
    eval_root: Path, tmp_path: Path
) -> None:
    def failing_grader(*all_arguments: object) -> str:
        raise OSError("clean room cannot be built")

    assert _run(eval_root, tmp_path, grader=failing_grader) == MISSING_TRIALS_EXIT_CODE
    assert (eval_root / "trials.jsonl").read_bytes() == b""
