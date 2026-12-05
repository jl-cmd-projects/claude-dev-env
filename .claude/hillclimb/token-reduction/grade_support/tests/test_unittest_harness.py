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


def _run_harness(tmp_path: Path, check_source: str) -> tuple[int, dict[str, object] | None]:
    workspace = tmp_path / "workspace"
    (workspace / "tests").mkdir(parents=True)
    (workspace / "tests" / "__init__.py").write_bytes(b"")
    (workspace / "tests" / "check_probe.py").write_bytes(check_source.encode("utf-8"))
    report_path = tmp_path / "report.json"
    completed = subprocess.run(
        [sys.executable, str(UNITTEST_HARNESS_PATH), str(report_path), "-q", "tests.check_probe"],
        cwd=workspace,
        input=(NONCE + "\n").encode("utf-8"),
        capture_output=True,
        check=False,
        timeout=60,
    )
    report = json.loads(report_path.read_bytes()) if report_path.is_file() else None
    return completed.returncode, report


def test_harness_reports_the_nonce_after_a_passing_run_and_tests_see_an_empty_stdin(tmp_path: Path) -> None:
    exit_code, report = _run_harness(tmp_path, STDIN_PROBE_SOURCE)
    assert exit_code == 0
    assert report == {"nonce": NONCE, "tests_run": 1, "was_successful": True}


def test_harness_reports_a_failing_run_and_exits_one(tmp_path: Path) -> None:
    exit_code, report = _run_harness(tmp_path, FAILING_SOURCE)
    assert exit_code == 1
    assert report == {"nonce": NONCE, "tests_run": 1, "was_successful": False}


def test_harness_without_a_report_path_exits_two(tmp_path: Path) -> None:
    completed = subprocess.run([sys.executable, str(UNITTEST_HARNESS_PATH)], capture_output=True, check=False, timeout=60)
    assert completed.returncode == 2
