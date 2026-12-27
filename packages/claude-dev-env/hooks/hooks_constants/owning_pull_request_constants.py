"""Constants for the note that names the open pull requests already holding a new one's files."""

import re

NOTE_SECONDS = 15
LIST_SECONDS = 12
READ_SECONDS = 14
OPENING_WORD_PATTERN = re.compile(r"create|workflow|dispatch|(?:\b|\\[nrt])new\b", re.IGNORECASE)
ALL_CHANGED_PATH_WORDS = ("git", "diff", "--name-status", "--find-renames", "--no-relative", "-z")
REPOSITORY_SLUG_PATTERN = re.compile(r"[\w.-]+/[\w.-]+")
RENAMED_STATUS_LETTER = "R"
ALL_OPEN_LIST_WORDS = (
    "gh",
    "pr",
    "list",
    "--state",
    "open",
    "--limit",
    "100",
    "--json",
    "number,headRefName,baseRefName,headRefOid,isCrossRepository,files",
)
ALL_LIST_ORDERS = ((), ("--search", "sort:updated-desc"), ("--search", "sort:created-asc"))
ALL_VERIFY_COMMIT_WORDS = ("git", "rev-parse", "--verify", "--quiet")
COMMIT_SUFFIX = "^{commit}"
LISTED_FILES_CAP = 100
CURRENT_REPOSITORY_PLACEHOLDER = "{owner}/{repo}"
FILES_ROUTE_TEMPLATE = "repos/{repository}/pulls/{number}/files?per_page=100"
ALL_FILES_WORDS = ("gh", "api", "--paginate")
ALL_FILES_FILTER_WORDS = ("--jq", ".[] | .filename, (.previous_filename // empty)")
ALL_RECENT_COMMIT_WORDS = ("git", "rev-list", "--max-count=1000")
ALL_ORIGIN_TIP_WORDS = ("git", "for-each-ref", "--format=%(objectname)")
ORIGIN_REF_PREFIX = "refs/remotes/origin/"
HELD_SHARE_DIVISOR = 2
MOST_OWNERS_NAMED = 3
NAME_SEPARATOR = ", "
OWNER_TEMPLATE = "#{number} ({held_count} of {path_count})"
OWNER_NOTE_TEMPLATE = (
    "Open pull requests already change most of the files in this new one: {owners}."
    " If this is the same piece of work, put the change on that pull request's branch"
    " and close the new one. If it is a separate slice, go on."
    " Guide: ~/.claude/docs/rule-guides/fault-reports.md."
)
