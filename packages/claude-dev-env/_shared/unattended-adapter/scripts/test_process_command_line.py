"""Tests for reading the argument words of a running process."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS_DIRECTORY = Path(__file__).resolve().parent
if str(SCRIPTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIRECTORY))

from process_command_line import cli_process_arguments


def test_cli_process_arguments_reads_a_live_child_command_line() -> None:
    if sys.platform not in ("win32", "linux"):
        pytest.skip("command lines are read on Windows and Linux only")
    child = subprocess.Popen(
        [sys.executable, "-c", "import sys; print(flush=True); sys.stdin.read()", "--print-marker-word"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    try:
        assert child.stdout is not None
        child.stdout.readline()
        all_arguments = cli_process_arguments(child.pid)
    finally:
        child.communicate(b"")

    assert all_arguments is not None
    assert all_arguments[-1] == "--print-marker-word"


def test_cli_process_arguments_gives_none_for_a_process_that_does_not_exist() -> None:
    assert cli_process_arguments(2**31 - 7) is None
