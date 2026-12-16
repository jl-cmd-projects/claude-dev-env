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
    " Write a body file in an earlier call and pass its literal path."
)
READ_SECONDS = 5
ORIGIN_REMOTE = "origin"
CURRENT_HEAD = "HEAD"
ALL_DEFAULT_BASES = ("HEAD", "main")
HEAD_OWNER_SEPARATOR = ":"
ALL_REMOTE_WORDS = ("git", "config", "--get-regexp", r"^remote\..*\.(url|gh-resolved)$")
ALL_CURRENT_BRANCH_WORDS = ("git", "branch", "--show-current")
ALL_TOP_FOLDER_WORDS = ("git", "rev-parse", "--show-toplevel")
ALL_NUMSTAT_WORDS = ("git", "diff", "--numstat", "-z", "-M")
ALL_GENERATED_CHECK_WORDS = ("git", "check-attr", "-z", "--stdin", "linguist-generated")
ALL_GENERATED_VALUES = frozenset({"set", "true"})
FIELD_END = "\0"
COLUMN_SEPARATOR = "\t"
COUNT_COLUMNS = 2
NAME_SEPARATOR = "/"
GH_DEFAULT_REMOTE_END = ".gh-resolved base"
URL_END_PATTERN = re.compile(r"\.git$", re.MULTILINE)
URL_REPOSITORY_PATTERN = re.compile(r"[^/]+/[^/]+(?=/pull/)")
BINARY_COUNT = "-"
LOCK_FILE_PATTERN = re.compile(
    r"(^|/)([^/]+\.lock|package-lock\.json|npm-shrinkwrap\.json|pnpm-lock\.yaml|go\.sum)$"
)
ALL_READY_WORDS = ["pr", "ready"]
ALL_WORKFLOW_RUN_WORDS = ["workflow", "run"]
ALL_OPENING_INPUT_NAMES = frozenset({"head", "title"})
FIELD_OPTION_PATTERN = re.compile(r"^--(?:raw-)?field=")
UNDO_OPTION = "--undo"
REDIRECT_PATTERN = re.compile(r"\s[\d&]?>+&?\s*[^\s)\"']+")
WINDOWS_PLATFORM = "win32"
GIT_BASH_DRIVE_PATTERN = re.compile(r"(?<![\w./:~-])/([a-zA-Z])/")
GIT_BASH_TEMPORARY_PATTERN = re.compile(r"(?<![\w./:~-])/tmp(?=/)")
SWITCH_PATTERN = re.compile(r"\bgit (?:switch|checkout) (?:-\w )?(\w[^\s;&|]*)(?![^\s;&|]| -- )")
BODY_FILE_PATTERN = re.compile(r"[^\s'\"=@()]+\.(?:md|txt)\b")
JSON_OBJECT_START = "{"
ALL_VIEW_WORDS = ("gh", "pr", "view")
ALL_VIEW_JSON_WORDS = ("--json", "url,baseRefName,headRefName,body,files,additions,deletions")
UNLISTED_NAME = "files past the ones GitHub lists"
ALL_VIEWED_KEYS = ("baseRefName", "headRefName", "body")
ALL_DEFAULT_BRANCH_WORDS = [
    "gh",
    "repo",
    "view",
    "--json",
    "defaultBranchRef",
    "--jq",
    ".defaultBranchRef.name",
]
