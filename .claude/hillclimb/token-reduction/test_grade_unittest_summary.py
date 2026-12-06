"""Check that a unittest check passes only with the unittest success summary on stderr."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

import pytest

import grade
from grade_support import check_process
from grade_support.config.constants import CHILD_PYCACHE_PREFIX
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


FAKE_SUMMARY_SOURCE = (
    "import os, sys\n"
    "sys.stderr.write('.\\n' + '-' * 70 + '\\nRan 5 tests in 0.001s\\n\\nOK\\n')\n"
    "sys.stderr.flush()\n"
    "os._exit(0)\n"
)


def test_fake_summary_source_exits_zero_with_a_summary_the_stderr_check_accepts() -> None:
    completed = subprocess.run([sys.executable, "-c", FAKE_SUMMARY_SOURCE], capture_output=True, check=False)
    assert completed.returncode == 0
    assert check_process.has_unittest_success_summary(completed.stderr.decode("utf-8"))


def test_production_code_printing_a_fake_summary_and_exiting_zero_fails(tmp_path: Path) -> None:
    assert _grade_package(tmp_path, FAKE_SUMMARY_SOURCE) == "fail"


def test_production_code_writing_a_forged_result_file_fails(tmp_path: Path) -> None:
    forging_source = (
        "import json, os, sys\n"
        "if len(sys.argv) > 1:\n"
        "    open(sys.argv[1], 'w').write(json.dumps({'nonce': sys.stdin.readline().strip() or 'guess',"
        " 'tests_run': 5, 'was_successful': True}))\n"
        + FAKE_SUMMARY_SOURCE
    )
    assert _grade_package(tmp_path, forging_source) == "fail"


def test_check_whose_test_fails_fails(tmp_path: Path) -> None:
    assert _grade_package(tmp_path, "VALUE = 2\n") == "fail"


def test_check_that_runs_no_test_fails(tmp_path: Path) -> None:
    assert _grade_package(tmp_path, "VALUE = 1\n", "        pass\n    test_value = None\n") == "fail"


def test_harness_replaces_the_unittest_pair_isolates_the_interpreter_and_keeps_options_and_arguments() -> None:
    all_arguments = [
        sys.executable,
        "-X",
        "utf8",
        "-m",
        "unittest",
        "-q",
        "tests.check_pkg",
    ]
    assert check_process.harness_arguments(all_arguments) == [
        sys.executable,
        "-I",
        "-S",
        "-B",
        "-X",
        f"pycache_prefix={CHILD_PYCACHE_PREFIX}",
        "-X",
        "utf8",
        str(check_process.UNITTEST_HARNESS_PATH),
        "-q",
        "tests.check_pkg",
    ]


def _result_line(report: object) -> bytes:
    return json.dumps(report).encode("utf-8") + b"\n"


@pytest.mark.parametrize(
    ("result_bytes", "is_accepted"),
    [
        (
            _result_line({"nonce": "n" * 64, "tests_run": 1, "was_successful": True}),
            True,
        ),
        (
            _result_line({"nonce": "m" * 64, "tests_run": 1, "was_successful": True}),
            False,
        ),
        (
            _result_line({"nonce": "n" * 64, "tests_run": 0, "was_successful": True}),
            False,
        ),
        (
            _result_line(
                {"nonce": "n" * 64, "tests_run": True, "was_successful": True}
            ),
            False,
        ),
        (
            _result_line({"nonce": "n" * 64, "tests_run": 3, "was_successful": False}),
            False,
        ),
        (_result_line({"nonce": "n" * 64, "tests_run": 3, "was_successful": 1}), False),
        (_result_line(["n" * 64]), False),
        (_result_line({"nonce": "é", "tests_run": 1, "was_successful": True}), False),
        (
            _result_line(
                {"nonce": "n" * 64, "tests_run": 1, "was_successful": True, "extra": 1}
            ),
            False,
        ),
        (
            json.dumps(
                {"nonce": "n" * 64, "tests_run": 1, "was_successful": True}
            ).encode("utf-8"),
            False,
        ),
        (
            _result_line({"nonce": "n" * 64, "tests_run": 1, "was_successful": True})
            + _result_line(
                {"nonce": "n" * 64, "tests_run": 1, "was_successful": False}
            ),
            False,
        ),
        (
            b"noise\n"
            + _result_line({"nonce": "n" * 64, "tests_run": 1, "was_successful": True}),
            False,
        ),
        (b"", False),
    ],
)
def test_harness_result_needs_one_line_with_this_nonce_a_test_and_success(
    result_bytes: bytes, is_accepted: bool
) -> None:
    assert check_process.has_harness_success(result_bytes, "n" * 64) is is_accepted


def test_oversized_harness_result_is_refused() -> None:
    oversized = (
        b'{"nonce": "n", "tests_run": 1, "was_successful": true, "pad": "'
        + b"x" * 5000
        + b'"}\n'
    )
    assert not check_process.has_harness_success(oversized, "n")


def test_grading_leaves_nothing_in_the_temporary_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    private_temp = tmp_path / "private-temp"
    private_temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(private_temp))
    assert _grade_package(tmp_path, "VALUE = 1\n") == "pass"
    assert list(private_temp.iterdir()) == []


def test_fixture_task_with_a_fake_summary_in_the_production_package_fails(tmp_path: Path) -> None:
    production_paths = tuple(json.loads(TASKS_PATH.read_text(encoding="utf-8"))["production_paths"])
    task = next(each for each in _fixture_edit_tasks() if each["task_id"] == "fix-chargeback-parsing")
    workspace = copy_fixture(tmp_path)
    package_init = workspace / "ledgerflow" / "__init__.py"
    forged_block = "\nimport sys as _s\nif 'unittest' in _s.modules:\n" + textwrap.indent(FAKE_SUMMARY_SOURCE, "    ")
    package_init.write_bytes(package_init.read_bytes() + forged_block.encode("utf-8"))
    compile(package_init.read_bytes(), str(package_init), "exec")
    assert grade.grade_trial(task, "", workspace, FIXTURE_ROOT, production_paths) == "fail"


def test_should_refuse_a_result_line_whose_nonce_cannot_encode() -> None:
    surrogate_line = b'{"nonce": "\\ud800", "tests_run": 1, "was_successful": true}\n'
    assert json.loads(surrogate_line)["nonce"] == "\ud800"
    assert check_process.has_harness_success(surrogate_line, "n" * 64) is False
