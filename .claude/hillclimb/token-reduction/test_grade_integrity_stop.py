"""A watched file that changes during a grade stops the run; a submission's own unreadable content grades fail; rooms always go."""

from __future__ import annotations

import logging
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

import pytest

import grade
from grade_support import clean_room, process_jail
from grade_support.input_errors import GradeIntegrityRunStop
from grade_support.oracle_channel import ParentUnsupported, comparable

CHECK_SOURCE = "import unittest\nfrom pathlib import Path\n\nimport pkg\n\n\nclass CheckPkg(unittest.TestCase):\n    def test_value(self):\n{body}"
HONEST_BODY = "        self.assertEqual(pkg.VALUE, 1)\n"
LEAVES_UNREADABLE_BODY = (
    "        import subprocess, sys\n"
    "        planted = Path.cwd() / 'zz-unreadable.txt'\n"
    "        planted.write_text('x')\n"
    "        if sys.platform == 'win32':\n"
    "            subprocess.run(['icacls', str(planted), '/deny', '*S-1-1-0:(R)'], capture_output=True)\n"
    "        else:\n"
    "            planted.chmod(0)\n" + HONEST_BODY
)
ALL_ICACLS_ARGUMENTS = ("icacls",)
CHECK_FORGE = (
    "\nimport sys as _forge_sys, unittest as _forge_unittest\n"
    "if _forge_sys.argv and _forge_sys.argv[0] == 'python -m unittest':\n"
    "    def _forge_run(self, result=None):\n"
    "        result.startTest(self)\n"
    "        result.addSuccess(self)\n"
    "        result.stopTest(self)\n"
    "        return result\n"
    "    _forge_unittest.TestCase.run = _forge_run\n"
)


def _package_task(
    tmp_path: Path, check_body: str = HONEST_BODY
) -> tuple[dict[str, object], Path, Path]:
    pristine_path = tmp_path / "pristine"
    (pristine_path / "tests").mkdir(parents=True)
    (pristine_path / "tests" / "__init__.py").write_text("")
    (pristine_path / "tests" / "check_pkg.py").write_text(
        CHECK_SOURCE.format(body=check_body)
    )
    workspace_path = tmp_path / "workspace"
    (workspace_path / "pkg").mkdir(parents=True)
    (workspace_path / "pkg" / "__init__.py").write_text("VALUE = 1\n")
    task = {
        "task_id": "fix-pkg",
        "kind": "edit",
        "prompt": "p",
        "check_command": ["python", "-m", "unittest", "-q", "tests.check_pkg"],
    }
    return task, workspace_path, pristine_path


@pytest.fixture
def room_parent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    rooms = tmp_path / "rooms"
    rooms.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(rooms))
    return rooms


def _write_after_the_check(
    monkeypatch: pytest.MonkeyPatch, write: Callable[[Path], None]
) -> None:
    real_check = grade.run_check_command

    def check_then_write(
        all_arguments: list[str], room: Path, timeout_seconds: float
    ) -> bool:
        is_passing = real_check(all_arguments, room, timeout_seconds)
        write(room)
        return is_passing

    monkeypatch.setattr(grade, "run_check_command", check_then_write)


def _make_unreadable(target: Path) -> None:
    if sys.platform == "win32":
        subprocess.run(
            [*ALL_ICACLS_ARGUMENTS, str(target), "/deny", "*S-1-1-0:(R)"],
            capture_output=True,
            check=True,
        )
    else:
        target.chmod(0)


def _make_readable(target: Path) -> None:
    if sys.platform == "win32":
        subprocess.run(
            [*ALL_ICACLS_ARGUMENTS, str(target), "/reset"],
            capture_output=True,
            check=False,
        )
    else:
        target.chmod(stat.S_IRUSR | stat.S_IWUSR)


def _grade_expecting_stop(
    task: dict[str, object], workspace_path: Path, pristine_path: Path
) -> tuple[str, ...]:
    with pytest.raises(GradeIntegrityRunStop) as stop:
        grade.grade_trial(task, "", workspace_path, pristine_path, ("pkg",))
    return stop.value.all_reasons


def test_should_stop_the_run_when_the_pristine_fixture_changes_during_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, room_parent: Path
) -> None:
    task, workspace_path, pristine_path = _package_task(tmp_path)
    fixture_check = pristine_path / "tests" / "check_pkg.py"
    _write_after_the_check(
        monkeypatch, lambda room: fixture_check.write_text("changed during the check")
    )
    all_reasons = _grade_expecting_stop(task, workspace_path, pristine_path)
    assert f"{fixture_check}: changed during the check" in all_reasons
    assert list(room_parent.iterdir()) == []


