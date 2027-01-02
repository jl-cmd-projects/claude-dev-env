"""Constants for the single-source working principles loader and CLI."""

from __future__ import annotations

import re

PRINCIPLES_FILENAME = "principles.md"
PRINCIPLES_HEADING = "## Working principles"
ALL_SHARED_RELATIVE_PARTS = ("_shared", "prompt-principles")
CLAUDE_DEV_ENV_ROOT_ENV = "CLAUDE_DEV_ENV_ROOT"
CLAUDE_CONFIG_DIR_ENV = "CLAUDE_CONFIG_DIR"
DEFAULT_CLAUDE_DIR_NAME = ".claude"
UTF8_ENCODING = "utf-8"
NEWLINE = "\n"
PARAGRAPH_BREAK = "\n\n"
BULLET_PREFIX = "- "
WHITESPACE_PATTERN = re.compile(r"\s+")
PRINCIPLES_SECTION_PATTERN = re.compile(
    r"(?:^|\n)#{1,6}[ \t]+working principles[ \t]*\n(?:(?!^#{1,6}[ \t]+\S|^[ \t]*</details>).)*(?:\n|$)",
    re.IGNORECASE | re.MULTILINE | re.DOTALL,
)
SUCCESS_EXIT_CODE = 0
FAILURE_EXIT_CODE = 1
MISSING_PRINCIPLES_MESSAGE = "Missing or outdated Working principles block."
