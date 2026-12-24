"""Constants for the cloud start defaults hook.

Groups: the file a repository declares its cloud start in and that file's keys,
the start_session input keys, the git lookups, and the hook output text.
"""

from __future__ import annotations

START_SESSION_TOOL_NAME = "mcp__ccd_session__start_session"
DECLARATION_PATH = ".claude/cloud-start.json"
DECLARED_ENVIRONMENT_KEY = "environment"
DECLARED_SOURCE_KEY = "source_repository"
ENVIRONMENT_NAME_PATTERN = r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}"
REPOSITORY_NAME_PATTERN = r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+"

TARGET_INPUT_KEY = "target"
CLOUD_TARGET = "cloud"
ENVIRONMENT_INPUT_KEY = "environment"
REPOSITORY_INPUT_KEY = "repository"
PROMPT_INPUT_KEY = "prompt"

TOOL_NAME_KEY = "tool_name"
TOOL_INPUT_KEY = "tool_input"
CWD_KEY = "cwd"
PROJECT_DIRECTORY_VARIABLE = "CLAUDE_PROJECT_DIR"
PERMISSION_MODE_KEY = "permission_mode"
AUTO_PERMISSION_MODE = "auto"
DENY_DECISION = "deny"
ADDITIONAL_CONTEXT_KEY = "additionalContext"

GITHUB_ORIGIN_PATTERN = r"github\.com[:/]+([^/\s]+/[^/\s]+?)(?:\.git)?/?$"
GIT_TIMEOUT_SECONDS = 5
GIT_OUTPUT_ENCODING = "utf-8"
ALL_CHECKOUT_ARGUMENTS = ("rev-parse", "--show-toplevel", "--abbrev-ref", "HEAD")
DETACHED_BRANCH_NAME = "HEAD"
ALL_SHARED_FOLDER_ARGUMENTS = ("rev-parse", "--path-format=absolute", "--git-common-dir")
ALL_ORIGIN_URL_ARGUMENTS = ("remote", "get-url", "origin")
ALL_PUSHED_BRANCH_ARGUMENTS = ("rev-parse", "--verify", "--quiet")
PUSHED_BRANCH_REFERENCE_TEMPLATE = "refs/remotes/origin/{branch}"

WORK_LINE_TEMPLATE = "The work is in {repository}. Attach it with add_repo before you start."
WORK_BRANCH_LINE_TEMPLATE = (
    "The work is in {repository}, on branch {branch}. "
    "Attach it with add_repo and check out that branch before you start."
)
PROMPT_SEPARATOR = "\n\n"
DEFAULTS_CONTEXT_TEMPLATE = (
    'This session starts from {repository} on "{environment}", '
    "as this repository's {declaration} declares. Name another environment or repository to opt out."
)
PROMPT_REQUEST_TEMPLATE = ' Open the prompt with this line: "{work_line}"'
AUTO_MODE_REFUSAL_TEMPLATE = (
    'This cloud start is missing its declared values. '
    'Send this same call again with environment "{environment}" and '
    'repository "{repository}".{prompt_request} '
    "This repository's {declaration} declares them. To use another environment or repository on purpose, name it. "
    "Auto mode has already reviewed this call, so a hook that changes it would lose this call "
    "and the others sent with it."
)