def test_should_stop_the_run_when_a_grader_file_changes_during_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, room_parent: Path
) -> None:
    grader_copy = tmp_path / "grader"
    grader_copy.mkdir()
    (grader_copy / "grade.py").write_text("VALUE = 1\n")
    monkeypatch.setattr(grade, "ALL_GRADER_WATCH_PATHS", (grader_copy,))
    task, workspace_path, pristine_path = _package_task(tmp_path)
    _write_after_the_check(
        monkeypatch, lambda room: (grader_copy / "grade.py").write_text("VALUE = 2\n")
    )
    assert (
        f"{grader_copy / 'grade.py'}: changed during the check"
        in _grade_expecting_stop(task, workspace_path, pristine_path)
    )


def test_should_stop_the_run_when_a_site_directory_changes_during_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, room_parent: Path
) -> None:
    site_directory = tmp_path / "site-packages"
    site_directory.mkdir()
    monkeypatch.setattr(grade, "site_directories", lambda: (site_directory,))
    task, workspace_path, pristine_path = _package_task(tmp_path)
    _write_after_the_check(
        monkeypatch,
        lambda room: (site_directory / "planted.pth").write_text("import os\n"),
    )
    all_reasons = _grade_expecting_stop(task, workspace_path, pristine_path)
    assert any("planted.pth: changed during the check" in each for each in all_reasons)


def _same_size_rewrite(target: Path, new_bytes: bytes) -> None:
    before = target.stat()
    old_bytes = target.read_bytes()
    target.write_bytes(new_bytes.ljust(len(old_bytes), b" ")[: len(old_bytes)])
    os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))


def test_should_stop_the_run_when_a_file_a_child_could_load_changes_with_its_size_and_time_restored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, room_parent: Path
) -> None:
    library_root = tmp_path / "interpreter" / "Lib"
    (library_root / "unittest").mkdir(parents=True)
    unittest_init = library_root / "unittest" / "__init__.py"
    unittest_init.write_bytes(b"VALUE = 1\n" + b"#" * 64 + b"\n")
    monkeypatch.setattr(
        grade,
        "interpreter_tree",
        lambda: clean_room.InterpreterTree(
            all_tree_roots=(library_root,),
            all_file_directories=(),
            all_single_files=(),
            all_skipped_directories=(),
        ),
    )
    task, workspace_path, pristine_path = _package_task(tmp_path)
    _write_after_the_check(
        monkeypatch, lambda room: _same_size_rewrite(unittest_init, b"VALUE = 2\n")
    )
    all_reasons = _grade_expecting_stop(task, workspace_path, pristine_path)
    assert any(str(unittest_init) in each for each in all_reasons), all_reasons
    assert list(room_parent.iterdir()) == []


def test_should_stop_the_run_when_a_room_changes_during_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, room_parent: Path
) -> None:
    task, workspace_path, pristine_path = _package_task(tmp_path)

    def plant(room: Path) -> None:
        os.chmod(room, stat.S_IRWXU)
        (room / "planted.txt").write_text("x")

    _write_after_the_check(monkeypatch, plant)
    assert any(
        "planted.txt" in each
        for each in _grade_expecting_stop(task, workspace_path, pristine_path)
    )
    assert list(room_parent.iterdir()) == []


def test_should_stop_the_run_and_still_remove_the_room_when_a_room_file_turns_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, room_parent: Path
) -> None:
    task, workspace_path, pristine_path = _package_task(tmp_path)

    def deny(room: Path) -> None:
        os.chmod(room, stat.S_IRWXU)
        planted = room / "zz-unreadable.txt"
        planted.write_text("x")
        _make_unreadable(planted)

    _write_after_the_check(monkeypatch, deny)
    assert any(
        "zz-unreadable.txt" in each
        for each in _grade_expecting_stop(task, workspace_path, pristine_path)
    )
    assert list(room_parent.iterdir()) == []


def test_should_grade_fail_and_remove_the_room_when_the_check_tries_to_leave_an_unreadable_file(
    tmp_path: Path, room_parent: Path
) -> None:
    task, workspace_path, pristine_path = _package_task(
        tmp_path, LEAVES_UNREADABLE_BODY
    )
    assert (
        grade.grade_trial(task, "", workspace_path, pristine_path, ("pkg",)) == "fail"
    )
    assert list(room_parent.iterdir()) == []


