"""Tests for the shared environment isolation fixtures in tests/conftest.py."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

_STRIPPED_SESSION_VARIABLES = (
    "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_CODE_REMOTE",
    "CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE",
)

_STRIPPED_GIT_VARIABLES = (
    "GIT_CONFIG_PARAMETERS",
    "GIT_CONFIG_COUNT",
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
)


def test_live_session_variables_are_stripped() -> None:
    for each_variable in _STRIPPED_SESSION_VARIABLES:
        assert each_variable not in os.environ


def test_host_git_variables_are_isolated() -> None:
    for each_variable in _STRIPPED_GIT_VARIABLES:
        assert each_variable not in os.environ
    assert os.environ.get("GIT_CONFIG_NOSYSTEM") == "1"
    global_config_value = os.environ.get("GIT_CONFIG_GLOBAL")
    assert global_config_value
    global_config_path = Path(global_config_value)
    assert global_config_path.is_file()
    assert global_config_path.read_text(encoding="utf-8") == ""


def test_subprocesses_inherit_isolated_environment() -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import os; "
                "keys = ('CLAUDE_CODE_SESSION_ID', 'GIT_DIR', 'GIT_CONFIG_PARAMETERS'); "
                "assert all(k not in os.environ for k in keys); "
                "assert os.environ.get('GIT_CONFIG_NOSYSTEM') == '1'; "
                "print(os.environ.get('GIT_CONFIG_GLOBAL', ''))"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert completed.stdout.strip() == os.environ["GIT_CONFIG_GLOBAL"]

    git_executable = shutil.which("git") or "git"
    git_config = subprocess.run(
        [git_executable, "config", "--list", "--global"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert git_config.stdout.strip() == ""
