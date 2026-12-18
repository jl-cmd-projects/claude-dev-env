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

ALL_ALLOWED_SHORT_FORMS: frozenset[str] = frozenset({"AI", "AM", "OK", "PM"})

ALL_NEVER_DEFINED_SHORT_FORMS: frozenset[str] = frozenset({"CI", "ETA", "PR"})

ALL_ALLOWED_DOTTED_NAMES: frozenset[str] = frozenset({"Next.js", "Node.js"})

SHORT_FORM_PATTERN: re.Pattern[str] = re.compile(
    r"(?<![\w-])(?P<short>[A-Z][A-Z0-9]+s?)(?![A-Za-z0-9_])"
)

SPELLED_AFTER_PATTERN: re.Pattern[str] = re.compile(
    r"(?<![\w-])(?P<short>[A-Z][A-Z0-9]+s?)\s*\(\s*"
    r"(?P<words>[A-Za-z][\w-]*(?:\s+[A-Za-z][\w-]*){1,9})\s*\)"
)

SPELLED_BEFORE_PATTERN: re.Pattern[str] = re.compile(
    r"(?<![\w-])(?P<words>[A-Za-z][\w-]*(?:\s+[A-Za-z][\w-]*){1,9})\s*\(\s*"
    r"(?P<short>[A-Z][A-Z0-9]+s?)\s*\)"
)

ALL_SKIPPABLE_EXPANSION_WORDS: frozenset[str] = frozenset(
    {"a", "an", "and", "by", "for", "in", "of", "on", "the", "to", "with"}
)

WORD_PART_SEPARATOR_PATTERN: re.Pattern[str] = re.compile(r"[\s-]+")

REPEATED_LETTER_PATTERN: re.Pattern[str] = re.compile(r"(?P<letter>[A-Z])(?P<count>[2-9])")

NON_LETTER_PATTERN: re.Pattern[str] = re.compile(r"[^A-Z]")

MINIMUM_EXPANSION_WORD_COUNT: int = 2

MAXIMUM_EXPANSION_LETTER_COUNT: int = 12

DECADE_PATTERN: re.Pattern[str] = re.compile(r"(?:1[5-9]|20)\d0s")

DURATION_NOUN_AFTER_PATTERN: re.Pattern[str] = re.compile(
    r"^[\s-]+(?:baseline|budget|cap|deadline|delay|limit|mark|run|timeout|wait|window)s?\b",
    re.IGNORECASE,
)

DECADE_LEAD_PATTERN: re.Pattern[str] = re.compile(
    r"\b(?:the|early|mid|late)[\s-]+$", re.IGNORECASE
)

DECADE_LEAD_WINDOW: int = 12

TIME_UNIT_PATTERN: re.Pattern[str] = re.compile(
    r"(?<![\w.$\u20ac\u00a3])\d+(?:\.\d+)?"
    r"(?:ms|[smh]|\s[smh](?![\w'])|\s?(?:secs?|mins?|hrs?))(?![\w])"
)

CODE_SPAN_PATTERN: re.Pattern[str] = re.compile(r"`[^`\n]+`|<code>.*?</code>")

PATH_CANDIDATE_PATTERN: re.Pattern[str] = re.compile(
    r"(?<![\w/.@-])(?:(?:~|\.{1,2})?/[\w.@-]+(?:/[\w.@-]+)*|[\w.@-]+(?:/[\w.@-]+)+)/?"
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

NUMBER_SIGN_PATTERN: re.Pattern[str] = re.compile(r"(?<![\w&])#\d{2,}(?![\w])")

CLOSING_KEYWORD_PATTERN: re.Pattern[str] = re.compile(
    r"^[ \t]*(?:[-*+][ \t]+)?(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)[ \t]+#\d+"
    r"(?:[ \t]*,[ \t]*#\d+)*[ \t]*\.?[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)

FENCE_PATTERN: re.Pattern[str] = re.compile(
    r"^[ \t]*(?P<marker>`{3,}|~{3,})(?P<info>.*)$"
)

FOLD_TAG_PATTERN: re.Pattern[str] = re.compile(
    r"<(?P<closing>/?)(?P<name>details|summary)\b[^>]*>", re.IGNORECASE
)

URL_PATTERN: re.Pattern[str] = re.compile(r"\b(?:https?|file)://[^\s)>\]]+")

LINK_TARGET_PATTERN: re.Pattern[str] = re.compile(r"\]\([^)]*\)")

HTML_TAG_PATTERN: re.Pattern[str] = re.compile(r"<[A-Za-z/!][^<>\n]*>")

BLANK_CHARACTER: str = " "
LINE_SEPARATOR: str = "\n"
MINIMUM_PLURAL_SHORT_FORM_LENGTH: int = 3
ALL_PATH_LEAD_CHARACTERS: tuple[str, ...] = ("/", "~", ".")
OPEN_FOLD_ATTRIBUTE_PATTERN: re.Pattern[str] = re.compile(
    r"\sopen(?=[\s=/>])", re.IGNORECASE
)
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
