"""Shared pytest fixtures for the hooks/ suite, visible under blocking/ and validators/."""

from __future__ import annotations

from collections.abc import Iterator
import importlib
import sys
from pathlib import Path

import pytest

_HOOKS_DIRECTORY = Path(__file__).resolve().parent
_BLOCKING_DIRECTORY = _HOOKS_DIRECTORY / "blocking"
for each_directory in (_HOOKS_DIRECTORY, _BLOCKING_DIRECTORY):
    if str(each_directory) not in sys.path:
        sys.path.insert(0, str(each_directory))

_is_ephemeral_script_path = importlib.import_module("code_rules_shared").is_ephemeral_script_path
_EPHEMERAL_EXEMPT_DISABLE_ENVIRONMENT_VARIABLE_NAME = importlib.import_module(
    "hooks_constants.code_rules_enforcer_constants"
).EPHEMERAL_EXEMPT_DISABLE_ENVIRONMENT_VARIABLE_NAME
_CLAUDE_SESSION_ID_ENVIRONMENT_VARIABLE_NAME = importlib.import_module(
    "hooks_constants.harness_scratchpad_constants"
).CLAUDE_SESSION_ID_ENVIRONMENT_VARIABLE_NAME

_CLOUD_SESSION_ENVIRONMENT_VARIABLE_NAME = importlib.import_module(
    "hooks_constants.cloud_session_constants"
).CLOUD_SESSION_ENV_VAR

_ROOT_ANCHORED_PROBE_PATH = "/tmp/scratch.py"


@pytest.fixture(autouse=True)
def isolate_from_live_session_scratchpad(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove the live harness session id before each hooks test.

    A Claude Code session exports ``CLAUDE_CODE_SESSION_ID``. When this checkout
    sits inside that session's scratchpad, the scratchpad predicate classifies
    every repository file as throwaway scratch, and the gates under test step
    aside. Tests that exercise the scratchpad match set their own session id.

    Args:
        monkeypatch: Pytest's environment-variable patcher, torn down after the test.
    """
    monkeypatch.delenv(_CLAUDE_SESSION_ID_ENVIRONMENT_VARIABLE_NAME, raising=False)


@pytest.fixture(autouse=True)
def isolate_from_live_cloud_session(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove the cloud session marker before each hooks test.

    A Claude Code cloud session exports CLAUDE_CODE_REMOTE=true, and gates
    that stand aside in cloud would then pass every case. Tests that exercise the
    cloud path set the variable themselves.

    Args:
        monkeypatch: Pytest's environment-variable patcher, torn down after the test.
    """
    monkeypatch.delenv(_CLOUD_SESSION_ENVIRONMENT_VARIABLE_NAME, raising=False)


@pytest.fixture
def ephemeral_exempt_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """Turn off the ephemeral scratch-path exemption for the current test.

    Sets ``CLAUDE_CODE_RULES_DISABLE_EPHEMERAL_EXEMPT`` so a gate under test
    judges the test's own scratch targets for real, rather than stepping aside
    because they sit under a temp root.

    The probe path is root-anchored ``/tmp``, which the classifier treats as
    ephemeral on every platform, so the assert fails on any change that stops
    reading the disable flag. A probe on the shared OS temp root would pass on
    Windows whether the flag is read or not, since the classifier already
    excludes that root by design.

    Args:
        monkeypatch: Pytest's environment-variable patcher, torn down after the test.
    """
    monkeypatch.setenv(_EPHEMERAL_EXEMPT_DISABLE_ENVIRONMENT_VARIABLE_NAME, "1")
    assert _is_ephemeral_script_path(_ROOT_ANCHORED_PROBE_PATH) is False, (
        "ephemeral_exempt_off must turn off the scratch-path exemption; a change "
        "that stops reading the disable flag must fail here, not silently return "
        "every test in the file to deciding nothing"
    )


@pytest.fixture(autouse=True)
def isolate_from_live_unattended_opt_in(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Point the unattended adapter at an opt-in file that does not exist before each hooks test.

    The machine running the suite may have opted in to the unattended adapter,
    and a suite run from a print-mode session would then see the hooks that
    read the adapter go quiet. Tests that exercise the adapter write their own
    opt-in file and name it.

    Args:
        monkeypatch: Pytest's environment-variable patcher, torn down after the test.
        tmp_path: The test's own temporary folder, which holds no opt-in file.
    """
    monkeypatch.setenv("CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE", str(tmp_path / "no-unattended-opt-in.json"))


@pytest.fixture(scope="session", autouse=True)
def isolate_from_host_git_config(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Isolate git subprocesses in hook tests from host global and system config.

    A host ~/.gitconfig can set core.hooksPath or commit.gpgsign, which would
    fire live hooks or GPG signing during fixture commits (including module-
    scoped repository templates). Storing the empty file under a session temp
    folder keeps each test's own tmp_path clean.

    Args:
        tmp_path_factory: Pytest's session temporary directory factory.
    """
    config_directory = tmp_path_factory.mktemp("isolated_git_config")
    empty_global_config = config_directory / "empty-global-gitconfig"
    empty_global_config.write_text("", encoding="utf-8")
    with pytest.MonkeyPatch.context() as session_patch:
        session_patch.setenv("GIT_CONFIG_NOSYSTEM", "1")
        session_patch.setenv("GIT_CONFIG_GLOBAL", str(empty_global_config))
        for each_var in ("GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT", "GIT_DIR", "GIT_WORK_TREE"):
            session_patch.delenv(each_var, raising=False)
        yield


@pytest.fixture(autouse=True)
def sync_home_to_userprofile_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mirror plain HOME updates into USERPROFILE on Windows so Path.home() follows HOME.

    Respects explicit USERPROFILE overrides or deletions set before or after HOME.

    Args:
        monkeypatch: Pytest's environment-variable patcher, torn down after the test.
    """
    if sys.platform != "win32":
        return
    original_setenv = monkeypatch.setenv
    original_delenv = monkeypatch.delenv
    explicit_userprofile = False

    def setenv_mirroring_home(name: str, value: str, prepend: str | None = None) -> None:
        nonlocal explicit_userprofile
        original_setenv(name, value, prepend=prepend)
        if name.upper() == "USERPROFILE":
            explicit_userprofile = True
        elif name.upper() == "HOME" and prepend is None and not explicit_userprofile:
            original_setenv("USERPROFILE", value)

    def delenv_tracking_userprofile(name: str, raising: bool = True) -> None:
        nonlocal explicit_userprofile
        original_delenv(name, raising=raising)
        if name.upper() == "USERPROFILE":
            explicit_userprofile = True

    monkeypatch.setattr(monkeypatch, "setenv", setenv_mirroring_home)
    monkeypatch.setattr(monkeypatch, "delenv", delenv_tracking_userprofile)
