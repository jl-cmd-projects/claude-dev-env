"""Constants for the pull request size and base check."""

import re

TARGET_LINE_COUNT = 400
TARGET_BASE = "main"
ALL_TRUNK_NAMES = frozenset({TARGET_BASE, "master"})
RELEASE_BRANCH_PREFIX = "release-please--branches--"
SIZE_REASON_PATTERN = re.compile(r"\bover 400 lines because\s+\w", re.IGNORECASE)
BASE_REASON_PATTERN = re.compile(r"\bbase is not main because\s+\w", re.IGNORECASE)
OVERSIZE_REASON_TEMPLATE = (
    "This pull request changes {line_count} lines against {base}, and the target is 400 or fewer."
    " Split it: give each functional item its own branch with `git switch -c <next-branch> origin/main`"
    " and its own pull request, as ~/.claude/docs/rule-guides/direct-to-main.md describes."
    " When no split leaves each part working on its own, add one line to the body,"
    " `Over 400 lines because <reason>`, and run the same call again."
)
OTHER_BASE_REASON_TEMPLATE = (
    "This pull request targets {base}, and each pull request targets main."
    " Merge {base} first, then base this one on the updated main."
    " When that cannot work, add one line to the body, `Base is not main because <reason>`,"
    " and run the same call again."
)
BODY_FILE_SENTENCE = " Pass the body with --body-file and a full path, so this check can read it."
READ_TIMEOUT_SECONDS = 5
ORIGIN_REFERENCE_PREFIX = "origin/"
CURRENT_HEAD_REFERENCE = "@"
HEAD_OWNER_SEPARATOR = ":"
ALL_DEFAULT_BRANCH_WORDS = ("git", "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
ALL_COMMIT_CHECK_WORDS = ("git", "rev-parse", "--verify", "--quiet")
COMMIT_SUFFIX = "^{commit}"
ALL_NUMSTAT_WORDS = ("git", "diff", "--numstat", "-z", "-M")
ALL_GENERATED_CHECK_WORDS = ("git", "check-attr", "-z", "--stdin", "linguist-generated")
ALL_GENERATED_VALUES = frozenset({"set", "true"})
FIELD_END = "\0"
COLUMN_SEPARATOR = "\t"
BINARY_COUNT = "-"
LOCK_FILE_SUFFIX = ".lock"
ALL_LOCK_FILE_NAMES = frozenset(
    {"package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "bun.lockb", "go.sum"}
)
ALL_BASE_OPTIONS = frozenset({"-B", "--base"})
ALL_HEAD_OPTIONS = frozenset({"-H", "--head"})
ALL_READY_WORDS = ["pr", "ready"]
ALL_WORKFLOW_RUN_WORDS = ["workflow", "run"]
ALL_OPENING_INPUT_NAMES = frozenset({"head", "title"})
UNDO_OPTION = "--undo"
ALL_VIEW_WORDS = ("gh", "pr", "view")
ALL_VIEW_JSON_WORDS = ("--json", "baseRefName,headRefName,body,files")
