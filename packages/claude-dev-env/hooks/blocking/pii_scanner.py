"""Pure text scanners for high-confidence PII and secret material.

Returns structured findings only. Callers decide whether to deny a Write,
a durable GitHub post, or a git commit that carries the match.
"""

from __future__ import annotations

import ipaddress
import os
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path

_hooks_directory = str(Path(__file__).resolve().parent.parent)
if _hooks_directory not in sys.path:
    sys.path.insert(0, _hooks_directory)

from hooks_constants.local_identity import nas_host  # noqa: E402
from hooks_constants.pii_prevention_constants import (
    ALL_ALLOWLISTED_PRIVATE_IP_ADDRESSES,
    ALL_EXACT_LEGAL_NOTICE_BASENAMES,
    ALL_PLACEHOLDER_HOME_USERNAMES,
    ALL_PREFIXES_BY_SECRET_PATTERN,
    ALL_REDACTED_PREVIEW_CATEGORIES,
    ALL_RFC1918_NETWORK_CIDRS,
    ALL_SAFE_EMAIL_DOMAINS,
    ALL_SECRET_PATTERNS,
    ALL_SELF_MODULE_PATH_SUFFIXES,
    ALL_SOURCE_TEST_FILE_SUFFIXES,
    ANGLE_BRACKET_PLACEHOLDER_PATTERN,
    CATEGORY_EMAIL,
    CATEGORY_HOME_PATH,
    CATEGORY_PRIVATE_IP,
    CATEGORY_SECRET,
    CONFTEST_BASENAME,
    EMAIL_MARKER_WINDOW,
    EMAIL_PATTERN,
    GITHUB_TOKEN_PATTERN,
    HOME_PATH_LINE_MARKER_PATTERN,
    HOME_PATH_MARKER_BLOCK_SIZE,
    HOME_PATH_SCAN_CHARACTERS_PAST_LINE_END,
    HOME_PATH_PATTERN,
    HOME_USERNAME_MARKER_PATTERN,
    INTERPOLATED_HOME_USERNAME_PATTERN,
    IPV4_OCTET_BITS,
    IPV4_PATTERN,
    IPV4_VERSION_NUMBER,
    MAXIMUM_FINDINGS_PER_SCAN,
    MAXIMUM_OFFENDING_PREVIEW_LENGTH,
    MINIMUM_EMAIL_LENGTH,
    MINIMUM_ENV_STYLE_USERNAME_LENGTH,
    MINIMUM_LENGTH_FOR_PARTIAL_REDACTION,
    PYTHON_SOURCE_FILE_SUFFIX,
    REDACTED_PREVIEW_ELLIPSIS,
    REDACTED_PREVIEW_PREFIX_LENGTH,
    REDACTED_PREVIEW_SUFFIX_LENGTH,
    REDACTED_SHORT_PREVIEW,
    SPEC_BASENAME_MARKER,
    TEST_BASENAME_MARKER,
    TEST_MODULE_BASENAME_PREFIX,
    TEST_MODULE_BASENAME_SUFFIX,
    TESTS_PATH_PREFIX,
    TESTS_PATH_SEGMENT,
)


@dataclass(frozen=True)
class PiiFinding:
    """One high-confidence PII or secret match inside scanned text.

    Attributes:
        category: Stable category label (email, home-path, private-ip, secret).
        matched_text: The exact substring that matched.
        preview: Short, display-safe form of the match for deny messages.
    """

    category: str
    matched_text: str
    preview: str


def is_path_exempt_from_pii_scan(file_path: str) -> bool:
    """Return whether *file_path* must never be scanned for PII.

    Exemptions cover Python test modules (synthetic fixtures), this scanner
    family (pattern source text), and license/copyright notice files that
    intentionally name legal identity. Empty paths are **not** exempt — callers
    must still scan payload text when no real path is supplied.

    Args:
        file_path: Absolute or relative path of the file under review.

    Returns:
        True when the path is out of scope for PII scanning.
    """
    if not file_path:
        return False
    normalized_path = file_path.replace("\\", "/").lower()
    path_for_suffix_match = (
        normalized_path if normalized_path.startswith("/") else f"/{normalized_path}"
    )
    basename = os.path.basename(file_path)
    basename_lower = basename.lower()
    for each_suffix in ALL_SELF_MODULE_PATH_SUFFIXES:
        if path_for_suffix_match.endswith(each_suffix):
            return True
    if basename_lower == CONFTEST_BASENAME:
        return True
    if basename_lower.endswith(PYTHON_SOURCE_FILE_SUFFIX) and (
        basename_lower.startswith(TEST_MODULE_BASENAME_PREFIX)
        or basename_lower.endswith(TEST_MODULE_BASENAME_SUFFIX)
    ):
        return True
    if TESTS_PATH_SEGMENT in normalized_path or normalized_path.startswith(TESTS_PATH_PREFIX):
        return True
    if basename_lower.endswith(ALL_SOURCE_TEST_FILE_SUFFIXES) and (
        SPEC_BASENAME_MARKER in basename_lower or TEST_BASENAME_MARKER in basename_lower
    ):
        return True
    if basename_lower in ALL_EXACT_LEGAL_NOTICE_BASENAMES:
        return True
    return False


