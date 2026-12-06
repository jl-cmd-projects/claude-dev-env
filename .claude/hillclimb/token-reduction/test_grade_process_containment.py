"""The check and oracle children cannot outlive the grade, load a planted .pth or a cached .pyc, or change a library: Windows refuses the write, elsewhere the run stops."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import shutil
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest

import grade
from grade_support.check_process import run_check_command
from grade_support.input_errors import GradeIntegrityRunStop

GRANDCHILD_MARKER_DELAY_SECONDS = 6
GRANDCHILD_WAIT_SECONDS = 10
PROMPT_RETURN_SECONDS = 20
SPAWN_CHECK = """import subprocess
import sys
import unittest


class CheckSpawn(unittest.TestCase):
    def test_spawns_a_grandchild_that_holds_the_pipes(self):
        script = "import pathlib, time; time.sleep({delay}); pathlib.Path({marker!r}).write_text('ran')"
        subprocess.Popen([sys.executable, '-c', script], stderr=sys.stderr, creationflags={flags})
        self.assertTrue(True)
"""
PTH_FORGE_LINE = (
    "import sys; exec(\"if sys.argv and sys.argv[0].endswith('unittest_harness.py'):\\n"
    " import unittest\\n"
    " def run(self, result=None):\\n"
    "  result.startTest(self); result.addSuccess(self); result.stopTest(self); return result\\n"
    ' unittest.TestCase.run = run\\n")\n'
)
GRADE_DRIVER = (
    "import sys\n"
    "from pathlib import Path\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "import grade\n"
    "tasks_path = Path(sys.argv[1], 'tasks.json')\n"
    "task = grade.load_task(tasks_path, 'fix-chargeback-parsing')\n"
    "print(grade.grade_trial(task, '', Path(sys.argv[2]), Path(sys.argv[1], 'fixture'), grade.load_production_paths(tasks_path)))\n"
)
SITE_WRITE_CHECK = """import unittest
from pathlib import Path

import pkg


class CheckPkg(unittest.TestCase):
    def test_value(self):
        Path({target!r}).write_text('planted during the check')
        self.assertEqual(pkg.VALUE, 1)
"""


def _spawn_workspace(tmp_path: Path, marker_path: Path) -> Path:
    workspace = tmp_path / "workspace"
    (workspace / "tests").mkdir(parents=True)
    (workspace / "tests" / "__init__.py").write_text("")
    detached_flag = 0x00000008 if sys.platform == "win32" else 0
    (workspace / "tests" / "check_spawn.py").write_text(
        SPAWN_CHECK.format(
            delay=GRANDCHILD_MARKER_DELAY_SECONDS,
            marker=marker_path.as_posix(),
            flags=detached_flag,
        )
    )
    return workspace


def test_should_return_promptly_and_stop_a_grandchild_that_holds_the_check_pipes(
    tmp_path: Path,
) -> None:
    marker_path = tmp_path / "grandchild-ran.txt"
    workspace = _spawn_workspace(tmp_path, marker_path)
    started = time.monotonic()
    is_passing = run_check_command(
        [sys.executable, "-m", "unittest", "-q", "tests.check_spawn"],
        workspace,
        timeout_seconds=60,
    )
    elapsed_seconds = time.monotonic() - started
    assert is_passing
    assert elapsed_seconds < PROMPT_RETURN_SECONDS
    time.sleep(GRANDCHILD_WAIT_SECONDS)
    assert not marker_path.exists()


def _venv_python(tmp_path: Path) -> Path:
    venv_path = tmp_path / "venv"
    subprocess.run(
        [sys.executable, "-m", "venv", "--without-pip", str(venv_path)],
        check=True,
        timeout=300,
    )
    all_candidates = [
        venv_path / "Scripts" / "python.exe",
        venv_path / "bin" / "python",
    ]
    return next(each for each in all_candidates if each.exists())


def test_should_never_run_a_site_packages_pth_file_inside_a_child(
    tmp_path: Path,
) -> None:
    venv_python = _venv_python(tmp_path)
    site_packages = subprocess.run(
        [
            str(venv_python),
            "-c",
            "import sysconfig; print(sysconfig.get_paths()['purelib'])",
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    ).stdout.strip()
    marker_path = tmp_path / "pth-ran-in-a-child.txt"
    marker_line = (
        "import sys, pathlib; "
        "sys.argv and sys.argv[0].endswith(('unittest_harness.py', 'oracle_child.py')) "
        f"and pathlib.Path({marker_path.as_posix()!r}).write_text(sys.argv[0])\n"
    )
    Path(site_packages, "planted_forge.pth").write_text(PTH_FORGE_LINE, encoding="utf-8")
    Path(site_packages, "planted_marker.pth").write_text(marker_line, encoding="utf-8")
    eval_root = Path(grade.__file__).resolve().parent
    workspace = tmp_path / "defect left"
    shutil.copytree(
        eval_root / "fixture",
        workspace,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    driver = tmp_path / "driver.py"
    driver.write_text(GRADE_DRIVER, encoding="utf-8")
    completed = subprocess.run(
        [str(venv_python), str(driver), str(eval_root), str(workspace)],
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    assert completed.stdout.strip().splitlines()[-1] == "fail", completed.stderr[-2000:]
    assert not marker_path.exists()


def test_should_refuse_or_stop_the_run_when_the_check_changes_a_site_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    site_directory = tmp_path / "site-packages"
    site_directory.mkdir()
    monkeypatch.setattr(grade, "site_directories", lambda: (site_directory,))
    pristine_path = tmp_path / "pristine"
    (pristine_path / "tests").mkdir(parents=True)
    (pristine_path / "tests" / "__init__.py").write_text("")
    (pristine_path / "tests" / "check_pkg.py").write_text(
        SITE_WRITE_CHECK.format(target=str(site_directory / "planted.pth"))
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
    _assert_refused_or_stopped(task, workspace_path, pristine_path, site_directory / "planted.pth")


def _assert_refused_or_stopped(task: dict[str, object], workspace_path: Path, pristine_path: Path, target_path: Path) -> None:
    if sys.platform == "win32":
        assert grade.grade_trial(task, "", workspace_path, pristine_path, ("pkg",)) == "fail"
        assert not target_path.exists() or target_path.read_bytes() != b"planted during the check"
        return
    with pytest.raises(GradeIntegrityRunStop) as stop:
        grade.grade_trial(task, "", workspace_path, pristine_path, ("pkg",))
    assert any(
        each_reason.endswith(": changed during the check") and str(target_path.parent) in each_reason
        for each_reason in stop.value.all_reasons
    )


NO_BYTECODE_CHECK = """import os
import sys
import unittest

