#!/usr/bin/env python3
"""PreToolUse hook: start a repository's cloud session where the repository says.

Registered on ``mcp__ccd_session__start_session``. A repository declares its
cloud start in ``.claude/cloud-start.json``::

    {"environment": "Work cloud", "source_repository": "octo/bootstrap"}

A cloud start for that repository gets the declared environment and starts from
the declared source, whose setup prepares the session. The prompt opens with a
line that names the work repository, and its branch when origin held it at the
last fetch. The checkout is the folder the session works in when that
belongs to its project, as a worktree does, else the project folder::

    target cloud, from the declaring checkout -> all three filled in
    target cloud, another environment named   -> no output
    target cloud, only the source named       -> environment filled in
    target cloud, another repository named    -> no output
    target cloud, both declared values named  -> no output
    target cloud, no prompt                   -> no output
    target cloud, no usable declaration       -> no output
    declared source under another owner       -> no output
    target local                              -> no output

In auto mode a call whose input changes after its review does not run, so
there the hook refuses the call and names the values to send.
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

from hooks_constants.bash_pre_tool_use_dispatcher_constants import HOOK_EVENT_NAME
from hooks_constants.cloud_start_defaults_constants import (
    ADDITIONAL_CONTEXT_KEY,
    ALL_CHECKOUT_ARGUMENTS,
    ALL_ORIGIN_URL_ARGUMENTS,
    ALL_PUSHED_BRANCH_ARGUMENTS,
    ALL_SHARED_FOLDER_ARGUMENTS,
    AUTO_MODE_REFUSAL_TEMPLATE,
    AUTO_PERMISSION_MODE,
    CLOUD_TARGET,
    CWD_KEY,
    DECLARATION_PATH,
    DECLARED_ENVIRONMENT_KEY,
    DECLARED_SOURCE_KEY,
    DEFAULTS_CONTEXT_TEMPLATE,
    DENY_DECISION,
    DETACHED_BRANCH_NAME,
    ENVIRONMENT_INPUT_KEY,
    ENVIRONMENT_NAME_PATTERN,
    GIT_OUTPUT_ENCODING,
    GIT_TIMEOUT_SECONDS,
    GITHUB_ORIGIN_PATTERN,
    PERMISSION_MODE_KEY,
    PROJECT_DIRECTORY_VARIABLE,
    PROMPT_INPUT_KEY,
    PROMPT_REQUEST_TEMPLATE,
    PROMPT_SEPARATOR,
    PUSHED_BRANCH_REFERENCE_TEMPLATE,
    REPOSITORY_INPUT_KEY,
    REPOSITORY_NAME_PATTERN,
    START_SESSION_TOOL_NAME,
    TARGET_INPUT_KEY,
    TOOL_INPUT_KEY,
    TOOL_NAME_KEY,
    WORK_BRANCH_LINE_TEMPLATE,
    WORK_LINE_TEMPLATE,
)
from hooks_constants.hook_specific_output_keys import (
    HOOK_EVENT_NAME_KEY,
    HOOK_SPECIFIC_OUTPUT_KEY,
    PERMISSION_DECISION_KEY,
    PERMISSION_DECISION_REASON_KEY,
    UPDATED_INPUT_KEY,
)
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin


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


def checkout_repository(directory: str) -> str:
    """Return ``owner/name`` of a checkout's GitHub origin, or an empty string."""
    match = re.search(GITHUB_ORIGIN_PATTERN, git_output(directory, *ALL_ORIGIN_URL_ARGUMENTS))
    return match.group(1) if match else ""


def pushed_branch(directory: str, branch: str) -> str:
    """Return the branch when origin held it at the last fetch, or an empty string, as for a detached checkout."""
    if branch == DETACHED_BRANCH_NAME:
        return ""
    reference = PUSHED_BRANCH_REFERENCE_TEMPLATE.format(branch=branch)
    return branch if git_output(directory, *ALL_PUSHED_BRANCH_ARGUMENTS, reference) else ""


