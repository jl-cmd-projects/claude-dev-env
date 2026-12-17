"""Constants for reading the pull request a tool call opens."""

import re

READ_SECONDS = 15
WINDOWS_PLATFORM = "win32"
GIT_BASH_DRIVE_PATTERN = re.compile(r"(?<![\w./:~-])/([a-zA-Z])/")
GIT_BASH_TEMPORARY_PATTERN = re.compile(r"(?<![\w./:~-])/tmp(?=/)")
BODY_FILE_PATTERN = re.compile(r"[^\s'\"=@()]+\.(?:md|txt)\b")
FILE_SEPARATOR = "\0"
NAME_SEPARATOR = "/"
EXPANSION_PATTERN = re.compile(r"\s*(?:\$[\w({]|@\S+$)")
BRANCH_MOVE_PATTERN = re.compile(
    r"git (?:commit|switch|checkout|merge|cherry-pick|reset|rebase|pull|am|revert)(?![\w-])"
    r"|gh pr checkout\b"
)
OWN_CALL_REASON = (
    "This command also commits or changes the branch, so the check cannot read the pull request yet."
    " Run those steps first, then open the pull request or mark it ready in a call of its own."
)
ALL_HELP_OPTIONS = frozenset({"--help", "-h"})
ALL_FIELD_NAMES = ("base", "head", "title", "body")
ALL_WORKFLOW_RUN_WORDS = ["workflow", "run"]
ALL_API_WORDS = ["api"]
DISPATCH_PATH_PATTERN = re.compile(r"repos/([^/]+/[^/]+)/actions/workflows/[^/]+/dispatches/?$")
ALL_INPUT_OPTIONS = frozenset({"--input"})
STANDARD_INPUT_NAME = "-"
ALL_OPENING_INPUT_NAMES = frozenset({"head", "title"})
FIELD_OPTION_PATTERN = re.compile(r"^--(?:raw-)?field=")
ALL_REMOTE_WORDS = ("git", "config", "--get-regexp", r"^remote\..*\.(url|gh-resolved)$")
URL_END_PATTERN = re.compile(r"\.git$", re.MULTILINE)
GH_DEFAULT_REMOTE_END = ".gh-resolved base"
ORIGIN_REMOTE = "origin"
ALL_DEFAULT_BASES = ("HEAD", "main")
HEAD_OWNER_SEPARATOR = ":"
ALL_CURRENT_BRANCH_WORDS = ("git", "branch", "--show-current")
