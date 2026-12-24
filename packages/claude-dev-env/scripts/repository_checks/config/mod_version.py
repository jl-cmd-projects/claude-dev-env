"""Constants for the check that gives each set of mod files its own version number."""

from __future__ import annotations

import re

MOD_MANIFEST_PATTERN = re.compile(r"(packages/[^/]+)/\.claude-plugin/plugin\.json")
MANIFEST_RELATIVE_PATH = ".claude-plugin/plugin.json"
VERSION_KEY = "version"
ALL_UNSHIPPED_PATHSPECS = (
    ":(exclude,glob){mod}/e2e/**",
    ":(exclude,glob){mod}/tests/**",
    ":(exclude,glob){mod}/**/*.test.*",
    ":(exclude){mod}/README.md",
    ":(exclude){mod}/LICENSE",
)
ALL_MOD_HISTORY_ARGUMENTS = ("log", "--full-history", "--format=%H", "--")
ALL_CHANGED_FILES_ARGUMENTS = ("diff", "--name-only", "-z")
ALL_LISTED_FILE_ARGUMENTS = ("ls-tree", "--name-only")
SHOW_ARGUMENT = "show"
PATHS_SEPARATOR = "--"
SHORT_COMMIT_LENGTH = 9

REUSED_VERSION_MESSAGE_TEMPLATE = (
    "version {version} already names other files at commit {commit} "
    "(first difference: {changed_file}); Claude Code keeps an installed copy while "
    "the number stays the same, so raise version in {manifest} and in "
    ".claude-plugin/marketplace.json"
)
