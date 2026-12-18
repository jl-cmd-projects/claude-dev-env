"""Constants for the short form and identifier detector.

Text a person reads spells out every short form and names things by what they
do. These patterns find what slips through::

    "PR 01a took 943s"        -> short-form: PR, time-unit: 943s
    "see `status_core.js`"    -> identifier: code-span
    ok: "Pull request 12646 took 943 seconds."

The allow list stays short and is reviewed with every change to it. A short
form outside it passes only after the text spells it out in parentheses, as
in "JSON (JavaScript Object Notation)". The never list cannot be defined that
way, because the reader asked for those words in full every time.
"""

from __future__ import annotations

import re

ALL_ALLOWED_SHORT_FORMS: frozenset[str] = frozenset({"AI", "AM", "PM"})

ALL_NEVER_DEFINED_SHORT_FORMS: frozenset[str] = frozenset({"CI", "ETA", "PR"})

ALL_ALLOWED_DOTTED_NAMES: frozenset[str] = frozenset({"Next.js", "Node.js"})

SHORT_FORM_PATTERN: re.Pattern[str] = re.compile(
    r"(?<![\w-])([A-Z][A-Z0-9]*[A-Z](?:s)?)(?![A-Za-z0-9_])"
)

SPELLED_AFTER_PATTERN: re.Pattern[str] = re.compile(
    r"(?<![\w-])([A-Z][A-Z0-9]*[A-Z](?:s)?)\s*\(\s*[A-Za-z][\w-]*(?:\s+[\w-]+)+\s*\)"
)

SPELLED_BEFORE_PATTERN: re.Pattern[str] = re.compile(
    r"[A-Za-z][\w-]*(?:\s+[A-Za-z][\w-]*)+\s*\(\s*([A-Z][A-Z0-9]*[A-Z](?:s)?)\s*\)"
)

TIME_UNIT_PATTERN: re.Pattern[str] = re.compile(
    r"(?<![\w.])\d+(?:\.\d+)?(?:[smhd]|ms|\s?(?:secs?|mins?|hrs?))(?![\w])"
)

CODE_SPAN_PATTERN: re.Pattern[str] = re.compile(r"`[^`\n]+`|<code>.*?</code>")

PATH_CANDIDATE_PATTERN: re.Pattern[str] = re.compile(
    r"(?<![\w/])(?:~|\.{1,2})?/?[\w.@-]+(?:/[\w.@-]+)+/?"
)

PATH_EXTENSION_PATTERN: re.Pattern[str] = re.compile(r"\.[A-Za-z][A-Za-z0-9]{0,4}/?$")

FILE_NAME_PATTERN: re.Pattern[str] = re.compile(
    r"(?<![\w/.-])[\w-]+\.(?:cfg|cjs|css|go|html|ini|js|json|jsx|md|mjs|ps1|py|pyi"
    r"|sh|sql|toml|ts|tsx|txt|ya?ml)(?![\w])"
)

SNAKE_CASE_PATTERN: re.Pattern[str] = re.compile(
    r"(?<![\w-])[A-Za-z0-9]+(?:_[A-Za-z0-9]+)+(?![\w-])"
)

HASH_PATTERN: re.Pattern[str] = re.compile(
    r"(?<![\w])(?=[0-9a-f]*[0-9])(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}(?![\w])"
)

NUMBER_SIGN_PATTERN: re.Pattern[str] = re.compile(r"(?<![\w&])#\d+(?![\w])")

CLOSING_KEYWORD_PATTERN: re.Pattern[str] = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#\d+(?![\w])", re.IGNORECASE
)

FENCE_PATTERN: re.Pattern[str] = re.compile(r"^\s*(?:```|~~~)")

FOLD_TAG_PATTERN: re.Pattern[str] = re.compile(
    r"<(?P<closing>/?)(?P<name>details|summary)\b[^>]*>", re.IGNORECASE
)

URL_PATTERN: re.Pattern[str] = re.compile(r"\b(?:https?|file)://[^\s)>\]]+")

LINK_TARGET_PATTERN: re.Pattern[str] = re.compile(r"\]\([^)]*\)")

HTML_TAG_PATTERN: re.Pattern[str] = re.compile(r"<[^>\n]+>")

BLANK_CHARACTER: str = " "
LINE_SEPARATOR: str = "\n"
MINIMUM_BARE_PATH_SLASH_COUNT: int = 2
MINIMUM_PLURAL_SHORT_FORM_LENGTH: int = 3
ALL_PATH_LEAD_CHARACTERS: tuple[str, ...] = ("/", "~", ".")
OPEN_FOLD_ATTRIBUTE: str = "open"
SUMMARY_TAG_NAME: str = "summary"

SHORT_FORM_RULE: str = "short-form"
TIME_UNIT_RULE: str = "time-unit"
IDENTIFIER_RULE: str = "identifier"

CODE_SPAN_KIND: str = "code-span"
PATH_KIND: str = "path"
FILE_NAME_KIND: str = "file-name"
SNAKE_CASE_KIND: str = "snake-case-name"
HASH_KIND: str = "hash"
NUMBER_SIGN_KIND: str = "number-sign"