def declared_start(top_folder: str) -> tuple[str, str] | None:
    """Return the environment and source repository a checkout declares.

    Args:
        top_folder: The checkout's top folder.

    Returns:
        Both names, or None when the checkout has no declaration of two plain names.
    """
    try:
        declaration = json.loads(Path(top_folder, DECLARATION_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(declaration, dict):
        return None
    environment = declaration.get(DECLARED_ENVIRONMENT_KEY)
    source = declaration.get(DECLARED_SOURCE_KEY)
    if not (isinstance(environment, str) and re.fullmatch(ENVIRONMENT_NAME_PATTERN, environment)):
        return None
    if not (isinstance(source, str) and re.fullmatch(REPOSITORY_NAME_PATTERN, source)):
        return None
    return environment, source


def work_line_for(directory: str, work_repository: str, checked_out_branch: str) -> str:
    """Write the line that tells a session where its work is.

    Args:
        directory: The caller's folder.
        work_repository: The repository that holds the work.
        checked_out_branch: The branch git reports for the checkout.

    Returns:
        The line, naming the branch only when origin held it at the last fetch.
    """
    branch = pushed_branch(directory, checked_out_branch)
    line_template = WORK_BRANCH_LINE_TEMPLATE if branch else WORK_LINE_TEMPLATE
    return line_template.format(repository=work_repository, branch=branch)


def start_output(
    all_start_inputs: dict[str, object], all_declared: tuple[str, str], work_line: str, is_auto_mode: bool
) -> dict[str, object]:
    """Build the output that gives one start its declared values.

    Args:
        all_start_inputs: The start_session input.
        all_declared: The declared environment and source repository.
        work_line: The line that opens the prompt, or an empty string to keep the prompt.
        is_auto_mode: Whether the session runs in auto mode.

    Returns:
        A refusal that names the values in auto mode, else the filled in call.
    """
    environment, source = all_declared
    all_names = {"environment": environment, "repository": source, "declaration": DECLARATION_PATH}
    if is_auto_mode:
        prompt_request = PROMPT_REQUEST_TEMPLATE.format(work_line=work_line) if work_line else ""
        return {
            PERMISSION_DECISION_KEY: DENY_DECISION,
            PERMISSION_DECISION_REASON_KEY: AUTO_MODE_REFUSAL_TEMPLATE.format(prompt_request=prompt_request, **all_names),
        }
    prompt = str(all_start_inputs[PROMPT_INPUT_KEY])
    return {
        UPDATED_INPUT_KEY: {
            **all_start_inputs,
            ENVIRONMENT_INPUT_KEY: environment,
            REPOSITORY_INPUT_KEY: source,
            PROMPT_INPUT_KEY: PROMPT_SEPARATOR.join((work_line, prompt)) if work_line else prompt,
        },
        ADDITIONAL_CONTEXT_KEY: DEFAULTS_CONTEXT_TEMPLATE.format(**all_names),
    }


def decide_hook_output(all_hook_payload: dict[str, object] | None) -> dict[str, object] | None:
    """Choose the hook output for one start_session payload.

    Args:
        all_hook_payload: The PreToolUse payload, or None when stdin held no object.

    Returns:
        None to pass the call through unchanged, else the hook JSON output.
    """
    if all_hook_payload is None or all_hook_payload.get(TOOL_NAME_KEY) != START_SESSION_TOOL_NAME:
        return None
    start_input = all_hook_payload.get(TOOL_INPUT_KEY)
    if not isinstance(start_input, dict) or start_input.get(TARGET_INPUT_KEY) != CLOUD_TARGET:
        return None
    directory = session_checkout(str(all_hook_payload.get(CWD_KEY) or ""))
    top_folder, _, checked_out_branch = git_output(directory, *ALL_CHECKOUT_ARGUMENTS).partition("\n")
    declared = declared_start(top_folder) if start_input.get(PROMPT_INPUT_KEY) and top_folder else None
    named = (start_input.get(ENVIRONMENT_INPUT_KEY), start_input.get(REPOSITORY_INPUT_KEY))
    if declared is None or named == declared or (named[0] or declared[0]) != declared[0]:
        return None
    work_repository = checkout_repository(directory)
    source = declared[1].casefold()
    named_repository = str(named[1] or work_repository).casefold()
    if work_repository.split("/")[0].casefold() != source.split("/")[0]:
        return None
    if named_repository not in (work_repository.casefold(), source):
        return None
    work_line = "" if named_repository == source else work_line_for(directory, work_repository, checked_out_branch)
    is_auto_mode = all_hook_payload.get(PERMISSION_MODE_KEY) == AUTO_PERMISSION_MODE
    decision = start_output(start_input, declared, work_line, is_auto_mode)
    return {HOOK_SPECIFIC_OUTPUT_KEY: {HOOK_EVENT_NAME_KEY: HOOK_EVENT_NAME, **decision}}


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