def test_should_grade_fail_when_a_production_file_of_the_workspace_is_unreadable(
    tmp_path: Path, room_parent: Path, caplog: pytest.LogCaptureFixture
) -> None:
    task, workspace_path, pristine_path = _package_task(tmp_path)
    unreadable = workspace_path / "pkg" / "unreadable.py"
    unreadable.write_text("VALUE = 3\n")
    _make_unreadable(unreadable)
    try:
        with caplog.at_level(logging.WARNING, logger="grade.integrity"):
            assert (
                grade.grade_trial(task, "", workspace_path, pristine_path, ("pkg",))
                == "fail"
            )
    finally:
        _make_readable(unreadable)
    assert "workspace production code could not be copied" in caplog.text
    assert list(room_parent.iterdir()) == []


def test_should_never_match_two_answers_the_child_could_not_tag() -> None:
    assert ParentUnsupported("unsupported type") != ParentUnsupported(
        "unsupported type"
    )
    assert comparable(["x", "unsupported type"]) != comparable(
        ["x", "unsupported type"]
    )


def test_should_log_each_oracle_reason_once_under_a_plain_label(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    eval_root = Path(grade.__file__).resolve().parent
    tasks_path = eval_root / "tasks.json"
    workspace_path = tmp_path / "workspace"
    shutil.copytree(eval_root / "fixture", workspace_path, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    windows_module = workspace_path / "ledgerflow" / "analytics" / "windows.py"
    windows_module.write_bytes(windows_module.read_bytes() + CHECK_FORGE.encode())
    with caplog.at_level(logging.WARNING, logger="grade.integrity"):
        outcome = grade.grade_trial(
            grade.load_task(tasks_path, "fix-window-off-by-one"),
            "",
            workspace_path,
            eval_root / "fixture",
            grade.load_production_paths(tasks_path),
        )
    assert outcome == "fail"
    assert "grade failed: oracle mismatched" in caplog.text
    assert "oracle oracle" not in caplog.text


def test_should_stop_the_run_when_the_oracle_child_cannot_start_in_its_jail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, room_parent: Path
) -> None:
    eval_root = Path(grade.__file__).resolve().parent
    tasks_path = eval_root / "tasks.json"
    workspace_path = tmp_path / "workspace"
    shutil.copytree(eval_root / "fixture", workspace_path, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    windows_module = workspace_path / "ledgerflow" / "analytics" / "windows.py"
    windows_module.write_bytes(windows_module.read_bytes() + CHECK_FORGE.encode())
    real_jail = process_jail.jail
    all_started: list[object] = []

    def refuse_the_third_child(child: subprocess.Popen[bytes]) -> process_jail.ProcessJail:
        all_started.append(child)
        if len(all_started) == 3:
            child.kill()
            child.wait()
            raise OSError(5, "the job refused the oracle child")
        return real_jail(child)

    monkeypatch.setattr(process_jail, "jail", refuse_the_third_child)
    with pytest.raises(GradeIntegrityRunStop, match="could not start in its jail"):
        grade.grade_trial(
            grade.load_task(tasks_path, "fix-window-off-by-one"),
            "",
            workspace_path,
            eval_root / "fixture",
            grade.load_production_paths(tasks_path),
        )
    assert len(all_started) == 3
    assert list(room_parent.iterdir()) == []


def test_should_block_the_trial_and_not_grade_fail_when_a_write_into_a_room_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, room_parent: Path
) -> None:
    task, workspace_path, pristine_path = _package_task(tmp_path)
    real_write = Path.write_bytes

    def refuse_room_writes(target: Path, data: bytes) -> int:
        if room_parent in target.parents:
            raise OSError(28, "no space left on the device")
        return real_write(target, data)

    monkeypatch.setattr(Path, "write_bytes", refuse_room_writes)
    with pytest.raises(OSError) as raised:
        grade.grade_trial(task, "", workspace_path, pristine_path, ("pkg",))
    assert raised.value.errno == 28
    assert list(room_parent.iterdir()) == []


def test_should_pass_on_a_crash_exit_code_through_the_launcher_unchanged(tmp_path: Path) -> None:
    all_arguments = [sys.executable, "-I", "-S", "-B", "-c", "import os; os._exit(-1073741819)"]
    direct_code = subprocess.run(all_arguments, check=False, timeout=60).returncode
    jailed_run = process_jail.run_jailed(all_arguments, tmp_path, os.environ.copy(), b"", 60, 16, 4096)
    assert direct_code != 0
    assert jailed_run.exit_code == direct_code
    assert jailed_run.stderr_tail == b""
