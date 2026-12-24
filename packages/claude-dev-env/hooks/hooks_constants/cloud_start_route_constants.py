"""Constants for the cloud start route hook.

Groups: the file a repository declares its cloud start in and that file's keys,
the start_session input keys, the git lookups, and the refusal text.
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
DENY_DECISION = "deny"

GIT_TIMEOUT_SECONDS = 5
GIT_OUTPUT_ENCODING = "utf-8"
ALL_TOP_FOLDER_ARGUMENTS = ("rev-parse", "--show-toplevel")
ALL_SHARED_FOLDER_ARGUMENTS = ("rev-parse", "--path-format=absolute", "--git-common-dir")

ROUTE_REFUSAL_TEMPLATE = (
    "This cloud start names no environment, so it would open in the app's default one, which may have no setup. "
    "This repository's {declaration} declares the command that starts its cloud work with setup finished. "
    "Write your prompt and background to a file, then run this from the checkout, in the background: "
    "{command} --model <model> --effort <level> <file>. It prints the session's link, then the session's last "
    "message, so ask the session for no other report. The session opens on each default branch, so name the work "
    "branch in the file. If the command is refused, or exits with an error before it prints a link, send this same "
    'start_session call again with environment "{environment}". To use another environment on purpose, name it.'
)
