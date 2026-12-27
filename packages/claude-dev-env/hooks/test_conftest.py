"""Tests for the shared fixtures in hooks/conftest.py."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest

from hooks_constants.harness_scratchpad_constants import (
    CLAUDE_SESSION_ID_ENVIRONMENT_VARIABLE_NAME,
)
from hooks_constants.cloud_session_constants import CLOUD_SESSION_ENV_VAR


def test_live_session_id_is_absent_inside_each_test() -> None:
    assert CLAUDE_SESSION_ID_ENVIRONMENT_VARIABLE_NAME not in os.environ


def test_cloud_session_marker_is_absent_inside_each_test() -> None:
    assert CLOUD_SESSION_ENV_VAR not in os.environ


def test_hook_subprocess_inherits_no_live_session_id() -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            f"import os; print(os.environ.get('{CLAUDE_SESSION_ID_ENVIRONMENT_VARIABLE_NAME}', ''))",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert completed.stdout.strip() == ""


def test_host_git_config_is_isolated_inside_each_test() -> None:
    assert os.environ.get("GIT_CONFIG_NOSYSTEM") == "1"
    global_config_path = os.environ.get("GIT_CONFIG_GLOBAL", "")
    assert global_config_path != ""
    assert "GIT_CONFIG_PARAMETERS" not in os.environ
    assert "GIT_CONFIG_COUNT" not in os.environ


def test_setting_home_with_monkeypatch_updates_path_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    assert Path.home() == tmp_path


@pytest.mark.parametrize("userprofile_first", [False, True])
def test_explicit_userprofile_overrides_mirrored_home_on_windows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, userprofile_first: bool
) -> None:
    if sys.platform != "win32":
        pytest.skip("USERPROFILE governs Path.home() only on Windows")
    pairs = [("HOME", tmp_path / "first"), ("USERPROFILE", tmp_path / "second")]
    for each_name, each_path in (reversed(pairs) if userprofile_first else pairs):
        monkeypatch.setenv(each_name, str(each_path))
    assert Path.home() == tmp_path / "second"