def _redact_sensitive_preview(matched_text: str) -> str:
    """Return a preview that redacts the middle of a secret or email body.

    A short match collapses to a fixed placeholder. A longer match keeps a
    bounded prefix and suffix around an ellipsis, so the preview reveals at
    most a few leading and trailing characters rather than the whole body.
    """
    if len(matched_text) < MINIMUM_LENGTH_FOR_PARTIAL_REDACTION:
        return REDACTED_SHORT_PREVIEW
    prefix_length = REDACTED_PREVIEW_PREFIX_LENGTH
    suffix_length = REDACTED_PREVIEW_SUFFIX_LENGTH
    return matched_text[:prefix_length] + REDACTED_PREVIEW_ELLIPSIS + matched_text[-suffix_length:]


def _build_preview(matched_text: str, category: str) -> str:
    """Build a deny-message preview, redacting secret, email, and home-path matches."""
    if category in ALL_REDACTED_PREVIEW_CATEGORIES:
        return _redact_sensitive_preview(matched_text)
    if category == CATEGORY_HOME_PATH:
        return _redact_home_path_username(matched_text)
    maximum_preview_length = MAXIMUM_OFFENDING_PREVIEW_LENGTH
    if len(matched_text) <= maximum_preview_length:
        return matched_text
    return matched_text[: maximum_preview_length - 3] + "..."


def _finding(category: str, matched_text: str) -> PiiFinding:
    return PiiFinding(
        category=category,
        matched_text=matched_text,
        preview=_build_preview(matched_text, category),
    )


def _is_safe_email_domain(domain_name: str) -> bool:
    if domain_name in ALL_SAFE_EMAIL_DOMAINS:
        return True
    return any(
        domain_name.endswith("." + each_safe_domain) for each_safe_domain in ALL_SAFE_EMAIL_DOMAINS
    )


def _is_safe_example_email(email_address: str) -> bool:
    domain_name = email_address.rsplit("@", 1)[-1].lower()
    return _is_safe_email_domain(domain_name)


def _home_username_offset(matched_path: str) -> tuple[int, str] | None:
    """Return the (start offset, value) of the home-username segment, or None.

    The offset locates the username within *matched_path* by its home marker,
    so a same-named directory earlier in the path never shadows the real
    segment::

        C:\\Users\\Users\\file.txt  ->  (9, "Users")   the second Users, not the first

    The marker match consumes repeated separators, so the username starts after
    both ordinary and escaped Windows path separators.

    Args:
        matched_path: The matched home-path substring.

    Returns:
        The username's start index and value, or None when no marker is found.
    """
    marker = HOME_USERNAME_MARKER_PATTERN.search(matched_path)
    if marker is None:
        return None
    username_start = marker.end()
    username = matched_path[username_start:].replace("\\", "/").split("/", 1)[0]
    if not username:
        return None
    return username_start, username


def _username_from_home_path(matched_path: str) -> str | None:
    """Extract the home username segment from a matched home-path string."""
    username_offset = _home_username_offset(matched_path)
    if username_offset is None:
        return None
    _username_start, username = username_offset
    return username


def _redact_home_path_username(matched_text: str) -> str:
    """Redact only the username segment of a home path, keeping its shape."""
    username_offset = _home_username_offset(matched_text)
    if username_offset is None:
        return matched_text
    username_start, username = username_offset
    return (
        matched_text[:username_start]
        + REDACTED_SHORT_PREVIEW
        + matched_text[username_start + len(username) :]
    )


def _is_placeholder_home_username(username: str) -> bool:
    if INTERPOLATED_HOME_USERNAME_PATTERN.fullmatch(username) is not None:
        return True
    if ANGLE_BRACKET_PLACEHOLDER_PATTERN.match(username) is not None:
        return True
    lowered_username = username.lower()
    if lowered_username in ALL_PLACEHOLDER_HOME_USERNAMES:
        return True
    if lowered_username.startswith("your"):
        return True
    minimum_env_style_username_length = MINIMUM_ENV_STYLE_USERNAME_LENGTH
    if username.isupper() and len(username) >= minimum_env_style_username_length:
        return True
    return False


