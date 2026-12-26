"""Shared pytest fixtures and path setup for the root tests/ suite."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

_SCRIPTS_DIRECTORY = str(Path(__file__).resolve().parent.parent / "scripts")

if _SCRIPTS_DIRECTORY not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIRECTORY)

_LIVE_SESSION_ENVIRONMENT_VARIABLES = (
    "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_CODE_REMOTE",
    "CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE",
)

_HOST_GIT_ENVIRONMENT_VARIABLES = (
    "GIT_CONFIG_PARAMETERS",
    "GIT_CONFIG_COUNT",
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
)


@pytest.fixture(scope="session", autouse=True)
def isolate_from_live_session_environment() -> Iterator[None]:
    """Remove live Claude session environment variables for the root test session.

    Yields:
        None while the isolated session runs; restores the prior values on exit.
    """
    with pytest.MonkeyPatch.context() as session_monkeypatch:
        for each_variable in _LIVE_SESSION_ENVIRONMENT_VARIABLES:
            session_monkeypatch.delenv(each_variable, raising=False)
        yield


@pytest.fixture(scope="session", autouse=True)
def isolate_from_host_git_environment(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[Path]:
    """Isolate root tests from host git configuration and repository redirect variables.

    Args:
        tmp_path_factory: Pytest session temporary directory factory.

    Yields:
        Path to the empty temporary global git configuration file.
    """
    empty_gitconfig = tmp_path_factory.mktemp("isolated-git-config") / "gitconfig"
    empty_gitconfig.write_text("", encoding="utf-8")
    with pytest.MonkeyPatch.context() as session_monkeypatch:
        for each_variable in _HOST_GIT_ENVIRONMENT_VARIABLES:
            session_monkeypatch.delenv(each_variable, raising=False)
        session_monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
        session_monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty_gitconfig))
        yield empty_gitconfig
