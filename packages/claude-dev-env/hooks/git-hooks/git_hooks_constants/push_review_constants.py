"""Constants for the reviewer-subagent push gate."""

from __future__ import annotations

import re

from git_hooks_constants import WORKING_PRINCIPLES_BLOCK

ALL_STATE_DIRECTORY_SUBPATH: tuple[str, ...] = (".claude", "push-review")
AGENT_SESSION_ENVIRONMENT_VARIABLE: str = "CLAUDECODE"
AGENT_SESSION_VALUE: str = "1"
BLOCKING_ROUND_LIMIT: int = 3
BRANCH_KEY_LENGTH: int = 16
CLAIM_REFERENCE_PREFIX: str = "refs/heads/claude/pre-pr-claim/"
ALL_RESULT_FILE_NAMES_BY_REFERENCE_PREFIX: dict[str, str] = {
    "refs/heads/claude/pre-pr-record/": "pre-pr-record.json",
    "refs/heads/claude/pre-pr-findings/": "findings.md",
}
RESULT_TREE_ENTRY_TEMPLATE: str = r"100644 blob [0-9a-f]+\t{file_name}\x00"
FINDINGS_LINE_SEPARATOR: str = "\n"
GIT_FAILURE_MESSAGE: str = "Review gate: git command failed ({error}); refusing push.\n"
GIT_TIMEOUT_SECONDS: int = 15
PARTIAL_STATE_SUFFIX: str = ".tmp"
MAXIMUM_FINDINGS_CHARACTERS: int = 2000
PASSED_KEY: str = "passed"
REMOTE_TRACKING_NAMESPACE_TEMPLATE: str = "refs/remotes/{remote}/"
COMMAND_WORD_SEPARATOR: str = " "
BLOCKED_KEY: str = "blocked"
REFUSED_PUSH_NAME_TEMPLATE: str = "{branch_key}-{commit}-{remote_key}.refused"
BYPASS_ENVIRONMENT_VARIABLE: str = "CLAUDE_REVIEW_GATE_BYPASS"
MINIMUM_BYPASS_COMMIT_LENGTH: int = 7
SECOND_TRY_LABEL: str = "second try"
BYPASS_FLAG_LABEL: str = "bypass flag"
UNREVIEWED_LOG_NAME: str = "unreviewed.log"
ADDRESS_LOGIN_PATTERN: re.Pattern[str] = re.compile(r"(?<=//)[^/]*@")
ALL_DISABLED_PUSH_ADDRESSES: frozenset[str] = frozenset({"no_push", "nopush", "no-push", "disable", "disabled"})
_LOOPBACK_HOST: str = r"(?i:localhost|127\.0\.0\.1|\[::1\])"
NETWORK_REMOTE_PATTERN: re.Pattern[str] = re.compile(
    rf"(?:(?!file:)[A-Za-z][A-Za-z0-9+.-]*://|[^/\\:]{{2,}}:(?!//)|(?:[^/\\:@\s]+@)?\[[^/\\\]\s]+\]:(?!//)|file://(?!{_LOOPBACK_HOST}[/\\]|[A-Za-z]:)[^/\\]|file://(?:[/\\]{{2,}}|\\)(?!{_LOOPBACK_HOST}[/\\])[^/\\]|[/\\]{{2}}(?!{_LOOPBACK_HOST}[/\\])[^/\\])"
)
MARKER_PATTERN: re.Pattern[str] = re.compile(
    r"REVIEW-VERDICT (?P<branch_key>[0-9a-f]{16}) (?P<commit>[0-9a-f]{40,64}) blocking=(?P<blocking>\d+)"
)
REFUSAL_MESSAGE: str = (
    "Review gate: commit {commit} has no passing review ({rounds} of {limit} blocking rounds used on this branch).\n"
    "Spawn a reviewer subagent with the Agent tool, wait for it to finish, then push again. Give it this prompt:\n\n"
    "Review `{diff_command}` in {repository}. Report each blocking finding: a bug, a broken test, "
    "a security hole, or a broken repository rule. End your reply with this line, with the number of "
    "blocking findings in place of <count>:\n"
    "REVIEW-VERDICT {branch_key} {commit} blocking=<count>\n\n"
    + WORKING_PRINCIPLES_BLOCK
    + "\n\n"
    "Two ways through without a review: run the same push again, unless the remote has several "
    "push addresses, or set {bypass_variable} to the pushed "
    "commit for that one push, such as `{bypass_variable}={commit} git push`. Each is logged in {log_path}.\n"
)
UNREVIEWED_PUSH_MESSAGE: str = (
    "Review gate: {push} goes through without a passing review ({route}). Logged in {log_path}.\n"
)
BLOCKED_COMMIT_MESSAGE: str = "The review of this commit reported blocking findings. Fix them, commit, and have the new commit reviewed:\n{findings}\n"
LEFTOVERS_MESSAGE: str = (
    "Review gate: {limit} blocking rounds used on this branch, so the push goes through. "
    "Tell the user these findings are left over:\n{findings}\n"
)