def _is_private_ipv4_address(address_text: str) -> bool:
    """Return True only for RFC1918 LAN addresses (not loopback/link-local/etc.)."""
    try:
        parsed_address = ipaddress.ip_address(address_text)
    except ValueError:
        return False
    if parsed_address.version != IPV4_VERSION_NUMBER:
        return False
    for each_cidr in ALL_RFC1918_NETWORK_CIDRS:
        if parsed_address in ipaddress.ip_network(each_cidr, strict=False):
            return True
    return False


def _email_scan_spans(text: str) -> Iterator[tuple[int, int]]:
    """Group nearby email markers into spans that cover whole lines."""
    marker = text.find("@")
    if marker == -1 or "." not in text:
        return
    if text.count("@") * MINIMUM_EMAIL_LENGTH > len(text):
        yield 0, len(text)
        return
    while marker != -1:
        last_marker = text.rfind("@", marker, marker + EMAIL_MARKER_WINDOW)
        span_end = text.find("\n", last_marker)
        if span_end == -1:
            span_end = len(text)
        if text.find(".", marker + 1, span_end) != -1:
            yield text.rfind("\n", 0, marker) + 1, span_end
        marker = text.find("@", span_end + 1)


def _find_emails(text: str) -> list[PiiFinding]:
    all_findings: list[PiiFinding] = []
    for each_start, each_end in _email_scan_spans(text):
        for each_match in EMAIL_PATTERN.finditer(text, each_start, each_end):
            email_address = each_match.group(1)
            if not _is_safe_example_email(email_address):
                all_findings.append(_finding(CATEGORY_EMAIL, email_address))
    return all_findings


def _home_path_line_spans(text: str) -> list[tuple[int, int]]:
    """Return where the lines of ``text`` that can hold a home path start and end.

    Every branch of the home path pattern spells ``users`` or ``home``, and
    no branch crosses a newline, so a line without either word holds no
    match::

        "a\\nC:/Users/x/y\\nb"  ->  [(2, 14)]

    Args:
        text: The text to scan.

    Returns:
        The start and end offset of each line that holds ``users`` or
        ``home`` in any letter case, in order. The end offset is the line's
        newline, or the text's end.
    """
    all_spans: list[tuple[int, int]] = []
    next_line_start = 0
    for each_marker in HOME_PATH_LINE_MARKER_PATTERN.finditer(text):
        if each_marker.start() < next_line_start:
            continue
        line_start = text.rfind("\n", 0, each_marker.start()) + 1
        line_end = text.find("\n", each_marker.end())
        if line_end == -1:
            line_end = len(text)
        all_spans.append((line_start, line_end))
        next_line_start = line_end + 1
    return all_spans


def _home_path_matches(text: str) -> list[str]:
    """Return every home path match in ``text``, scanning only its marker lines.

    The pattern runs over the whole text, from each marker line's start, and
    stops one character past that line's newline. The lookbehinds still see
    the character before the line, and ``$`` still fails before a newline
    in the middle of the text, so the matches equal a whole-text scan::

        "C:/Users/Public\\nhello"  ->  ["C:/Users/Public"]

    No match fits in the newline and the one character after it, so every
    match starts on the marker line.

    Args:
        text: The text to scan.

    Returns:
        Each matched home path, in text order.
    """
    return [
        each_match.group(0)
        for each_line_start, each_line_end in _home_path_line_spans(text)
        for each_match in HOME_PATH_PATTERN.finditer(
            text,
            each_line_start,
            min(len(text), each_line_end + HOME_PATH_SCAN_CHARACTERS_PAST_LINE_END),
        )
    ]


def _has_home_path_marker(text: str) -> bool:
    """Overlap blocks so a marker starting at the final character stays whole."""
    users_marker = "/users/"
    block_size = HOME_PATH_MARKER_BLOCK_SIZE
    span = block_size + len(users_marker) - 1
    for each_start in range(0, len(text), block_size):
        block = text[each_start : each_start + span]
        if "/" not in block and "\\" not in block:
            continue
        folded = block.casefold().replace("\\", "/")
        if users_marker in folded or "/home/" in folded:
            return True
    return False


def _find_home_paths(text: str) -> list[PiiFinding]:
    if not _has_home_path_marker(text):
        return []
    all_findings: list[PiiFinding] = []
    for each_matched_path in _home_path_matches(text):
        username = _username_from_home_path(each_matched_path)
        if username is not None and _is_placeholder_home_username(username):
            continue
        all_findings.append(_finding(CATEGORY_HOME_PATH, each_matched_path))
    return all_findings


