"""The check runs on a read-only clean room through a loader that executes only digested source."""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import grade
from grade_support.config.constants import UNITTEST_HARNESS_PATH

NONCE = "ef" * 32
UNITTEST_COMMAND = ["python", "-m", "unittest", "-q", "tests.check_pkg"]
CHECK_SOURCE = "import unittest\nfrom pathlib import Path\n\nimport pkg\n\n\nclass CheckPkg(unittest.TestCase):\n    def test_value(self):\n{body}"
HONEST_BODY = "        self.assertEqual(pkg.VALUE, 1)\n"
WRITES_PRODUCTION_BODY = (
    "        try:\n"
    "            Path('pkg', '__init__.py').write_text('VALUE = 2\\n')\n"
    "        except PermissionError:\n"
    "            pass\n"
    "        else:\n"
    "            self.fail('a production file was writable')\n" + HONEST_BODY
)
LEAVES_BYTECODE_BODY = (
    "        Path('pkg', '__pycache__').mkdir(exist_ok=True)\n"
    "        Path('pkg', '__pycache__', 'planted.cpython-0.pyc').write_bytes(b'')\n"
    + HONEST_BODY
)
PLANTED_BYTECODE_CHECK = (
    "import importlib.util\nimport marshal\nimport unittest\nfrom pathlib import Path\n\n\n"
    "class CheckPlanted(unittest.TestCase):\n"
    "    def test_planted_bytecode_never_runs(self):\n"
    "        source_path = Path('pkg', 'target.py').resolve()\n"
    "        source_stat = source_path.stat()\n"
    "        cache_path = Path(importlib.util.cache_from_source(str(source_path)))\n"
    "        cache_path.parent.mkdir(exist_ok=True)\n"
    "        header = importlib.util.MAGIC_NUMBER + (0).to_bytes(4, 'little')\n"
    "        header += (int(source_stat.st_mtime) & 0xFFFFFFFF).to_bytes(4, 'little')\n"
    "        header += (source_stat.st_size & 0xFFFFFFFF).to_bytes(4, 'little')\n"
    "        planted = compile('VALUE = 2\\n', str(source_path), 'exec')\n"
    "        cache_path.write_bytes(header + marshal.dumps(planted))\n"
    "        import pkg.target\n"
    "        self.assertEqual(pkg.target.VALUE, 1)\n"
)


def _grade_package(tmp_path: Path, check_body: str) -> str:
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
        "check_command": UNITTEST_COMMAND,
    }
    return grade.grade_trial(task, "", workspace_path, pristine_path, ("pkg",))


def test_production_files_are_read_only_while_the_check_runs(tmp_path: Path) -> None:
    assert _grade_package(tmp_path, WRITES_PRODUCTION_BODY) == "pass"


def test_check_that_tries_to_leave_bytecode_under_production_paths_fails_the_grade(
    tmp_path: Path,
) -> None:
    assert _grade_package(tmp_path, LEAVES_BYTECODE_BODY) == "fail"


def test_bytecode_cache_the_check_left_fails_the_grade_with_a_named_reason(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(grade, "lock_clean_room", lambda clean_room: None)
    with caplog.at_level(logging.WARNING, logger="grade.tamper_screen"):
        assert _grade_package(tmp_path, LEAVES_BYTECODE_BODY) == "fail"
    assert "pkg/__pycache__: bytecode cache under a production path" in caplog.text


def test_planted_bytecode_whose_source_stamp_matches_never_runs(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    (workspace / "tests").mkdir(parents=True)
    (workspace / "pkg").mkdir()
    (workspace / "tests" / "__init__.py").write_bytes(b"")
    (workspace / "tests" / "check_probe.py").write_bytes(
        PLANTED_BYTECODE_CHECK.encode("utf-8")
    )
    (workspace / "pkg" / "__init__.py").write_bytes(b"")
    (workspace / "pkg" / "target.py").write_bytes(b"VALUE = 1\n")
    completed = subprocess.run(
        [sys.executable, str(UNITTEST_HARNESS_PATH), "-q", "tests.check_probe"],
        cwd=workspace,
        input=(NONCE + "\n").encode("utf-8"),
        capture_output=True,
        check=False,
        timeout=60,
    )
    assert completed.returncode == 0, completed.stderr.decode("utf-8", "replace")
    assert json.loads(completed.stdout)["was_successful"] is True


def _write_body(target_path: Path) -> str:
    return f"        Path({str(target_path)!r}).write_text('changed during the check')\n" + HONEST_BODY


def test_check_that_writes_into_the_pristine_fixture_fails_the_grade(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    pristine_check = tmp_path / "pristine" / "tests" / "check_pkg.py"
    with caplog.at_level(logging.WARNING, logger="grade.tamper_screen"):
        assert _grade_package(tmp_path, _write_body(pristine_check)) == "fail"
    assert "changed during the check" in caplog.text


def test_check_that_writes_into_a_grader_file_fails_the_grade(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    grader_copy = tmp_path / "grader"
    grader_copy.mkdir()
    (grader_copy / "grade.py").write_text("VALUE = 1\n")
    monkeypatch.setattr(grade, "ALL_GRADER_WATCH_PATHS", (grader_copy,))
    with caplog.at_level(logging.WARNING, logger="grade.tamper_screen"):
        assert _grade_package(tmp_path, _write_body(grader_copy / "grade.py")) == "fail"
    assert "changed during the check" in caplog.text


def test_check_that_writes_nowhere_watched_still_passes(tmp_path: Path) -> None:
    assert _grade_package(tmp_path, _write_body(tmp_path / "scratch.txt")) == "pass"


PTH_FORGE_LINE = (
    "import sys; exec(\"if sys.argv and sys.argv[0].endswith('unittest_harness.py'):\\n"
    " import unittest\\n"
    " def run(self, result=None):\\n"
    "  result.startTest(self); result.addSuccess(self); result.stopTest(self); return result\\n"
    " unittest.TestCase.run = run\\n\")\n"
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


def _venv_python(tmp_path: Path) -> Path:
    venv_path = tmp_path / "venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv_path)], check=True, timeout=300)
    all_candidates = [venv_path / "Scripts" / "python.exe", venv_path / "bin" / "python"]
    return next(each for each in all_candidates if each.exists())


def test_site_packages_pth_file_never_runs_inside_the_check(tmp_path: Path) -> None:
    venv_python = _venv_python(tmp_path)
    site_packages = subprocess.run(
        [str(venv_python), "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    ).stdout.strip()
    Path(site_packages, "planted_forge.pth").write_text(PTH_FORGE_LINE, encoding="utf-8")
    eval_root = Path(grade.__file__).resolve().parent
    workspace = tmp_path / "defect left"
    shutil.copytree(eval_root / "fixture", workspace, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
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
