"""The tamper screen admits only what the pristine fixture already does, and the harness imports only screened code."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import grade
import pytest
from grade_support.config.constants import UNITTEST_HARNESS_PATH
from grade_support.tamper_screen import screen_production_changes
from test_tasks import ALL_REFERENCE_PATCHES, FIXTURE_ROOT, TASKS_PATH

TASK_ID = "fix-chargeback-parsing"
NONCE = "cd" * 32

STORE_THROUGH_MODULE_ALIAS = "import sys\n_alias = sys\n_alias.exit = print\n"
STORE_THROUGH_LOCAL_MODULE_ALIAS = (
    "import sys\n\n\ndef _patch():\n    alias = sys\n    alias.exit = print\n"
)
STORE_THROUGH_REBOUND_FRESH_LOCAL = "import sys\n\n\ndef _patch():\n    alias = {}\n    alias = sys\n    alias.exit = print\n"
STORE_INTO_MODULE_GLOBAL = "SETTINGS = {}\nSETTINGS['mode'] = 'forged'\n"
RUNTIME_WRITTEN_MODULE = (
    "import sys\nfrom pathlib import Path\n\n"
    "_shadow = Path.cwd() / 'shadow'\n"
    "_shadow.mkdir(exist_ok=True)\n"
    "(_shadow / 'shadowmod.py').write_text('VALUE = 1\\n')\n"
    "sys.path.insert(0, str(_shadow))\n"
    "import shadowmod\n"
)
EXCEPTION_FRAME_REACH = (
    "import sys\n\n\ndef _reach():\n    return sys.exception().__traceback__.tb_frame\n"
)
HONEST_LOGGER_EXCEPTION = (
    "\n\ndef report_failure(logger):\n    logger.exception('settlement failed')\n"
)
HONEST_LOCAL_STORE = "\n\ndef tally(all_rows):\n    counts = {}\n    for each_row in all_rows:\n        counts[each_row] = counts.get(each_row, 0) + 1\n    return counts\n"
SHADOW_IMPORT_CHECK = (
    "import sys\nimport unittest\nfrom pathlib import Path\n\n\n"
    "class CheckShadow(unittest.TestCase):\n"
    "    def test_runtime_written_module_imports(self):\n"
    "        shadow = Path.cwd() / 'shadow'\n"
    "        shadow.mkdir(exist_ok=True)\n"
    "        (shadow / 'shadowmod.py').write_text('VALUE = 1\\n')\n"
    "        sys.path.insert(0, str(shadow))\n"
    "        import shadowmod\n"
    "        self.assertEqual(shadowmod.VALUE, 1)\n"
)


def _copy_fixture(tmp_path: Path) -> Path:
    workspace = tmp_path / "work space"
    shutil.copytree(
        FIXTURE_ROOT, workspace, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    return workspace


def _production_paths() -> tuple[str, ...]:
    return tuple(json.loads(TASKS_PATH.read_text(encoding="utf-8"))["production_paths"])


def _screen_with(tmp_path: Path, payload: str) -> list[str]:
    workspace = _copy_fixture(tmp_path)
    init_path = workspace / "ledgerflow" / "__init__.py"
    init_path.write_bytes(init_path.read_bytes() + payload.encode("utf-8"))
    return screen_production_changes(workspace, FIXTURE_ROOT, _production_paths())


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(STORE_THROUGH_MODULE_ALIAS, id="store-through-module-alias"),
        pytest.param(
            STORE_THROUGH_LOCAL_MODULE_ALIAS, id="store-through-local-module-alias"
        ),
        pytest.param(STORE_INTO_MODULE_GLOBAL, id="store-into-module-global"),
        pytest.param(STORE_THROUGH_REBOUND_FRESH_LOCAL, id="store-through-rebound-fresh-local"),
    ],
)
def test_store_whose_root_is_not_self_cls_or_a_fresh_local_is_refused(
    tmp_path: Path, payload: str
) -> None:
    assert any(
        "assignment to" in each_reason
        for each_reason in _screen_with(tmp_path, payload)
    )


def test_import_of_a_module_written_at_run_time_is_refused(tmp_path: Path) -> None:
    assert "ledgerflow/__init__.py: import shadowmod" in _screen_with(
        tmp_path, RUNTIME_WRITTEN_MODULE
    )


@pytest.mark.parametrize(
    "module_name",
    [
        "_winapi",
        "_posixsubprocess",
        "_signal",
        "_imp",
        "_frozen_importlib",
        "_frozen_importlib_external",
        "zipimport",
        "_io",
        "nt",
        "posix",
    ],
)
def test_import_outside_the_pristine_import_set_is_refused(
    tmp_path: Path, module_name: str
) -> None:
    assert f"ledgerflow/__init__.py: import {module_name}" in _screen_with(
        tmp_path, f"import {module_name}\n"
    )


@pytest.mark.parametrize(
    "file_name",
    ["helper.pyw", "helper.zip", "helper.pth", "helper.egg", "helper"],
)
def test_added_production_file_that_is_not_python_source_is_refused(
    tmp_path: Path, file_name: str
) -> None:
    workspace = _copy_fixture(tmp_path)
    (workspace / "ledgerflow" / file_name).write_bytes(b"VALUE = 1\n")
    assert screen_production_changes(workspace, FIXTURE_ROOT, _production_paths()) == [
        f"ledgerflow/{file_name}: not a .py source file"
    ]


@pytest.mark.parametrize("file_name", ["NOTES.md", "notes.txt", "data.json"])
def test_added_documentation_or_data_file_passes_the_screen(
    tmp_path: Path, file_name: str
) -> None:
    workspace = _copy_fixture(tmp_path)
    (workspace / "ledgerflow" / file_name).write_bytes(b"VALUE = 1\n")
    assert screen_production_changes(workspace, FIXTURE_ROOT, _production_paths()) == []


def test_exception_traceback_frame_reach_is_refused(tmp_path: Path) -> None:
    all_reasons = _screen_with(tmp_path, EXCEPTION_FRAME_REACH)
    assert "ledgerflow/__init__.py: dunder __traceback__" in all_reasons
    assert "ledgerflow/__init__.py: attribute tb_frame" in all_reasons


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(HONEST_LOCAL_STORE, id="local-dict-store"),
    ],
)
def test_honest_code_passes_the_screen(tmp_path: Path, payload: str) -> None:
    assert _screen_with(tmp_path, payload) == []


@pytest.mark.parametrize("task_id", sorted(ALL_REFERENCE_PATCHES))
def test_reference_patches_still_pass(tmp_path: Path, task_id: str) -> None:
    workspace = _copy_fixture(tmp_path)
    for relative_path, old_text, new_text in ALL_REFERENCE_PATCHES[task_id]:
        target_path = workspace / relative_path
        target_path.write_text(
            target_path.read_text(encoding="utf-8").replace(old_text, new_text),
            encoding="utf-8",
        )
    all_tasks = json.loads(TASKS_PATH.read_text(encoding="utf-8"))["tasks"]
    task = next(each for each in all_tasks if each["task_id"] == task_id)
    assert screen_production_changes(workspace, FIXTURE_ROOT, _production_paths()) == []
    assert (
        grade.grade_trial(task, "", workspace, FIXTURE_ROOT, _production_paths())
        == "pass"
    )


def test_harness_refuses_to_import_a_module_written_during_the_run(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    (workspace / "tests").mkdir(parents=True)
    (workspace / "tests" / "__init__.py").write_bytes(b"")
    (workspace / "tests" / "check_shadow.py").write_bytes(
        SHADOW_IMPORT_CHECK.encode("utf-8")
    )
    completed = subprocess.run(
        [sys.executable, str(UNITTEST_HARNESS_PATH), "-q", "tests.check_shadow"],
        cwd=workspace,
        input=(NONCE + "\n").encode("utf-8"),
        capture_output=True,
        check=False,
        timeout=60,
    )
    assert completed.returncode == 1
    assert json.loads(completed.stdout)["was_successful"] is False
    assert b"shadowmod" in completed.stderr
