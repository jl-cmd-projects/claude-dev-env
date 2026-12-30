"""Constants for the pull request size and base check."""

import re

TARGET_LINE_COUNT = 400
ALL_TRUNK_NAMES = frozenset({"", "main", "master"})
RELEASE_BRANCH_PREFIX = "release-please--branches--"
SIZE_REASON_PATTERN = re.compile(r'\bover\s+400\s+lines\s+because\b[\s:*_`"([]*\w', re.IGNORECASE)
BASE_REASON_PATTERN = re.compile(
    r'\bbase\s+is\s+not\s+main\s+because\b[\s:*_`"([]*\w', re.IGNORECASE
)
OVERSIZE_REASON_TEMPLATE = (
    "This pull request changes {line_count} lines, and the target is 400 or fewer."
    " Split it: give each functional item its own branch with `git switch -c <next-branch> origin/main`"
    " and its own pull request, as ~/.claude/docs/rule-guides/direct-to-main.md describes."
    " When no split leaves each part working on its own, add one line to the body,"
    " `Over 400 lines because <reason>`. Write a body file in an earlier call and pass its literal path."
)
OTHER_BASE_REASON_TEMPLATE = (
    "This pull request targets {base}, and each pull request targets main."
    " Merge {base} first, then base this one on the updated main."
    " When that cannot work, add one line to the body, `Base is not main because <reason>`."
    " A stack also says `Slice <k> of <n> of <plan link>: <scope>`."
    " Write a body file in an earlier call and pass its literal path."
)
UNMEASURED_REASON = (
    "The check could not measure the size of this pull request, because git cannot compare its head"
    " with the target branch in this checkout."
    " Add and fetch a remote for the target repository, for example"
    " `git remote add upstream https://github.com/<owner>/<name>.git && git fetch upstream`,"
    " push the head branch, then try again."
    " When the pull request is over 400 lines on purpose, add one line to the body,"
    " `Over 400 lines because <reason>`. Write a body file in an earlier call and pass its literal path."
)
SLICE_LINE_PATTERN = re.compile(
    r"[ \t]*(?:[-*+][ \t]+)?\**slice[ \t]+\d+[ \t]+of[ \t]+(?P<count>[2-9]\d*|1\d+)\b", re.IGNORECASE
)
UNCLEANED_STACK_REASON_TEMPLATE = (
    "{head} is one of {count} pull requests in a stack, and no combined cleanup covers it."
    " Before the first one opens, merge every branch of the stack into one combined branch on origin/main,"
    " run /cleanup there, and write its record with"
    " `python3 ~/.claude/hooks/git-hooks/cleanup_push_gate.py write-record`."
    " Put each fix on the branch it belongs to, then run"
    " `python3 ~/.claude/hooks/git-hooks/stack_cleanup.py record --combined <combined branch> <every branch>`."
)
UNREAD_HEAD_REASON = (
    "The body names a stack slice, and the check cannot read a head written as a shell variable."
    " Write the branch name in the command."
)
FOLD_START = "<details"
ALL_STACK_SCRIPT_PARTS = ("git-hooks", "stack_cleanup.py")
ALL_STACK_CHECK_WORDS = ("check", "--count")
HEAD_OWNER_SEPARATOR = ":"
ALL_CURRENT_BRANCH_WORDS = ("git", "branch", "--show-current")
ALL_TOP_FOLDER_WORDS = ("git", "rev-parse", "--show-toplevel")
ALL_NUMSTAT_WORDS = ("git", "diff", "--numstat", "-z", "-M")
ALL_ATTRIBUTE_CHECK_WORDS = ("git", "check-attr", "-z", "--stdin")
SOURCE_OPTION_TEMPLATE = "--source={tree}"
GENERATED_ATTRIBUTE = "linguist-generated"
ALL_GENERATED_VALUES = frozenset({"set", "true"})
FIELD_END = "\0"
COLUMN_SEPARATOR = "\t"
COUNT_COLUMNS = 2
URL_REPOSITORY_PATTERN = re.compile(r"[^/]+/[^/]+(?=/pull/)")
BINARY_COUNT = "-"
LOCK_FILE_PATTERN = re.compile(
    r"(^|/)([^/]+\.lock|package-lock\.json|npm-shrinkwrap\.json|pnpm-lock\.yaml|go\.sum)$"
)
ALL_READY_WORDS = ["pr", "ready"]
UNDO_OPTION = "--undo"
REDIRECT_PATTERN = re.compile(r"\s[\d&]?>+&?\s*[^\s)\"']+")
JSON_OBJECT_START = "{"
ALL_VIEW_WORDS = ("gh", "pr", "view")
ALL_VIEW_JSON_WORDS = ("--json", "url,baseRefName,headRefName,body,files,additions,deletions")
UNLISTED_NAME = "files past the ones GitHub lists"
ALL_VIEWED_KEYS = ("baseRefName", "headRefName", "body")
ALL_DEFAULT_BRANCH_WORDS = ("gh", "repo", "view", "--json", "defaultBranchRef")
DEFAULT_BRANCH_TEXT_TEMPLATE = '"name":"{base}"'
ALL_ORIGIN_URL_WORDS = ("git", "config", "--get", "remote.origin.url")
ALL_WORKTREE_IDENTITY_WORDS = (
    "git",
    "rev-parse",
    "--path-format=absolute",
    "--show-toplevel",
    "--git-common-dir",
    "--symbolic-full-name",
    "HEAD",
)
WORKTREE_IDENTITY_LINE_COUNT = 3
ALL_WORKTREE_LIST_WORDS = ("git", "worktree", "list", "--porcelain", "-z")
WORKTREE_PATH_PREFIX = "worktree "
RECORD_END = "\0\0"
BRANCH_REF_PREFIX = "refs/heads/"
WORKTREE_BRANCH_PREFIX = "branch " + BRANCH_REF_PREFIX
HIDDEN_NAME_PREFIX = "."
GITHUB_REMOTE_PATTERN = re.compile(
    r"(?:https?://(?:[^/\s@]+@)?github\.com/|"
    r"ssh://(?:[^/\s@]+@)?(?:github\.com|ssh\.github\.com:443)/|"
    r"[^/\s@:]+@github\.com:)"
    r"(?P<repository>[\w.-]+/[\w.-]+?)(?:\.git)?/?",
    re.IGNORECASE | re.ASCII,
)
