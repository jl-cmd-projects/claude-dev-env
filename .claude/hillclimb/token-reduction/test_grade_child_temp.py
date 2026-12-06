"""Each grading child writes temporary files in a folder of its own, which no other child sees and which the grader removes."""

from __future__ import annotations

import json
import logging
import os
import shutil
import stat
import sys
import tempfile
from pathlib import Path

import pytest

import grade
from grade_support import child_temp
from grade_support.check_process import child_environment
from grade_support.process_jail import run_jailed

EVAL_ROOT = Path(grade.__file__).resolve().parent
FIXTURE = EVAL_ROOT / "fixture"
TASKS = EVAL_ROOT / "tasks.json"
WINDOW_TASK = "fix-window-off-by-one"
WINDOWS_MODULE = "ledgerflow/analytics/windows.py"
TEMP_PROBE = """import json, os, sys, tempfile
folder = tempfile.gettempdir()
written = os.path.join(folder, 'left-by-child.txt')
was_there = os.path.exists(written)
with open(written, 'w') as handle:
    handle.write('child data')
with tempfile.TemporaryFile() as scratch:
    scratch.write(b'x')
sys.stdout.write(json.dumps({'temp': os.environ.get('TEMP'), 'tmp': os.environ.get('TMP'), 'folder': folder, 'was_there': was_there}) + '\\n')
"""
LOCKING_PROBE = """import ctypes, os, sys, tempfile
folder = tempfile.gettempdir()
with open(os.path.join(folder, 'kept.txt'), 'w') as handle:
    handle.write('x')
advapi32 = ctypes.WinDLL('advapi32', use_last_error=True)
descriptor = ctypes.c_void_p()
assert advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW('D:P(D;OICI;DCSD;;;WD)(A;OICI;FA;;;OW)', 1, ctypes.byref(descriptor), None)
assert advapi32.SetFileSecurityW(folder, 4, descriptor)
assert advapi32.SetFileSecurityW(os.path.join(folder, 'kept.txt'), 4, descriptor)
sys.stdout.write(folder + '\\n')
"""
DENY_DELETE_SDDL = "D:P(D;OICI;DCSD;;;WD)(A;OICI;FA;;;OW)"


def _probe(tmp_path: Path, name: str, text: str) -> Path:
    probe_path = tmp_path / name
    probe_path.write_text(text, encoding="utf-8")
    return probe_path


def _run_probe(probe_path: Path, working_directory: Path, *all_extra: str) -> bytes:
    jailed_run = run_jailed(
        [sys.executable, "-I", "-S", "-B", str(probe_path), *all_extra],
        working_directory,
        child_environment(),
        b"",
        60,
        4096,
        4096,
    )
    assert jailed_run.exit_code == 0, jailed_run.stderr_tail
    return jailed_run.stdout_head


def test_should_give_each_child_a_fresh_writable_temporary_folder_and_remove_it(
    tmp_path: Path,
) -> None:
    probe_path = _probe(tmp_path, "temp_probe.py", TEMP_PROBE)
    first = json.loads(_run_probe(probe_path, tmp_path))
    second = json.loads(_run_probe(probe_path, tmp_path))
    for each_report in (first, second):
        assert each_report["temp"] == each_report["tmp"] == each_report["folder"]
        assert not Path(each_report["folder"]).exists()
        assert not each_report["was_there"]
    assert first["folder"] != second["folder"]
    assert Path(first["folder"]).parent == Path(tempfile.gettempdir())


@pytest.mark.skipif(sys.platform != "win32", reason="access lists exist on Windows only")
def test_should_remove_a_child_temporary_folder_whose_child_denied_its_deletion(tmp_path: Path) -> None:
    probe_path = _probe(tmp_path, "locking_probe.py", LOCKING_PROBE)
    child_folder = Path(_run_probe(probe_path, tmp_path).decode("utf-8").strip())
    assert child_folder.parent == Path(tempfile.gettempdir())
    assert not child_folder.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="directory junctions exist on Windows only")
