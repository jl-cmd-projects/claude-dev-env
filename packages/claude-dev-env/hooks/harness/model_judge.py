"""Find the model judge that every gate calls, and report it only when it can answer.

A gate's judge is the ``claude`` command, started with ``-p``. It can answer
only when it is installed and signed in, so ``judge_executable`` checks both::

    claude on PATH, ``claude auth status`` prints loggedIn true      -> its path
    claude on PATH, loggedIn false (a Claude Duet cloud container)   -> None
    claude on PATH, a status that is not JSON (an older claude)      -> its path
    no claude on PATH                                                -> None
    local Windows session, no account has usage left                 -> None

The status runs once per hook process for each path, in the environment the
judge child gets, so the answer matches what the judge itself would see.
``judge_child_environment`` builds that environment: this process's variables
without the parent session's id, messaging and ingress variables, marked as a
review child so no hook runs inside it. On a local Windows PC with no
``CLAUDE_CONFIG_DIR``, the child gets the home of the account ``account_broker.py``
chooses, so a judge never signs in with the main home's account by default.
"""

from __future__ import annotations

import functools
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

from hooks_constants.chosen_account_gate_constants import ACCOUNT_HOME_VARIABLE
from hooks_constants.cloud_session import is_cloud_session
from hooks_constants.model_judge_constants import (
    ACCOUNT_CHOICE_TIMEOUT_SECONDS,
    ALL_ACCOUNT_CHOICE_WORDS,
    ALL_ACCOUNT_PICKER_PARTS,
    ALL_SIGN_IN_STATUS_WORDS,
    JUDGE_EXECUTABLE_NAME,
    SIGN_IN_STATUS_TIMEOUT_SECONDS,
    SIGN_IN_TEXT_ENCODING,
    SIGNED_IN_KEY,
)
from hooks_constants.subprocess_window import hidden_window_creation_flags
from hooks_constants.turn_review_gate_constants import (
    ALL_PARENT_SESSION_VARIABLES,
    REVIEW_CHILD_ENVIRONMENT_VARIABLE,
    REVIEW_CHILD_MARKER,
)


def _needs_account_choice() -> bool:
    has_named_home = bool(os.environ.get(ACCOUNT_HOME_VARIABLE, "").strip())
    return sys.platform == "win32" and not has_named_home and not is_cloud_session()


@functools.cache
def chosen_account_home() -> str | None:
    """Return the home of the account the picker chooses, or None when it chooses none."""
    picker_path = Path.home().joinpath(*ALL_ACCOUNT_PICKER_PARTS)
    try:
        completed_process = subprocess.run(
            [sys.executable, str(picker_path), *ALL_ACCOUNT_CHOICE_WORDS],
            check=False,
            capture_output=True,
            text=True,
            encoding=SIGN_IN_TEXT_ENCODING,
            errors="replace",
            timeout=ACCOUNT_CHOICE_TIMEOUT_SECONDS,
            creationflags=hidden_window_creation_flags(),
            stdin=subprocess.DEVNULL,
        )
        decision = json.loads(completed_process.stdout)["decision"]
        return decision["home"] or None if decision["action"] == "run" else None
    except (subprocess.TimeoutExpired, OSError, ValueError, KeyError, TypeError):
        return None


def judge_child_environment(all_extra_settings: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return this process's environment without the parent session's variables, marked as a review child.

    Args:
        all_extra_settings: Variables the child gets on top, such as settings that turn off CLAUDE.md files.
    """
    all_child_variables = {
        each_name: each_value
        for each_name, each_value in os.environ.items()
        if each_name not in ALL_PARENT_SESSION_VARIABLES
    }
    all_child_variables[REVIEW_CHILD_ENVIRONMENT_VARIABLE] = REVIEW_CHILD_MARKER
    account_home = chosen_account_home() if _needs_account_choice() else None
    if account_home is not None:
        all_child_variables[ACCOUNT_HOME_VARIABLE] = account_home
    all_child_variables.update(all_extra_settings or {})
    return all_child_variables


@functools.cache
def _is_signed_in(executable_path: str) -> bool:
    try:
        completed_process = subprocess.run(
            [executable_path, *ALL_SIGN_IN_STATUS_WORDS],
            check=False,
            capture_output=True,
            text=True,
            encoding=SIGN_IN_TEXT_ENCODING,
            errors="replace",
            timeout=SIGN_IN_STATUS_TIMEOUT_SECONDS,
            env=judge_child_environment(),
            creationflags=hidden_window_creation_flags(),
            stdin=subprocess.DEVNULL,
        )
    except (subprocess.TimeoutExpired, OSError):
        return False
    try:
        sign_in_status = json.loads(completed_process.stdout)
    except (ValueError, RecursionError):
        return True
    if not isinstance(sign_in_status, dict) or SIGNED_IN_KEY not in sign_in_status:
        return True
    return sign_in_status[SIGNED_IN_KEY] is True


def judge_executable() -> str | None:
    """Return the path of the ``claude`` judge when it is installed and signed in, else None."""
    executable_path = shutil.which(JUDGE_EXECUTABLE_NAME)
    if executable_path is None or (_needs_account_choice() and chosen_account_home() is None):
        return None
    return executable_path if _is_signed_in(executable_path) else None
