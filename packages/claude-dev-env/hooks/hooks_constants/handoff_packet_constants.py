"""Constants for handoff_packet.py and handoff_packet_gate.py."""

from __future__ import annotations

import re
from pathlib import Path

UTF8_ENCODING = "utf-8"
NEWLINE = "\n"
PARAGRAPH_BREAK = "\n\n"
NUL_CHARACTER = "\x00"
BACKTICK = "`"
MINIMUM_FENCE_LENGTH = 3
FENCE_INFO = "text"

FOLD_SUMMARY_PATTERN = re.compile(
    r"<summary>\s*(?:<[^>]+>|[*_`])*\s*full detail\s*(?:<[^>]+>|[*_`])*\s*</summary>",
    re.IGNORECASE,
)
FOLD_CLOSE_PATTERN = re.compile(r"^[ \t]*</details>[ \t]*$", re.MULTILINE)
HANDOFF_FILE_NAME_WORD = "handoff"

APPENDIX_HEADING = "## Full contents of files referred to"
APPENDIX_HEADING_PATTERN = re.compile(
    r"^#{1,6}[ \t]+full contents of files referred to[ \t]*$", re.IGNORECASE | re.MULTILINE
)
APPENDIX_END_PATTERN = re.compile(r"^(?:#{1,2}[ \t]+\S|[ \t]*</details>)", re.MULTILINE)
ENTRY_PATTERN = re.compile(
    r"^###[ \t]+`?(?P<path>[^`\n]+?)`?[ \t]*\n+"
    r"(?P<fence>`{3,})[^\n]*\n(?P<body>.*?)\n?(?P=fence)[ \t]*$",
    re.MULTILINE | re.DOTALL,
)
ENTRY_HEADING_TEMPLATE = "### `{path}`"

PATH_CHARACTER_CLASS = r"[^\s`'\"<>()\[\]{}|,;*]"
ABSOLUTE_PATH_PATTERN = re.compile(
    r"(?<![\w/.:~$%-])"
    r"(?P<path>"
    r"/(?:mnt|tmp|home|root|Users|workspace|private/tmp|var/folders|var/tmp)/"
    + PATH_CHARACTER_CLASS
    + r"+"
    r"|~/" + PATH_CHARACTER_CLASS + r"+"
    r"|\$HOME/" + PATH_CHARACTER_CLASS + r"+"
    r"|[A-Za-z]:[\\/]" + PATH_CHARACTER_CLASS + r"+"
    r")"
)
RELATIVE_PATH_PATTERN = re.compile(
    r"(?<![\w/.:~$%@-])"
    r"(?P<path>(?:\./)?\.?[\w-][\w.-]*(?:/[\w.-]*)+|\./[\w.-]+)"
)
TRAILING_PATH_PUNCTUATION = ".:!?"
ALL_HOME_PREFIXES = ("~/", "$HOME/")

ALL_LOCAL_ROOT_TEXTS = ("/mnt/project-files",)
ALL_INSTALLED_TOOL_RELATIVE_ROOTS = (
    Path(".claude/hooks"),
    Path(".claude/scripts"),
    Path(".claude/skills"),
    Path(".claude/rules"),
    Path(".claude/commands"),
    Path(".claude/plugins"),
    Path(".claude/_shared"),
    Path(".agents/skills"),
    Path(".codex/skills"),
)
GIT_DIRECTORY_NAME = ".git"

MAXIMUM_FILE_BYTES = 200_000
MAXIMUM_PACKET_BYTES = 1_000_000
MAXIMUM_DIRECTORY_FILES = 100

NOT_INLINED_KIND = "not_inlined"
STALE_KIND = "stale_contents"
IN_CHECKOUT_KIND = "in_checkout"
TOO_LARGE_KIND = "too_large"
BINARY_KIND = "binary"
TOO_MANY_FILES_KIND = "too_many_files"
MISSING_PRINCIPLES_KIND = "missing_principles"
PRINCIPLES_PATH_LABEL = "(working principles)"

FINDING_LINE_TEMPLATE = "- {path}: {explanation}"
EXPLANATION_BY_KIND = {
    NOT_INLINED_KIND: "the file sits only on this machine and its contents are not in the handoff",
    STALE_KIND: "the copy in the handoff no longer matches the file",
    IN_CHECKOUT_KIND: (
        "it is inside a git checkout; commit and push it, then name the repository,"
        " branch and repository path instead of this machine's path"
    ),
    TOO_LARGE_KIND: (
        "it is too large to inline; commit and push it to a branch and name the"
        " repository, branch and path instead"
    ),
    BINARY_KIND: (
        "it is not text; commit and push it to a branch and name the repository,"
        " branch and path instead"
    ),
    TOO_MANY_FILES_KIND: (
        "the folder holds more files than a handoff can carry; push them to a branch"
        " and name the repository, branch and path instead"
    ),
    MISSING_PRINCIPLES_KIND: (
        "the handoff lacks the current Working principles block; run handoff_packet.py build"
        " to inject it from _shared/prompt-principles/principles.md"
    ),
}

BUILD_COMMAND = (
    "python3 ~/.claude/hooks/blocking/handoff_packet.py build <draft.md> -o <handoff.md>"
)
DENY_REASON_TEMPLATE = (
    "This handoff names files that only exist on this machine, so the next session"
    " cannot open them:\n{findings}\n"
    "Write the handoff to a draft file, then run `"
    + BUILD_COMMAND
    + "`. It copies the full contents of every such file into the handoff's"
    " 'Full contents of files referred to' section. Send the built file's text"
    " whole. For a finding the builder refuses, push the file to a branch and name"
    " the branch and repository path instead."
)
BUILD_REFUSAL_TEMPLATE = "handoff_packet: cannot build the packet:\n{findings}\n"
CHECK_FAILURE_TEMPLATE = "handoff_packet: the handoff is not self-contained:\n{findings}\n"
PACKET_TOO_LARGE_MESSAGE = (
    "the inlined files come to {size} bytes, over the {limit}-byte packet limit;"
    " push the largest files to a branch and name the branch and path instead"
)
PACKET_TOO_LARGE_PATH = "(all files)"

BUILD_ACTION = "build"
CHECK_ACTION = "check"
OUTPUT_OPTION = "-o"
OUTPUT_LONG_OPTION = "--output"
SUCCESS_EXIT_CODE = 0
FAILURE_EXIT_CODE = 1

TOOL_NAME_KEY = "tool_name"
TOOL_INPUT_KEY = "tool_input"
FILE_PATH_KEY = "file_path"
CONTENT_KEY = "content"
OLD_STRING_KEY = "old_string"
NEW_STRING_KEY = "new_string"
REPLACE_ALL_KEY = "replace_all"
EDITS_KEY = "edits"
FILES_KEY = "files"
WRITE_TOOL_NAME = "Write"
EDIT_TOOL_NAME = "Edit"
MULTI_EDIT_TOOL_NAME = "MultiEdit"
SEND_USER_FILE_TOOL_NAME = "SendUserFile"
ALL_SENT_FILE_SUFFIXES = (".md", ".markdown", ".txt")
HOOK_EVENT_NAME = "PreToolUse"
DENY_DECISION = "deny"
GATE_EVENT_NAME = "PreToolUse"
