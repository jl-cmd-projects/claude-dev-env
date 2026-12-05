"""Check how an edit task's check process starts and stops on Windows, through the platform seam."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from grade_support.tests.grading_helpers import edit_task, grade_edit, python_check


class FakeCheckProcess:
    """Stand in for ``subprocess.Popen`` and record how the grader starts and stops it."""

    all_instances: list["FakeCheckProcess"] = []

    def __init__(self, all_arguments: list[str], **all_options: object) -> None:
        self.all_arguments = all_arguments
        self.all_options = all_options
        self.pid = 4242
        self.kill_count = 0
        self.wait_count = 0
        FakeCheckProcess.all_instances.append(self)

    def wait(self, timeout: float | None = None) -> int:
        self.wait_count += 1
        if timeout is not None and self.all_arguments[-1] == "hang":
            raise subprocess.TimeoutExpired(self.all_arguments, timeout)
        return 0

    def kill(self) -> None:
        self.kill_count += 1


@pytest.fixture
def windows_check_seam(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    all_tree_kills: list[list[str]] = []
    FakeCheckProcess.all_instances = []

    def refuse_killpg(*all_arguments: object) -> None:
        raise AssertionError("os.killpg must not run on Windows")

    def record_taskkill(all_arguments: list[str], **all_options: object) -> subprocess.CompletedProcess[bytes]:
        assert not all_options.get("shell")
        all_tree_kills.append(all_arguments)
        return subprocess.CompletedProcess(all_arguments, 0)

    monkeypatch.setattr("grade_support.check_process.is_windows", lambda: True)
    monkeypatch.setattr("grade_support.check_process.subprocess.Popen", FakeCheckProcess)
    monkeypatch.setattr("grade_support.check_process.subprocess.run", record_taskkill)
    monkeypatch.setattr("grade_support.check_process.os.killpg", refuse_killpg, raising=False)
    return all_tree_kills


def test_windows_check_starts_a_new_process_group_and_kills_its_tree_on_timeout(
    tmp_path: Path, windows_check_seam: list[list[str]]
) -> None:
    assert grade_edit(edit_task(python_check("hang")), tmp_path, timeout_seconds=1) == "fail"
    (started,) = FakeCheckProcess.all_instances
    assert started.all_options["creationflags"] == 0x00000200
    assert "start_new_session" not in started.all_options
    assert windows_check_seam == [["taskkill", "/T", "/F", "/PID", "4242"]]
    assert started.kill_count == 0


def test_windows_check_that_exits_in_time_runs_no_taskkill(tmp_path: Path, windows_check_seam: list[list[str]]) -> None:
    assert grade_edit(edit_task(python_check("pass")), tmp_path) == "pass"
    assert windows_check_seam == []


@pytest.mark.parametrize("taskkill_failure", ["exit", "missing"])
def test_windows_tree_kill_falls_back_to_popen_kill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, windows_check_seam: list[list[str]], taskkill_failure: str
) -> None:
    def failing_taskkill(all_arguments: list[str], **all_options: object) -> subprocess.CompletedProcess[bytes]:
        if taskkill_failure == "missing":
            raise FileNotFoundError("taskkill")
        return subprocess.CompletedProcess(all_arguments, 128)

    monkeypatch.setattr("grade_support.check_process.subprocess.run", failing_taskkill)
    assert grade_edit(edit_task(python_check("hang")), tmp_path, timeout_seconds=1) == "fail"
    (started,) = FakeCheckProcess.all_instances
    assert started.kill_count == 1