def test_should_remove_a_locked_child_temporary_folder_without_following_a_junction_inside_it(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "sentinel.txt"
    sentinel.write_text("keep", encoding="utf-8")
    folder = tmp_path / "child-temp"
    folder.mkdir()
    (folder / "nested").mkdir()
    (folder / "nested" / "data.txt").write_text("x", encoding="utf-8")
    pytest.importorskip("_winapi").CreateJunction(str(outside), str(folder / "nested" / "outside-link"))
    child_temp._set_security(str(folder / "nested"), DENY_DELETE_SDDL, 4)
    child_temp.discard_child_folder(folder)
    assert not folder.exists()
    assert sentinel.read_text(encoding="utf-8") == "keep"
    assert [each.name for each in outside.iterdir()] == ["sentinel.txt"]


def _graded(tmp_path: Path, window_text: str, caplog: pytest.LogCaptureFixture) -> str:
    workspace = tmp_path / "work space"
    shutil.copytree(
        FIXTURE, workspace, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    (workspace / WINDOWS_MODULE).write_bytes(window_text.encode("utf-8"))
    with caplog.at_level(logging.WARNING, logger="grade.integrity"):
        return grade.grade_trial(
            grade.load_task(TASKS, WINDOW_TASK),
            "",
            workspace,
            FIXTURE,
            grade.load_production_paths(TASKS),
        )


def test_should_log_why_a_check_failed_when_the_production_code_crashes_on_import(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    fixed_text = (
        (FIXTURE / WINDOWS_MODULE)
        .read_bytes()
        .decode("utf-8")
        .replace(
            "len(all_amounts) - window_size)", "len(all_amounts) - window_size + 1)"
        )
    )
    crashing_text = (
        fixed_text + "\nraise OSError('no usable environment for this module')\n"
    )
    assert _graded(tmp_path, crashing_text, caplog) == "fail"
    all_messages = [
        each.getMessage() for each in caplog.records if each.name == "grade.integrity"
    ]
    assert any(
        "check failed" in each_message
        and "OSError: no usable environment for this module" in each_message
        for each_message in all_messages
    ), all_messages


def test_should_retry_removing_a_child_temporary_folder_while_a_dying_process_holds_a_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "child-temp"
    folder.mkdir()
    (folder / "held.tmp").write_bytes(b"x")
    remove_folder = child_temp._remove_folder
    all_attempts: list[str] = []

    def refuse_twice(folder_text: str) -> None:
        all_attempts.append(folder_text)
        if len(all_attempts) <= 4:
            raise PermissionError(32, "The process cannot access the file because it is being used by another process")
        remove_folder(folder_text)

    monkeypatch.setattr(child_temp, "_remove_folder", refuse_twice)
    monkeypatch.setattr(child_temp, "CHILD_TEMP_REMOVAL_DELAY_SECONDS", 0)
    child_temp.discard_child_folder(folder)
    assert not folder.exists()


def test_should_stop_the_run_when_a_child_temporary_folder_stays(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "child-temp"
    folder.mkdir()

    def always_refuse(folder_text: str) -> None:
        raise PermissionError(32, "in use")

    monkeypatch.setattr(child_temp, "_remove_folder", always_refuse)
    monkeypatch.setattr(child_temp, "_grant_owner_full_access", lambda folder_text: None)
    monkeypatch.setattr(child_temp, "CHILD_TEMP_REMOVAL_DELAY_SECONDS", 0)
    with pytest.raises(child_temp.GradeIntegrityRunStop, match="could not be removed"):
        child_temp.discard_child_folder(folder)


def test_should_remove_a_child_temporary_folder_holding_a_read_only_subfolder(tmp_path: Path) -> None:
    folder = tmp_path / "child-temp"
    (folder / "copied" / "inner").mkdir(parents=True)
    (folder / "copied" / "inner" / "data.txt").write_text("x", encoding="utf-8")
    os.chmod(folder / "copied" / "inner" / "data.txt", stat.S_IREAD)
    os.chmod(folder / "copied" / "inner", stat.S_IREAD | stat.S_IEXEC)
    os.chmod(folder / "copied", stat.S_IREAD | stat.S_IEXEC)
    child_temp.discard_child_folder(folder)
    assert not folder.exists()


def test_should_accept_a_child_temporary_folder_the_child_already_removed(tmp_path: Path) -> None:
    child_temp.discard_child_folder(tmp_path / "already-gone")
