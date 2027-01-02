"""Digests of the private names this public repository never names.

The names cover private organizations, the owner's private repository, the
owner's personal handle, and a private client. They stay out of the tree. Each entry holds the SHA-256 digest of one
name after normalization, which keeps only ASCII letters and digits in lower
case::

    "Acme-Widgets, Inc."          -> "acmewidgetsinc"
    "pat@acmewidgets.example.com" -> "patacmewidgetsexamplecom"

A scan hashes every window of the normalized text whose length matches an
entry, so any case, spacing, or punctuation of a name matches. To add a name,
append the digest of its normalized form and its length.

A commit identity may also accept one whole address. Each entry of
``ALL_COMMIT_IDENTITY_ACCEPTED_ADDRESS_DIGESTS`` is the SHA-256 digest of the
address in lower case, without its angle brackets and with its punctuation
kept, so only that address passes.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PrivateTermDigest:
    """The length and SHA-256 hex digest of one normalized private name."""

    length: int
    sha256: str


OWNER_HANDLE_DIGEST = PrivateTermDigest(
    length=7,
    sha256="d526db5593d5986500e4770cb6018f2d33c459ed93657487958a6086e52e6147",
)
ALL_PRIVATE_TERM_DIGESTS: frozenset[PrivateTermDigest] = frozenset(
    {
        PrivateTermDigest(
            length=10,
            sha256="c2a70b3186691a74dece4ca824bec178bfaec83be119be28faedd14aa392233f",
        ),
        PrivateTermDigest(
            length=16,
            sha256="182cb82e3e973d041b8527659064153f8c4af79503bd198508d3655d9a932fdf",
        ),
        OWNER_HANDLE_DIGEST,
        PrivateTermDigest(
            length=7,
            sha256="968e2d5b08687bf42997461cbdef6c844eabbf04f440cee888c95b864c2a4bcc",
        ),
    }
)
THEME_REPOSITORY_DIGEST = PrivateTermDigest(
    length=30,
    sha256="d362bee4d80f5474921b917c127f2b0680c0a5261cb352e59de35cc87b00989f",
)
ALL_COMMIT_IDENTITY_ACCEPTED_DIGESTS: frozenset[PrivateTermDigest] = frozenset(
    {OWNER_HANDLE_DIGEST}
)
ALL_COMMIT_IDENTITY_ACCEPTED_ADDRESS_DIGESTS: frozenset[str] = frozenset(
    {"4c43a26ae39d54a1cfd322e702a7beadb8b8db9ce1fa7b8b02b2bb467fe334a6"}
)
ANGLE_BRACKET_ADDRESS_PATTERN = r"<([^<>]*)>"
PRIVATE_TERM_TEXT_ENCODING = "utf-8"
ASCII_ENCODING = "ascii"
ALL_BYTES_OUTSIDE_NAMES = bytes(
    each_byte for each_byte in range(256) if not bytes((each_byte,)).isalnum()
)
PRIVATE_TERM_FINDING_CODE = "private-term"
PRIVATE_TERM_MESSAGE_TEMPLATE = (
    "Line {line_number} names a private organization. "
    "Describe it in general terms and drop any link to it."
)
ALL_EVENT_TEXT_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("pull_request", "title", "pull request title"),
    ("pull_request", "body", "pull request body"),
    ("issue", "title", "issue title"),
    ("issue", "body", "issue body"),
    ("comment", "body", "comment body"),
    ("review", "body", "review body"),
    ("release", "name", "release name"),
    ("release", "body", "release body"),
)
FINDING_LINE_TEMPLATE = "{label}: {message}"
COMMIT_LABEL_TEMPLATE = "commit {short_sha} {part}"
COMMIT_IDENTITY_PART = "identity"
COMMIT_MESSAGE_PART = "message"
SHORT_SHA_LENGTH = 12
COMMIT_FIELD_SEPARATOR = "\x1f"
COMMIT_RECORD_SEPARATOR = "\x1e"
COMMIT_FIELD_SPLIT_LIMIT = 2
GITHUB_NOREPLY_ADDRESS_PATTERN = r"<[^<>]*@users\.noreply\.github\.com>"
MASKED_ADDRESS = "<>"
ATTRIBUTION_MARKER_OBJECT_KEY = "pull_request"
ATTRIBUTION_MARKER_FIELD = "body"
PULL_REQUEST_ISSUE_OBJECT_KEY = "issue"
PULL_REQUEST_ISSUE_LINK_FIELD = "pull_request"
LEADING_ATTRIBUTION_MARKER_PATTERN = (
    r'\A(\s*\n)?<!-- claude-projects-attribution: \{"github_login":"'
    r'(?=[A-Za-z0-9-]{1,39}"\})(?P<login>[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)'
    r'"\} -->[ \t]*\r?(?=\n|\Z)'
)
ATTRIBUTION_MARKER_LOGIN_GROUP = "login"
LEADING_BLANK_LINES_GROUP = r"\1"
PULL_REQUEST_OPENER_FIELD = "user"
PULL_REQUEST_OPENER_HANDLE_FIELD = "login"
COMMIT_LOG_FORMAT = "--format=%H%x1f%an <%ae> %cn <%ce>%x1f%B%x1e"
