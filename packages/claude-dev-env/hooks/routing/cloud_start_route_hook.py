#!/usr/bin/env python3
"""PreToolUse hook: name the route that finishes setup first when a cloud start is bare.

Registered on ``mcp__ccd_session__start_session``. A repository declares its
cloud start in ``.claude/cloud-start.json``::

    {"environment": "Work cloud", "command": "python -m tools.start_cloud"}

A cloud start that names no environment opens in the app's default one. The hook
lets it go ahead and adds a note with the declared command, which starts the
same work with setup finished. The checkout is the folder the session works in when that belongs
to its project, as a worktree does, else the project folder::

    target cloud, no environment named     -> goes ahead, with the note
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

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)

from hooks_constants.cloud_start_route_constants import (
    ALL_FOLDER_LOOKUP_ARGUMENTS,
    CLOUD_TARGET,
    COMMAND_PATTERN,
    DECLARATION_PATH,
    DECLARED_COMMAND_KEY,
    DECLARED_ENVIRONMENT_KEY,
    ENVIRONMENT_INPUT_KEY,
    ENVIRONMENT_NAME_PATTERN,
    GIT_OUTPUT_ENCODING,
    GIT_TIMEOUT_SECONDS,
    INITIATION_INPUT_KEY,
    PROMPT_INPUT_KEY,
    PROPOSAL_INITIATION,
    REPOSITORY_INPUT_KEY,
    ROUTE_NOTE_TEMPLATE,
    START_SESSION_TOOL_NAME,
    TARGET_INPUT_KEY,
)
from hooks_constants.context_budget_constants import ADDITIONAL_CONTEXT_KEY, CWD_KEY, TOOL_INPUT_KEY, TOOL_NAME_KEY
from hooks_constants.hook_specific_output_keys import HOOK_EVENT_NAME_KEY, HOOK_SPECIFIC_OUTPUT_KEY
from hooks_constants.nested_project_hooks_constants import PRE_TOOL_USE_EVENT, PROJECT_DIRECTORY_ENVIRONMENT_VARIABLE
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin


def git_folders(directory: str) -> tuple[str, str]:
    """Return a directory's shared git folder and its checkout's top folder, each empty when git finds none."""
    try:
        completed = subprocess.run(
            ["git", "-C", directory, *ALL_FOLDER_LOOKUP_ARGUMENTS],
            capture_output=True,
            encoding=GIT_OUTPUT_ENCODING,
            errors="replace",
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "", ""
    shared_folder, _, top_folder = completed.stdout.strip().partition("\n")
    return shared_folder, top_folder


def session_top_folder(working_directory: str) -> str:
    """Return the working checkout's top folder when it shares the project's git folder, else the project's."""
    shared_folder, top_folder = git_folders(working_directory)
    project_directory = os.environ.get(PROJECT_DIRECTORY_ENVIRONMENT_VARIABLE, "")
    if project_directory in ("", working_directory):
        return top_folder
    project_shared_folder, project_top_folder = git_folders(project_directory)
    return top_folder if shared_folder == project_shared_folder else project_top_folder


def is_plain_value(value: object, pattern: str) -> bool:
    """Return whether a declared value is text that the whole pattern matches."""
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def declared_note(top_folder: str) -> str | None:
    """Return the note for the cloud start a checkout declares, or None when a part is missing or holds other text."""
    try:
        declaration = json.loads(Path(top_folder, DECLARATION_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(declaration, dict):
        return None
    environment = declaration.get(DECLARED_ENVIRONMENT_KEY)
    command = declaration.get(DECLARED_COMMAND_KEY)
    if not is_plain_value(environment, ENVIRONMENT_NAME_PATTERN) or not is_plain_value(command, COMMAND_PATTERN):
        return None
    return ROUTE_NOTE_TEMPLATE.format(declaration=DECLARATION_PATH, command=command, environment=environment)


def is_bare_cloud_start(all_start_inputs: dict[str, object]) -> bool:
    """Return whether a call starts a cloud session now and names no place for it."""
    if all_start_inputs.get(TARGET_INPUT_KEY) != CLOUD_TARGET or not all_start_inputs.get(PROMPT_INPUT_KEY):
        return False
    if all_start_inputs.get(INITIATION_INPUT_KEY) == PROPOSAL_INITIATION:
        return False
    return not (all_start_inputs.get(ENVIRONMENT_INPUT_KEY) or all_start_inputs.get(REPOSITORY_INPUT_KEY))


def decide_hook_output(all_hook_payload: dict[str, object] | None) -> dict[str, object] | None:
    """Return the note for one start_session payload, or None to add nothing."""
    if all_hook_payload is None or all_hook_payload.get(TOOL_NAME_KEY) != START_SESSION_TOOL_NAME:
        return None
    start_input = all_hook_payload.get(TOOL_INPUT_KEY)
    if not isinstance(start_input, dict) or not is_bare_cloud_start(start_input):
        return None
    top_folder = session_top_folder(str(all_hook_payload.get(CWD_KEY) or ""))
    note = declared_note(top_folder) if top_folder else None
    if note is None:
        return None
    return {HOOK_SPECIFIC_OUTPUT_KEY: {HOOK_EVENT_NAME_KEY: PRE_TOOL_USE_EVENT, ADDITIONAL_CONTEXT_KEY: note}}


def main() -> int:
    """Read the PreToolUse payload, print the note, if there is one, and return 0."""
    hook_output = decide_hook_output(read_hook_input_dictionary_from_stdin())
    if hook_output is not None:
        sys.stdout.write(json.dumps(hook_output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
