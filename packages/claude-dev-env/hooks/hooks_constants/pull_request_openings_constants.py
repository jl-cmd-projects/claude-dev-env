"""Constants for reading the pull request a tool call opens."""

import re

READ_SECONDS = 5
WINDOWS_PLATFORM = "win32"
GIT_BASH_DRIVE_PATTERN = re.compile(r"(?<![\w./:~-])/([a-zA-Z])/")
GIT_BASH_TEMPORARY_PATTERN = re.compile(r"(?<![\w./:~-])/tmp(?=/)")
BODY_FILE_PATTERN = re.compile(r"[^\s'\"=@()]+\.(?:md|txt)\b")
FILE_SEPARATOR = "\0"
NAME_SEPARATOR = "/"
WORD_SEPARATOR = " "
EXPANSION_PATTERN = re.compile(r"\s*(?:\$[\w({]|@\S+$)")
SWITCH_PATTERN = re.compile(
    r"git (?:switch|checkout) (?:-[cCbB] (\w\S*)(?: \S+)?|(\w\S*))(?: \d?>\S+)*"
)
ALL_SHOW_REF_WORDS = ("git", "show-ref")
ALL_HELP_OPTIONS = frozenset({"--help", "-h"})
ALL_FIELD_NAMES = ("base", "head", "title", "body")
ALL_WORKFLOW_RUN_WORDS = ["workflow", "run"]
ALL_OPENING_INPUT_NAMES = frozenset({"head", "title"})
FIELD_OPTION_PATTERN = re.compile(r"^--(?:raw-)?field=")
ALL_REMOTE_WORDS = ("git", "config", "--get-regexp", r"^remote\..*\.(url|gh-resolved)$")
URL_END_PATTERN = re.compile(r"\.git$", re.MULTILINE)
GH_DEFAULT_REMOTE_END = ".gh-resolved base"
ORIGIN_REMOTE = "origin"
ALL_DEFAULT_BASES = ("HEAD", "main")
HEAD_OWNER_SEPARATOR = ":"
