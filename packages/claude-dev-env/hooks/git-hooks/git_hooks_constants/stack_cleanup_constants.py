"""Constants for the combined cleanup record of a pull request stack."""

from __future__ import annotations

ORIGIN_PREFIX: str = "origin/"
FILE_NAME_SEPARATOR: str = ", "
STACK_FILE_SUFFIX: str = ".stack.json"
TEMPORARY_FILE_SUFFIX: str = ".tmp"
UNCLEANED_REASON_TEMPLATE: str = "No combined cleanup of {count} or more branches covers {branch}."
NO_CLEANUP_REASON_TEMPLATE: str = (
    "No cleanup is recorded for {combined}. Run /cleanup on it, then"
    " `python3 ~/.claude/hooks/git-hooks/cleanup_push_gate.py write-record` there. {detail}"
)
FIX_LEFT_REASON_TEMPLATE: str = (
    "{combined} and its branches hold different code in {files}."
    " Put each fix from {combined} on the branch it belongs to, then run this again."
    " When a branch changed for another reason, combine the branches and run /cleanup again."
)
CONFLICT_REASON_TEMPLATE: str = (
    "{branch} conflicts with the branches before it in {files}. Merge them into {branch}, then run this again."
)
UNKNOWN_BRANCH_REASON_TEMPLATE: str = "git finds no commit for {branch} in this checkout."
GIT_FAILED_REASON_TEMPLATE: str = "`git {command}` failed in this checkout. The check needs origin/main and git 2.38 or later."
