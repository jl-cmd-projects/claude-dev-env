#!/usr/bin/env python3
"""PreToolUse hook: send a bare cloud start to the route that finishes setup first.

Registered on ``mcp__ccd_session__start_session``. A repository declares its
cloud start in ``.claude/cloud-start.json``::

    {"environment": "Work cloud", "environment_id": "env_1",
     "repositories": ["octo/bootstrap", "octo/work"]}

A cloud start that names no environment opens in the app's default one. The hook
refuses it and hands back the RemoteTrigger body that starts the same work with
the declared environment and repositories. The checkout is the folder the session
works in when that belongs to its project, as a worktree does, else the project
folder::

    target cloud, no environment named     -> refused, with the body to send
    target cloud, any environment named    -> no output
    target cloud, any repository named     -> no output
    target cloud, no prompt                -> no output
    a proposal the user has yet to start   -> no output
    no usable declaration                  -> no output
    target local                           -> no output
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)

from hooks_constants.bash_pre_tool_use_dispatcher_constants import HOOK_EVENT_NAME
from hooks_constants.cloud_start_route_constants import (
    ALL_SHARED_FOLDER_ARGUMENTS,
    ALL_TASK_TOOLS,
    ALL_TOP_FOLDER_ARGUMENTS,
    BRIEF_PLACEHOLDER,
    CLOUD_TARGET,
    CWD_KEY,
    DECLARATION_PATH,
    DECLARED_ENVIRONMENT_ID_KEY,
    DECLARED_ENVIRONMENT_KEY,
    DECLARED_REPOSITORIES_KEY,
    DENY_DECISION,
    ENVIRONMENT_ID_PATTERN,
    ENVIRONMENT_INPUT_KEY,
    ENVIRONMENT_NAME_PATTERN,
    GIT_OUTPUT_ENCODING,
    GIT_TIMEOUT_SECONDS,
    IDENTIFIER_PLACEHOLDER,
    INITIATION_INPUT_KEY,
    MODEL_PLACEHOLDER,
    PROJECT_DIRECTORY_VARIABLE,
    PROMPT_INPUT_KEY,
    PROPOSAL_INITIATION,
    REPOSITORY_INPUT_KEY,
    REPOSITORY_NAME_PATTERN,
    REPOSITORY_URL_TEMPLATE,
    ROUTE_REFUSAL_TEMPLATE,
    START_SESSION_TOOL_NAME,
    TARGET_INPUT_KEY,
    TITLE_PLACEHOLDER,
    TOOL_INPUT_KEY,
    TOOL_NAME_KEY,
)
from hooks_constants.hook_specific_output_keys import (
    HOOK_EVENT_NAME_KEY,
    HOOK_SPECIFIC_OUTPUT_KEY,
    PERMISSION_DECISION_KEY,
    PERMISSION_DECISION_REASON_KEY,
)
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin


class CloudStart(NamedTuple):
    """Where a repository declares its cloud work starts."""

    environment: str
    environment_id: str
    all_repositories: tuple[str, ...]


def git_output(directory: str, *all_arguments: str) -> str:
    """Return a git command's trimmed output, or an empty string when it fails."""
    try:
        completed = subprocess.run(
            ["git", "-C", directory, *all_arguments],
            capture_output=True,
            encoding=GIT_OUTPUT_ENCODING,
            errors="replace",
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return completed.stdout.strip() if completed.returncode == 0 else ""


def session_checkout(working_directory: str) -> str:
    """Return the working folder when it shares the project's git folder, else the project folder.

    Args:
        working_directory: The folder the session's shell is in.

    Returns:
        The working folder for a worktree of the project or when no project is set.
    """
    project_directory = os.environ.get(PROJECT_DIRECTORY_VARIABLE, "")
    if not project_directory:
        return working_directory
    project_git_folder = git_output(project_directory, *ALL_SHARED_FOLDER_ARGUMENTS)
    is_same_project = project_git_folder == git_output(working_directory, *ALL_SHARED_FOLDER_ARGUMENTS)
    return working_directory if is_same_project else project_directory


def is_plain_value(value: object, pattern: str) -> bool:
    """Return whether a declared value is text that the whole pattern matches."""
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def declared_start(top_folder: str) -> CloudStart | None:
    """Return the cloud start a checkout declares.

    Args:
        top_folder: The checkout's top folder.

    Returns:
        The declared start, or None when any part is missing or holds other text.
    """
    try:
        declaration = json.loads(Path(top_folder, DECLARATION_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(declaration, dict):
        return None
    environment = declaration.get(DECLARED_ENVIRONMENT_KEY)
    environment_id = declaration.get(DECLARED_ENVIRONMENT_ID_KEY)
    all_repositories = declaration.get(DECLARED_REPOSITORIES_KEY)
    if not is_plain_value(environment, ENVIRONMENT_NAME_PATTERN):
        return None
    if not is_plain_value(environment_id, ENVIRONMENT_ID_PATTERN):
        return None
    if not isinstance(all_repositories, list) or not all_repositories:
        return None
    if not all(is_plain_value(each, REPOSITORY_NAME_PATTERN) for each in all_repositories):
        return None
    return CloudStart(environment, environment_id, tuple(all_repositories))


def task_body(start: CloudStart) -> dict[str, object]:
    """Return the RemoteTrigger create body for a declared start, with placeholders for the brief."""
    message = {"role": "user", "content": BRIEF_PLACEHOLDER}
    event = {
        "type": "user",
        "uuid": IDENTIFIER_PLACEHOLDER,
        "session_id": "",
        "parent_tool_use_id": None,
        "message": message,
    }
    all_sources = [
        {"git_repository": {"url": REPOSITORY_URL_TEMPLATE.format(repository=each)}} for each in start.all_repositories
    ]
    session = {"model": MODEL_PLACEHOLDER, "allowed_tools": list(ALL_TASK_TOOLS), "sources": all_sources}
    run = {"environment_id": start.environment_id, "events": [{"data": event}], "session_context": session}
    return {"name": TITLE_PLACEHOLDER, "enabled": True, "job_config": {"ccr": run}}


def is_bare_cloud_start(all_start_inputs: dict[str, object]) -> bool:
    """Return whether a call starts a cloud session now and names no place for it."""
    if all_start_inputs.get(TARGET_INPUT_KEY) != CLOUD_TARGET or not all_start_inputs.get(PROMPT_INPUT_KEY):
        return False
    if all_start_inputs.get(INITIATION_INPUT_KEY) == PROPOSAL_INITIATION:
        return False
    return not (all_start_inputs.get(ENVIRONMENT_INPUT_KEY) or all_start_inputs.get(REPOSITORY_INPUT_KEY))


def decide_hook_output(all_hook_payload: dict[str, object] | None) -> dict[str, object] | None:
    """Choose the hook output for one start_session payload.

    Args:
        all_hook_payload: The PreToolUse payload, or None when stdin held no object.

    Returns:
        None to pass the call through unchanged, else the refusal.
    """
    if all_hook_payload is None or all_hook_payload.get(TOOL_NAME_KEY) != START_SESSION_TOOL_NAME:
        return None
    start_input = all_hook_payload.get(TOOL_INPUT_KEY)
    if not isinstance(start_input, dict) or not is_bare_cloud_start(start_input):
        return None
    top_folder = git_output(session_checkout(str(all_hook_payload.get(CWD_KEY) or "")), *ALL_TOP_FOLDER_ARGUMENTS)
    start = declared_start(top_folder) if top_folder else None
    if start is None:
        return None
    reason = ROUTE_REFUSAL_TEMPLATE.format(
        declaration=DECLARATION_PATH, body=json.dumps(task_body(start)), environment=start.environment
    )
    return {
        HOOK_SPECIFIC_OUTPUT_KEY: {
            HOOK_EVENT_NAME_KEY: HOOK_EVENT_NAME,
            PERMISSION_DECISION_KEY: DENY_DECISION,
            PERMISSION_DECISION_REASON_KEY: reason,
        }
    }


def main() -> int:
    """Read the PreToolUse payload and print the start decision.

    Returns:
        0 in every case.
    """
    hook_output = decide_hook_output(read_hook_input_dictionary_from_stdin())
    if hook_output is not None:
        sys.stdout.write(json.dumps(hook_output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
