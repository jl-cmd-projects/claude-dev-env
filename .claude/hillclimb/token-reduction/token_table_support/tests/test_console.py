"""Check that command-line output survives a console code page without the character."""

from __future__ import annotations

import io
import os
import subprocess
import sys
from pathlib import Path

import pytest

from token_table_support.console import escape_unencodable_stdout

EVAL_ROOT = Path(__file__).resolve().parents[2]


def test_cp1252_stdout_escapes_a_character_outside_the_code_page(monkeypatch: pytest.MonkeyPatch) -> None:
    raw_output = io.BytesIO()
    windows_stdout = io.TextIOWrapper(raw_output, encoding="cp1252", newline="\n")
    monkeypatch.setattr(sys, "stdout", windows_stdout)
    escape_unencodable_stdout()
    sys.stdout.write("caf\u00e9 \u2713\n")
    sys.stdout.flush()
    assert raw_output.getvalue() == b"caf\xe9 \\u2713\n"


def test_stdout_without_reconfigure_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    plain_stdout = io.StringIO()
    monkeypatch.setattr(sys, "stdout", plain_stdout)
    escape_unencodable_stdout()
    assert sys.stdout is plain_stdout


@pytest.mark.parametrize(("module_name", "logger_name"), [("build_table", "build_table.table"), ("grade", "grade.outcome")])
def test_command_line_stdout_escapes_under_a_strict_cp1252_console(module_name: str, logger_name: str) -> None:
    probe = (
        f"import logging, {module_name}; {module_name}._configure_logging();"
        f"logging.getLogger({logger_name!r}).info('%s', 'caf\\u00e9 \\u2713')"
    )
    completed = subprocess.run(
        [sys.executable, "-c", probe],
        capture_output=True,
        cwd=EVAL_ROOT,
        env={**os.environ, "PYTHONIOENCODING": "cp1252:strict", "PYTHONUTF8": "0"},
        check=False,
    )
    assert completed.returncode == 0 and b"Logging error" not in completed.stderr, completed.stderr
    assert completed.stdout.startswith(b"caf\xe9 \\u2713")
