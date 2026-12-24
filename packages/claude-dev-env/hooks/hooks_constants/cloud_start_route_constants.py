"""Constants for the cloud start route hook.

Groups: the file a repository declares its cloud start in and that file's keys,
the start_session input keys, the git lookups, and the note's text.
"""

from __future__ import annotations

START_SESSION_TOOL_NAME = "mcp__ccd_session__start_session"
DECLARATION_PATH = ".claude/cloud-start.json"
DECLARED_ENVIRONMENT_KEY = "environment"
DECLARED_COMMAND_KEY = "command"
ENVIRONMENT_NAME_PATTERN = r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}"
COMMAND_PATTERN = r"[A-Za-z0-9][A-Za-z0-9 ._/-]{0,199}"

TARGET_INPUT_KEY = "target"
CLOUD_TARGET = "cloud"
INITIATION_INPUT_KEY = "initiation"
PROPOSAL_INITIATION = "own_initiative"
ENVIRONMENT_INPUT_KEY = "environment"
REPOSITORY_INPUT_KEY = "repository"
PROMPT_INPUT_KEY = "prompt"

TOOL_NAME_KEY = "tool_name"
TOOL_INPUT_KEY = "tool_input"
CWD_KEY = "cwd"
PROJECT_DIRECTORY_VARIABLE = "CLAUDE_PROJECT_DIR"
ADDITIONAL_CONTEXT_KEY = "additionalContext"

GIT_TIMEOUT_SECONDS = 5
GIT_OUTPUT_ENCODING = "utf-8"
ALL_TOP_FOLDER_ARGUMENTS = ("rev-parse", "--show-toplevel")
ALL_SHARED_FOLDER_ARGUMENTS = ("rev-parse", "--path-format=absolute", "--git-common-dir")

ROUTE_NOTE_TEMPLATE = (
    "This cloud start names no environment, so it opens in the app's default one, which may have no setup. "
    "This repository's {declaration} declares the command that starts its cloud work with setup finished. "
    "Use that command for each later cloud start. Write the prompt and background to a file, name the work branch "
    "in it, and run this from the checkout, in the background: {command} --model <model> --effort <level> <file>. "
    "It prints the session's link, then the session's last message. When the command cannot start a session, call "
    'start_session with environment "{environment}". For the session this call opens, read its first reply. When '
    "that shows no finished setup, start the work again with the command and tell that session to stop."
)