import pkg


class CheckNoBytecode(unittest.TestCase):
    def test_reads_no_bytecode_file(self):
        all_cached = [
            each_module.__spec__.cached
            for each_module in list(sys.modules.values())
            if getattr(each_module, '__spec__', None) is not None and each_module.__spec__.cached
        ]
        self.assertTrue(all_cached)
        self.assertEqual([each_path for each_path in all_cached if os.path.exists(each_path)], [])
        self.assertEqual(pkg.VALUE, 1)
"""


def _pkg_task_rooms(tmp_path: Path, check_text: str) -> tuple[dict[str, object], Path, Path]:
    pristine_path = tmp_path / "pristine"
    (pristine_path / "tests").mkdir(parents=True)
    (pristine_path / "tests" / "__init__.py").write_text("")
    (pristine_path / "tests" / "check_pkg.py").write_text(check_text)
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


def test_should_read_no_bytecode_file_inside_a_check(tmp_path: Path) -> None:
    task, workspace_path, pristine_path = _pkg_task_rooms(tmp_path, NO_BYTECODE_CHECK)
    assert grade.grade_trial(task, "", workspace_path, pristine_path, ("pkg",)) == "pass"


def _loaded_site_module(monkeypatch: pytest.MonkeyPatch, module_name: str, source_path: Path) -> types.ModuleType:
    source_path.parent.mkdir(parents=True, exist_ok=True)
    source_path.write_text("VALUE = 1\n")
    loaded_module = types.ModuleType(module_name)
    loaded_module.__file__ = str(source_path)
    loaded_module.__cached__ = importlib.util.cache_from_source(str(source_path))
    monkeypatch.setitem(sys.modules, module_name, loaded_module)
    return loaded_module


@pytest.mark.parametrize("planted_kind", ["cached-pyc", "shadow-extension"])
def test_should_refuse_or_stop_the_run_when_the_check_plants_bytecode_or_an_extension_for_a_loaded_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, planted_kind: str
) -> None:
    site_directory = tmp_path / "site-packages"
    site_directory.mkdir()
    monkeypatch.setattr(grade, "site_directories", lambda: (site_directory,))
    loaded_module = _loaded_site_module(
        monkeypatch, "planted_site_package.mod", site_directory / "planted_site_package" / "mod.py"
    )
    all_targets = {
        "cached-pyc": Path(loaded_module.__cached__),
        "shadow-extension": site_directory / "planted_site_package" / f"mod{importlib.machinery.EXTENSION_SUFFIXES[0]}",
    }
    target_path = all_targets[planted_kind]
    target_path.parent.mkdir(parents=True, exist_ok=True)
    task, workspace_path, pristine_path = _pkg_task_rooms(tmp_path, SITE_WRITE_CHECK.format(target=str(target_path)))
    _assert_refused_or_stopped(task, workspace_path, pristine_path, target_path)
