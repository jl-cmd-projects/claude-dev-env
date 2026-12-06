"""Check how an edit task's check process starts in a jail and how the jail stops it, through the platform seam."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import ClassVar

import pytest

from grade_support import process_jail
from grade_support.config.constants import (
    ALL_CHILD_INTERPRETER_FLAGS,
    LAUNCHER_GO_BYTE,
    LAUNCHER_READY_BYTE,
    RESTRICTED_LAUNCHER_PATH,
)
from grade_support.input_errors import GradeIntegrityRunStop
from grade_support.tests.grading_helpers import edit_task, grade_edit, python_check

FAKE_JOB_HANDLE = 7
ALL_LAUNCHER_PREFIX = [sys.executable, *ALL_CHILD_INTERPRETER_FLAGS, str(RESTRICTED_LAUNCHER_PATH)]


class FakeStream:
    """Stand in for one child pipe, hand out its scripted bytes, and record what the grader wrote and whether it closed it."""

    def __init__(self, scripted: bytes = b"") -> None:
        self.is_closed = False
        self.remaining = scripted
        self.written = b""

    def write(self, payload: bytes) -> int:
        self.written += payload
        return len(payload)

    def read(self, byte_count: int = -1) -> bytes:
        taken = self.remaining if byte_count < 0 else self.remaining[:byte_count]
        self.remaining = self.remaining[len(taken) :]
        return taken

    def close(self) -> None:
        self.is_closed = True


class FakeCheckProcess:
    """Stand in for ``subprocess.Popen`` and record how the grader starts and stops it."""

    all_instances: ClassVar[list[FakeCheckProcess]] = []

    def __init__(self, all_arguments: list[str], **all_options: object) -> None:
        self.all_arguments = all_arguments
        self.all_options = all_options
        self.pid = 4242
        self.kill_count = 0
        self.has_exited = False
        self.stdin = FakeStream()
        self.stdout = FakeStream(LAUNCHER_READY_BYTE)
        self.stderr = FakeStream()
        FakeCheckProcess.all_instances.append(self)

    def wait(self, timeout: float | None = None) -> int:
        if timeout is not None and self.all_arguments[-1] == "hang":
            raise subprocess.TimeoutExpired(self.all_arguments, timeout)
        self.has_exited = True
        return 0

    def poll(self) -> int | None:
        return 0 if self.has_exited else None

    def kill(self) -> None:
        self.kill_count += 1
        self.has_exited = True


class FakeKernel32:
    """Record the Job object calls the jail makes."""

    def __init__(self) -> None:
        self.all_calls: list[tuple[str, int]] = []

    def TerminateJobObject(self, job_handle: int, exit_code: int) -> int:
        self.all_calls.append(("terminate", job_handle))
        return 1

    def CloseHandle(self, job_handle: int) -> int:
        self.all_calls.append(("close", job_handle))
        return 1


@pytest.fixture
def windows_check_seam(monkeypatch: pytest.MonkeyPatch) -> FakeKernel32:
    fake_kernel32 = FakeKernel32()
    FakeCheckProcess.all_instances = []

    def refuse_killpg(*all_arguments: object) -> None:
        raise AssertionError("os.killpg must not run on Windows")

    def record_job(child: FakeCheckProcess) -> int:
        fake_kernel32.all_calls.append(("assign", child.pid))
        return FAKE_JOB_HANDLE

    monkeypatch.setattr(process_jail, "is_windows", lambda: True)
    monkeypatch.setattr(process_jail, "_windows_job", record_job)
    monkeypatch.setattr(process_jail, "_kernel32", lambda: fake_kernel32)
    monkeypatch.setattr("grade_support.process_jail.subprocess.Popen", FakeCheckProcess)
    monkeypatch.setattr(process_jail.os, "killpg", refuse_killpg, raising=False)
    return fake_kernel32


def test_should_start_a_windows_check_in_a_new_group_and_end_its_job_on_timeout(
    tmp_path: Path, windows_check_seam: FakeKernel32
) -> None:
    assert grade_edit(edit_task(python_check("hang")), tmp_path, timeout_seconds=1) == "fail"
    (started,) = FakeCheckProcess.all_instances
    assert started.all_arguments[: len(ALL_LAUNCHER_PREFIX)] == ALL_LAUNCHER_PREFIX
    assert started.all_arguments[len(ALL_LAUNCHER_PREFIX) :] == [sys.executable, "-c", "hang"]
    assert started.stdin.written == LAUNCHER_GO_BYTE
    assert started.all_options["creationflags"] == 0x00000200
    assert "start_new_session" not in started.all_options
    assert windows_check_seam.all_calls == [("assign", 4242), ("terminate", FAKE_JOB_HANDLE), ("close", FAKE_JOB_HANDLE)]
    assert started.kill_count == 1


def test_should_end_the_job_of_a_windows_check_that_exits_in_time(tmp_path: Path, windows_check_seam: FakeKernel32) -> None:
    assert grade_edit(edit_task(python_check("pass")), tmp_path) == "pass"
    assert windows_check_seam.all_calls == [("assign", 4242), ("terminate", FAKE_JOB_HANDLE), ("close", FAKE_JOB_HANDLE)]
    (started,) = FakeCheckProcess.all_instances
    assert started.kill_count == 0


def test_should_stop_the_run_when_windows_refuses_the_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, windows_check_seam: FakeKernel32
) -> None:
    def refuse_job(child: FakeCheckProcess) -> int:
        raise OSError(5, "access denied")

    monkeypatch.setattr(process_jail, "_windows_job", refuse_job)
    with pytest.raises(GradeIntegrityRunStop, match="could not start in its jail"):
        grade_edit(edit_task(python_check("pass")), tmp_path)
    (started,) = FakeCheckProcess.all_instances
    assert started.kill_count == 1
    assert started.stdin.is_closed and started.stdout.is_closed and started.stderr.is_closed


def test_should_stop_the_run_when_the_launcher_never_writes_its_ready_byte(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, windows_check_seam: FakeKernel32
) -> None:
    class UnrestrictedLauncher(FakeCheckProcess):
        def __init__(self, all_arguments: list[str], **all_options: object) -> None:
            super().__init__(all_arguments, **all_options)
            self.stdout = FakeStream(b"")

    monkeypatch.setattr("grade_support.process_jail.subprocess.Popen", UnrestrictedLauncher)
    with pytest.raises(GradeIntegrityRunStop, match="may not have run restricted"):
        grade_edit(edit_task(python_check("pass")), tmp_path)
