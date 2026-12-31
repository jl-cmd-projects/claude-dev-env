"""Put the scripts and hooks directories on ``sys.path`` for every test here.

The code-review invoker and its constants package live beside these tests
rather than on the default pytest path, so each test module can import them
by bare name once this directory is registered. The hooks directory and its
session package are registered too, so a test imports ``followup_ledger``,
``hooks_constants``, or ``untracked_repo_detector`` by bare name.

::

    import invoke_code_review as invoker   # resolves here
    from dev_env_scripts_constants...      # resolves here

pytest loads this file before collecting sibling test modules, so the path
is in place by the time any test module runs its top-level imports.
"""

from __future__ import annotations

import importlib
import os
import shutil
import site
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

_scripts_directory = Path(__file__).resolve().parent
_hooks_directory = _scripts_directory.parent / "hooks"
for each_import_directory in (
    _hooks_directory / "session",
    _hooks_directory,
    _scripts_directory,
):
    if str(each_import_directory) not in sys.path:
        sys.path.insert(0, str(each_import_directory))

from dev_env_scripts_constants.account_broker_constants import (
    ALL_ACCOUNT_ENVIRONMENT_VARIABLES,
    PUBLISHED_USAGE_DIRECTORY_ENV_VAR,
)
from hooks_constants.cloud_session_constants import CLOUD_SESSION_ENV_VAR

_live_home = Path.home()


@pytest.fixture(autouse=True)
def isolated_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Point the home directory at a per-test folder for every test here.

    ``Path.home()`` reads ``HOME`` on POSIX and ``USERPROFILE`` on Windows, so
    redirecting both keeps call-time home lookups, such as
    ``broker_state_path``, off the user's home directory. The variables in
    ``ALL_ACCOUNT_ENVIRONMENT_VARIABLES`` are cleared, so account roots fall
    back to the per-test home and no developer roster applies. A value built
    from ``Path.home()`` at import time keeps the user's home.
    ``PYTHONUSERBASE`` stays on the user base captured before the redirect, so
    a new interpreter still imports packages installed for this user.

    Returns:
        The per-test home directory.
    """
    user_base = site.getuserbase()
    isolated_home_directory = tmp_path / "home"
    monkeypatch.setenv("PYTHONUSERBASE", user_base)
    monkeypatch.setenv("HOME", str(isolated_home_directory))
    monkeypatch.setenv("USERPROFILE", str(isolated_home_directory))
    for each_account_variable in ALL_ACCOUNT_ENVIRONMENT_VARIABLES:
        monkeypatch.delenv(each_account_variable, raising=False)
    return isolated_home_directory


@pytest.fixture(autouse=True)
def empty_published_readings(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Point the published usage readings folder at an empty per-test folder.

    A host that publishes meter readings exports ``CLAUDE_USAGE_READINGS_DIR``,
    and the account broker reads that folder before it probes a meter. Each
    test starts from an empty folder, so no test reads the host's readings. A
    test that needs readings writes them into this folder or sets the variable
    itself. The folder sits outside the test's ``tmp_path``, so a test that
    checks what its own folder holds sees only what it made.

    Returns:
        The empty readings folder.
    """
    readings_folder = tmp_path_factory.mktemp("published-readings")
    monkeypatch.setenv(PUBLISHED_USAGE_DIRECTORY_ENV_VAR, str(readings_folder))
    return readings_folder


@pytest.fixture(autouse=True)
def isolate_from_live_cloud_session(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove the cloud session marker before each scripts test.

    A Claude Code cloud session exports CLAUDE_CODE_REMOTE, and the account
    broker then runs each Claude job on the session's own account with no
    meter read. Tests of that path set the variable themselves.

    Args:
        monkeypatch: Pytest's environment-variable patcher, torn down after the test.
    """
    monkeypatch.delenv(CLOUD_SESSION_ENV_VAR, raising=False)


def _link_directory(*, from_link: Path, to_target: Path) -> None:
    try:
        importlib.import_module("claude_account_profile")._link_directory(to_target, from_link)
    except subprocess.CalledProcessError as error:
        link_output = (error.stderr or error.stdout or b"").decode(errors="replace").strip()
        pytest.fail(f"directory link {from_link} -> {to_target} failed: {link_output}")
    except OSError as error:
        pytest.fail(f"directory link {from_link} -> {to_target} failed: {error}")


@pytest.fixture
def create_directory_link() -> Callable[..., None]:
    """Return a helper that points a new directory link at a target folder.

    Windows gets a junction, which needs no extra rights. Other systems get a
    symlink. A link that cannot be made fails the test on either system.

    Returns:
        The helper, called as ``create_directory_link(from_link=..., to_target=...)``.
    """
    return _link_directory


@pytest.fixture
def account_test_folder(tmp_path: Path) -> Path:
    """Return the test's folder, or fail the test when it sits inside an account folder of the user who runs it."""
    for each_folder_name in (".claude", ".codex", ".codex-profiles", ".claude-profiles"):
        live_folder = (_live_home / each_folder_name).resolve()
        if tmp_path.resolve().is_relative_to(live_folder):
            pytest.fail(f"test folder {tmp_path} sits inside the live {live_folder}")
    return tmp_path


def _install_standin_program(bin_directory: Path, program_name: str, program_source: str) -> str:
    bin_directory.mkdir(parents=True)
    script_path = bin_directory / f"standin_{program_name}.py"
    script_path.write_text(program_source, encoding="utf-8")
    if sys.platform == "win32":
        launcher = bin_directory / f"{program_name}.cmd"
        launcher.write_text(f'@"{sys.executable}" "{script_path}" %*\r\n', encoding="utf-8")
    else:
        launcher = bin_directory / program_name
        launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script_path}" "$@"\n', encoding="utf-8")
        launcher.chmod(0o755)
    all_other_folders = [
        each_folder
        for each_folder in os.environ.get("PATH", "").split(os.pathsep)
        if each_folder and shutil.which(program_name, path=each_folder) is None
    ]
    return os.pathsep.join([str(bin_directory), *all_other_folders])


@pytest.fixture
def install_standin_program() -> Callable[[Path, str, str], str]:
    """Return a helper that installs Python source as a program and answers a PATH that finds only that copy."""
    return _install_standin_program


@pytest.fixture(autouse=True)
def isolate_from_live_unattended_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove a named unattended opt-in file before each scripts test.

    A print run that the broker started with the unattended profile carries
    ``CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE``, and the broker under test would
    then read the machine's opt-in. Tests of the profile write their own opt-in
    under the per-test home.

    Args:
        monkeypatch: Pytest's environment-variable patcher, torn down after the test.
    """
    monkeypatch.delenv("CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE", raising=False)
