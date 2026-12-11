"""Configuration constants for the stack command."""

CHILD_BRANCH_SEPARATOR = "-"
FIRST_LEVEL_POSITION = 1
DEFAULT_REMOTE_NAME = "origin"
DEFAULT_TRUNK_NAME = "main"
DEFAULT_HEAD_REVISION = "HEAD"
BRANCH_REF_PREFIX = "refs/heads/"

STACK_BLOCK_START_MARKER = "<!-- cde-stack:start -->"
STACK_BLOCK_END_MARKER = "<!-- cde-stack:end -->"
STACK_BLOCK_HEADING = "## Stack"
STACK_BLOCK_SUMMARY_TEMPLATE = (
    "Level {position} of {level_count}. This pull request merges into `{base_branch}`, "
    "so its diff holds this level alone."
)
STACK_TABLE_HEADER = "| Level | Branch | Pull request | Lines |"
STACK_TABLE_DIVIDER = "|---|---|---|---|"
STACK_TABLE_ROW_TEMPLATE = "| {position} | `{branch}` | {pull_request} | {line_count} |"
THIS_PULL_REQUEST_LABEL = "this pull request"
NOT_OPEN_LABEL = "not open yet"
PULL_REQUEST_REFERENCE_TEMPLATE = "#{number}"
BODY_BLOCK_SEPARATOR = "\n\n"
LINE_SEPARATOR = "\n"
COMMIT_LIST_ITEM_TEMPLATE = "- {subject}"
BODY_FILE_NAME_TEMPLATE = "level-{position}.md"
BODY_FILE_ENCODING = "utf-8"
BODY_FILE_ARGUMENT_SEPARATOR = "="

COMMIT_FIELD_SEPARATOR = "\x00"
COMMIT_FORMAT = "--format=%s%x00%b"
NUMSTAT_COLUMN_SEPARATOR = "\t"
BINARY_NUMSTAT_MARKER = "-"
PUSH_NEGOTIATE_OPTION = "push.negotiate=true"

PULLS_ENDPOINT_TEMPLATE = "repos/{repository}/pulls"
PULL_ENDPOINT_TEMPLATE = "repos/{repository}/pulls/{number}"
OPEN_PULLS_ON_HEAD_ENDPOINT_TEMPLATE = (
    "repos/{repository}/pulls?head={owner}:{branch}&state=open&per_page=100"
)
REPOSITORY_OWNER_SEPARATOR = "/"

ACTION_CREATED = "created"
ACTION_UNCHANGED = "unchanged"
ACTION_FAST_FORWARDED = "fast-forwarded"
ACTION_REWRITTEN = "rewritten"
ACTION_OPENED = "opened"
ACTION_PRINTED = "printed"
ACTION_RETARGETED = "retargeted"
ACTION_FOUND = "found"

EXIT_REFUSED = 1
EXIT_COMMAND_FAILED = 2
JSON_INDENT = 2

EMPTY_SERIES_MESSAGE = "No commits between {base} and {head}, so there is nothing to stack.\n"
MERGE_COMMIT_MESSAGE = (
    "The series holds merge commit {sha}. Rebase it into a straight line of commits first.\n"
)
STRAY_CUT_MESSAGE = "Cut {revision} is not a commit of the series between {base} and {head}.\n"
DIVERGED_BRANCH_MESSAGE = (
    "{branch} on {remote} holds commits this level does not, so a push would drop them. "
    "Pass --rewrite to replace it, with a lease on {remote_sha}.\n"
)
BODY_FILE_ARGUMENT_MESSAGE = "--body-file takes LEVEL=PATH, such as 2=level-2.md, not {argument}.\n"
BODY_FILE_LEVEL_MESSAGE = "--body-file names level {position}, and the stack has {level_count} levels.\n"
PRINT_OPEN_NEEDS_DIRECTORY_MESSAGE = "--print-open needs --body-directory to hold the body files.\n"
COMMAND_FAILED_MESSAGE = "Command failed with exit {exit_code}: {command}\n{stderr}\n"
UNREADABLE_PULL_REQUEST_MESSAGE = "GitHub returned a pull request this command cannot read: {text}\n"
