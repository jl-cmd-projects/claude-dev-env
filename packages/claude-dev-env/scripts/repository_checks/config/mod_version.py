"""Constants for the check that gives each set of mod files its own version number."""

from __future__ import annotations

import re

MOD_MANIFEST_PATTERN = re.compile(r"(packages/[^/]+)/\.claude-plugin/plugin\.json")
MODS_FOLDER = "packages"
MANIFEST_RELATIVE_PATH = ".claude-plugin/plugin.json"
VERSION_KEY = "version"
ALL_UNSHIPPED_PATHSPECS = (
    ":(exclude,glob){mod}/e2e/**",
    ":(exclude,glob){mod}/tests/**",
    *(
        f":(exclude,glob){{mod}}/**/*.test.{each_extension}"
        for each_extension in ("ts", "tsx", "js", "mjs", "cjs")
    ),
    ":(exclude){mod}/README.md",
    ":(exclude){mod}/LICENSE",
)
HEAD_REVISION = "HEAD"
ALL_MOD_HISTORY_ARGUMENTS = ("rev-list", "--full-history", HEAD_REVISION)
BRANCH_POINT_RANGE_TEMPLATE = "HEAD...{branch}"
BRANCH_POINT_MARK = "^"
REV_PARSE_ARGUMENT = "rev-parse"
PREVIEW_BRANCHES_ARGUMENT = "--glob=refs/remotes/*preview*"
ALL_MAIN_BRANCH_ARGUMENTS = (
    "for-each-ref",
    "--format=%(refname)",
    "refs/remotes/origin/main",
)
ALL_CHANGED_FILES_ARGUMENTS = ("diff", "--name-only", "-z")
ALL_SHALLOW_ARGUMENTS = (REV_PARSE_ARGUMENT, "--is-shallow-repository")
SHALLOW_ANSWER = "true"
ALL_LISTED_FILE_ARGUMENTS = ("ls-tree", "--name-only")
ALL_HEAD_FILES_ARGUMENTS = (
    *ALL_LISTED_FILE_ARGUMENTS,
    "-r",
    "-z",
    HEAD_REVISION,
    f"{MODS_FOLDER}/",
)
SHOW_ARGUMENT = "show"
PATHS_SEPARATOR = "--"
SHORT_COMMIT_LENGTH = 9

REUSED_VERSION_MESSAGE_TEMPLATE = (
    "defect: version {version} already names other files at commit {commit} "
    "(first difference: {changed_file}); Claude Code keeps an installed copy while "
    "the number stays the same, so commit a higher version in {manifest}, in "
    ".claude-plugin/marketplace.json and in the mod's package.json if it has one"
)
MISSING_VERSION_MESSAGE = (
    "defect: this file holds no version that can be read, so give it one"
)
SHALLOW_MESSAGE = (
    "defect: this checkout holds only part of the history, so an earlier use of a version "
    "number can be missed; run git fetch --unshallow, then run this check again"
)