def _all_allowlisted_private_ip_addresses() -> frozenset[str]:
    """Return every private IPv4 address the scanner must leave unflagged.

    ::

        CLAUDE_NAS_HOST=10.20.30.40  ->  static set + {"10.20.30.40"}
        CLAUDE_NAS_HOST=nas.local    ->  static set only (a name, not an address)
        (env unset, no file)         ->  static set only

    The committed set carries no real address. The maintainer's own NAS host
    resolves at scan time from ``CLAUDE_NAS_HOST`` or
    ``~/.claude/local-identity.json``, so their ssh traffic and git-ignored
    local config stay unflagged while the repository stays publishable.

    Returns:
        The static allowlist, joined with the locally configured NAS host when
        that host is itself a private IPv4 address.
    """
    configured_nas_host = nas_host()
    if not _is_private_ipv4_address(configured_nas_host):
        return ALL_ALLOWLISTED_PRIVATE_IP_ADDRESSES
    return ALL_ALLOWLISTED_PRIVATE_IP_ADDRESSES | {configured_nas_host}


@cache
def _private_ip_markers(all_cidrs: tuple[str, ...]) -> tuple[str, ...]:
    """A network spanning several first octets needs a full scan."""
    return tuple(
        each_cidr.partition(".")[0] + "."
        if ipaddress.IPv4Network(each_cidr, strict=False).prefixlen >= IPV4_OCTET_BITS
        else ""
        for each_cidr in all_cidrs
    )


def _find_private_ips(text: str) -> list[PiiFinding]:
    all_markers = _private_ip_markers(ALL_RFC1918_NETWORK_CIDRS)
    if not any(each_marker in text for each_marker in all_markers):
        return []
    all_findings: list[PiiFinding] = []
    all_allowlisted_addresses: frozenset[str] | None = None
    for each_match in IPV4_PATTERN.finditer(text):
        address_text = each_match.group(1)
        if not _is_private_ipv4_address(address_text):
            continue
        if all_allowlisted_addresses is None:
            all_allowlisted_addresses = _all_allowlisted_private_ip_addresses()
        if address_text in all_allowlisted_addresses:
            continue
        all_findings.append(_finding(CATEGORY_PRIVATE_IP, address_text))
    return all_findings


def _find_secrets(text: str) -> list[PiiFinding]:
    all_findings: list[PiiFinding] = []
    for each_pattern in ALL_SECRET_PATTERNS:
        all_prefixes = ALL_PREFIXES_BY_SECRET_PATTERN.get(each_pattern)
        separator = "_" if each_pattern is GITHUB_TOKEN_PATTERN else ""
        if all_prefixes and not any(
            each_prefix + separator in text for each_prefix in all_prefixes
        ):
            continue
        for each_match in each_pattern.finditer(text):
            all_findings.append(_finding(CATEGORY_SECRET, each_match.group(0)))
    return all_findings


def scan_text_for_pii(text: str) -> list[PiiFinding]:
    """Return high-confidence PII and secret findings in *text*.

    Safe residual examples (``user@example.com``, placeholder home users such
    as ``example``/``alice``, allowlisted private IPs) are omitted. Findings
    are capped so deny messages stay readable.

    ::

        ok:   "contact user@example.com"           -> []
        ok:   r"C:\\Users\\example\\notes.txt"     -> []
        flag: "contact person@company.io"          -> [email]
        flag: r"C:\\Users\\realname\\notes.txt"    -> [home-path]
        flag: "NAS at 10.0.0.5"                    -> [private-ip]
        flag: "ghp_" + ("x" * 36)                  -> [secret]

    Args:
        text: Arbitrary text that would be written, posted, or committed.

    Returns:
        Zero or more findings in first-seen order, deduplicated by
        (category, matched_text), capped at ``MAXIMUM_FINDINGS_PER_SCAN``.
    """
    if not text:
        return []
    all_category_finders: tuple[Callable[[str], list[PiiFinding]], ...] = (
        _find_emails,
        _find_home_paths,
        _find_private_ips,
        _find_secrets,
    )
    all_findings: list[PiiFinding] = []
    all_seen_keys: set[tuple[str, str]] = set()
    maximum_findings_per_scan = MAXIMUM_FINDINGS_PER_SCAN
    for each_finder in all_category_finders:
        for each_finding in each_finder(text):
            category_and_match = (each_finding.category, each_finding.matched_text)
            if category_and_match in all_seen_keys:
                continue
            all_seen_keys.add(category_and_match)
            all_findings.append(each_finding)
            if len(all_findings) >= maximum_findings_per_scan:
                return all_findings
    return all_findings
