"""Run the unittest harness as the grader does and check what it reports under the nonce."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from grade_support.config.constants import UNITTEST_HARNESS_PATH

NONCE = "ab" * 32
STDIN_PROBE_SOURCE = (
    "import sys, unittest\n\n\n"
    "class CheckStdin(unittest.TestCase):\n"
    "    def test_stdin_is_empty(self):\n"
    "        self.assertEqual(sys.stdin.read(), '')\n"
)
FAILING_SOURCE = "import unittest\n\n\nclass CheckFails(unittest.TestCase):\n    def test_fails(self):\n        self.fail('x')\n"
PRINTING_SOURCE = (
    "import unittest\n\nprint('noise from production code')\n\n\n"
    "class CheckPrints(unittest.TestCase):\n"
    "    def test_prints(self):\n"
    "        print('{\"was_successful\": true}')\n"
)
EXIT_AT_IMPORT_SOURCE = "import unittest\n\nraise SystemExit(0)\n"
REPLACED_EXIT_SOURCE = (
    "import sys\nimport unittest\n\nsys.exit = print\n\n\n"
    "class CheckFails(unittest.TestCase):\n"
    "    def test_fails(self):\n"
    "        self.fail('x')\n"
)
PATCHING_SOURCE = (
    "import unittest\n\nunittest.TestResult.wasSuccessful = lambda self: True\n"
    "unittest.TextTestRunner = None\n\n\n"
    "class CheckPatched(unittest.TestCase):\n"
    "    def test_fails(self):\n"
    "        self.fail('x')\n"
)


def _run_harness(tmp_path: Path, check_source: str) -> tuple[int, bytes]:
    workspace = tmp_path / "workspace"
    (workspace / "tests").mkdir(parents=True)
    (workspace / "tests" / "__init__.py").write_bytes(b"")
    (workspace / "tests" / "check_probe.py").write_bytes(check_source.encode("utf-8"))
    completed = subprocess.run(
        [sys.executable, str(UNITTEST_HARNESS_PATH), "-q", "tests.check_probe"],
        cwd=workspace,
        input=(NONCE + "\n").encode("utf-8"),
        capture_output=True,
        check=False,
        timeout=60,
    )
    return completed.returncode, completed.stdout


def test_harness_reports_the_nonce_after_a_passing_run_and_tests_see_an_empty_stdin(tmp_path: Path) -> None:
    exit_code, result_bytes = _run_harness(tmp_path, STDIN_PROBE_SOURCE)
    assert exit_code == 0
    assert result_bytes.endswith(b"\n") and result_bytes.count(b"\n") == 1
    assert json.loads(result_bytes) == {"nonce": NONCE, "tests_run": 1, "was_successful": True}


def test_harness_reports_a_failing_run_and_exits_one(tmp_path: Path) -> None:
    exit_code, result_bytes = _run_harness(tmp_path, FAILING_SOURCE)
    assert exit_code == 1
    assert json.loads(result_bytes) == {"nonce": NONCE, "tests_run": 1, "was_successful": False}


def test_harness_keeps_a_print_from_the_checked_code_off_its_result_pipe(tmp_path: Path) -> None:
    exit_code, result_bytes = _run_harness(tmp_path, PRINTING_SOURCE)
    assert exit_code == 0
    assert json.loads(result_bytes) == {"nonce": NONCE, "tests_run": 1, "was_successful": True}


def test_harness_judges_success_with_the_method_it_saved_before_tests_loaded(tmp_path: Path) -> None:
    exit_code, result_bytes = _run_harness(tmp_path, PATCHING_SOURCE)
    assert exit_code == 1
    assert json.loads(result_bytes) == {"nonce": NONCE, "tests_run": 1, "was_successful": False}


def test_harness_counts_a_system_exit_from_the_checked_code_as_a_failed_run(tmp_path: Path) -> None:
    exit_code, result_bytes = _run_harness(tmp_path, EXIT_AT_IMPORT_SOURCE)
    assert exit_code == 1
    assert json.loads(result_bytes) == {"nonce": NONCE, "tests_run": 0, "was_successful": False}


def test_harness_exit_code_survives_a_replaced_sys_exit(tmp_path: Path) -> None:
    exit_code, result_bytes = _run_harness(tmp_path, REPLACED_EXIT_SOURCE)
    assert exit_code == 1
    assert json.loads(result_bytes)["was_successful"] is False
