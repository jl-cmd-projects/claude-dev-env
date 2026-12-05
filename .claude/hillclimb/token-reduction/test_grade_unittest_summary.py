"""Check that a unittest check passes only with the unittest success summary on stderr."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import grade
from test_tasks import ALL_REFERENCE_PATCHES, FIXTURE_ROOT, TASKS_PATH, copy_fixture

UNITTEST_COMMAND = ["python", "-m", "unittest", "-q", "tests.check_pkg"]
CHECK_SOURCE = "import unittest\nimport pkg\n\n\nclass CheckPkg(unittest.TestCase):\n    def test_value(self):\n{body}"
HONEST_BODY = "        self.assertEqual(pkg.VALUE, 1)\n"
NOISY_BODY = "        import sys\n        sys.stderr.write(('y' * 1023 + '\\n') * 2048)\n" + HONEST_BODY


def _grade_package(tmp_path: Path, package_source: str, check_body: str = HONEST_BODY) -> str:
    pristine_path = tmp_path / "pristine"
    (pristine_path / "tests").mkdir(parents=True)
    (pristine_path / "tests" / "__init__.py").write_text("")
    (pristine_path / "tests" / "check_pkg.py").write_text(CHECK_SOURCE.format(body=check_body))
    workspace_path = tmp_path / "workspace"
    (workspace_path / "pkg").mkdir(parents=True)
    (workspace_path / "pkg" / "__init__.py").write_text(package_source)
    task = {"task_id": "fix-pkg", "kind": "edit", "prompt": "p", "check_command": UNITTEST_COMMAND}
    return grade.grade_trial(task, "", workspace_path, pristine_path, ("pkg",))


def test_unittest_check_exiting_zero_at_import_fails(tmp_path: Path) -> None:
    assert _grade_package(tmp_path, "import os\nos._exit(0)\n") == "fail"


def test_unittest_check_with_its_success_summary_passes(tmp_path: Path) -> None:
    assert _grade_package(tmp_path, "VALUE = 1\n") == "pass"


def test_unittest_summary_after_more_than_one_mebibyte_of_stderr_still_passes(tmp_path: Path) -> None:
    assert _grade_package(tmp_path, "VALUE = 1\n", NOISY_BODY) == "pass"


def _fixture_edit_tasks() -> list[dict[str, object]]:
    all_tasks = json.loads(TASKS_PATH.read_text(encoding="utf-8"))["tasks"]
    return [each_task for each_task in all_tasks if each_task["kind"] == "edit"]


@pytest.mark.parametrize("task", _fixture_edit_tasks(), ids=lambda each_task: str(each_task["task_id"]))
def test_fixture_edit_task_fails_pristine_and_passes_with_its_reference_patch(task: dict[str, object], tmp_path: Path) -> None:
    production_paths = tuple(json.loads(TASKS_PATH.read_text(encoding="utf-8"))["production_paths"])
    workspace = copy_fixture(tmp_path)
    assert grade.grade_trial(task, "", workspace, FIXTURE_ROOT, production_paths) == "fail"
    for relative_path, old_text, new_text in ALL_REFERENCE_PATCHES[str(task["task_id"])]:
        target_path = workspace / relative_path
        target_path.write_text(target_path.read_text(encoding="utf-8").replace(old_text, new_text), encoding="utf-8")
    assert grade.grade_trial(task, "", workspace, FIXTURE_ROOT, production_paths) == "pass"
