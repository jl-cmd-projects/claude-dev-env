"""Constants for the cloud start route hook.

Groups: the file a repository declares its cloud start in and that file's keys,
the start_session input keys, the git lookups, and the refusal text.
"""

from __future__ import annotations

START_SESSION_TOOL_NAME = "mcp__ccd_session__start_session"
DECLARATION_PATH = ".claude/cloud-start.json"
DECLARED_ENVIRONMENT_KEY = "environment"
DECLARED_ENVIRONMENT_ID_KEY = "environment_id"
DECLARED_REPOSITORIES_KEY = "repositories"
ENVIRONMENT_NAME_PATTERN = r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}"
ENVIRONMENT_ID_PATTERN = r"env_[A-Za-z0-9]{1,64}"
REPOSITORY_NAME_PATTERN = r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+"
REPOSITORY_URL_TEMPLATE = "https://github.com/{repository}"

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

ALL_TASK_TOOLS = ("preset:default",)
TITLE_PLACEHOLDER = "<short title>"
MODEL_PLACEHOLDER = "<model id>"
IDENTIFIER_PLACEHOLDER = "<new uuid>"
BRIEF_PLACEHOLDER = "<your prompt and background>"
ROUTE_REFUSAL_TEMPLATE = (
    "This cloud start names no environment, so it would open in the app's default one with no setup. "
    "This repository's {declaration} declares where its cloud work starts. Start it with RemoteTrigger, "
    "which clones the declared repositories and runs setup before Claude starts: call create with this body, "
    "then run with the trigger id it returns. {body} "
    "The clones are on each default branch, so name the work branch in the brief. Read the result with "
    "list_runs and get_run_log, because the run sends no note back. If RemoteTrigger is missing or refuses, "
    'send this same start_session call again with environment "{environment}". '
    "To use another environment on purpose, name it."
)
