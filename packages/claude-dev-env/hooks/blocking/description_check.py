"""Refuse a pull request whose body lacks a marker its own repository requires.

The repository's marker file is data here. The hook parses it, reads one list of
strings, and runs no code from the checkout.
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Mapping
from pathlib import Path

hooks_directory = str(Path(__file__).resolve().parent.parent)
if hooks_directory not in sys.path:
    sys.path.insert(0, hooks_directory)

from blocking.pull_request_openings import Opening, all_openings, base_remote, read
from hooks_constants import description_check_constants as description
from hooks_constants.pull_request_size_constants import ALL_TOP_FOLDER_WORDS


def _marker_file_text(marker_file: Path) -> str:
    try:
        if not marker_file.is_file():
            return ""
        with marker_file.open("rb") as marker_stream:
            marker_bytes = marker_stream.read(description.MAXIMUM_MARKER_FILE_BYTES + 1)
        if len(marker_bytes) > description.MAXIMUM_MARKER_FILE_BYTES:
            return ""
        return marker_bytes.decode(description.MARKER_FILE_ENCODING)
    except (OSError, UnicodeDecodeError):
        return ""


def _marker_list_value(statement: ast.stmt) -> ast.expr | None:
    if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
        return None
    all_targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
    is_marker_list = any(
        isinstance(each, ast.Name) and each.id == description.MARKER_LIST_NAME
        for each in all_targets
    )
    return statement.value if is_marker_list else None


def all_required_markers(marker_text: str) -> tuple[str, ...]:
    """Return the marker strings a marker file lists, without running the file.

    ::

        ALL_REQUIRED_MARKERS: tuple[str, ...] = ("## Risk",)  -> ("## Risk",)
        ALL_REQUIRED_MARKERS = build_markers()                -> ()
        a file that does not parse, or holds no such list     -> ()
        over 20 markers, or one that is no string             -> ()

    Args:
        marker_text: The text of the repository's marker file.
    """
    try:
        all_values = map(_marker_list_value, ast.parse(marker_text).body)
        value = next(filter(None, all_values), None)
        listed = None if value is None else ast.literal_eval(value)
    except (SyntaxError, ValueError, TypeError, MemoryError, RecursionError):
        return ()
    if not isinstance(listed, (tuple, list)) or len(listed) > description.MAXIMUM_MARKER_COUNT:
        return ()
    return tuple(listed) if all(isinstance(each, str) for each in listed) else ()


def _shown_marker(marker: str, number: int) -> str:
    if marker in description.ALL_KNOWN_MARKERS:
        return marker
    return description.UNKNOWN_MARKER_TEMPLATE.format(
        number=number, marker_file=description.MARKER_FILE_NAME
    )


def _findings(body: str, all_markers: tuple[str, ...]) -> list[str]:
    all_findings: list[str] = []
    position = 0
    for each_number, each_marker in enumerate(all_markers, start=1):
        found = body.find(each_marker, position)
        if found >= 0:
            position = found + len(each_marker)
            continue
        template = (
            description.MISORDERED_MARKER_TEMPLATE
            if each_marker in body
            else description.MISSING_MARKER_TEMPLATE
        )
        all_findings.append(template.format(marker=_shown_marker(each_marker, each_number)))
    return all_findings


def refusal_reason(opening: Opening) -> str | None:
    """Return why a pull request body must change before it opens, or None to let it open.

    ::

        the checkout holds no valid list of markers         -> None
        no remote of the checkout is the target repository  -> None
        the body holds every marker in order                -> None
        a marker is missing or out of order                 -> DESCRIPTION_REASON_TEMPLATE
        the call sends a body the hook cannot read          -> UNREAD_BODY_REASON_TEMPLATE

    Args:
        opening: The pull request the call opens.
    """
    top_folder = (read(ALL_TOP_FOLDER_WORDS, opening.folder, None) or "").strip()
    if not top_folder:
        return None
    marker_text = _marker_file_text(Path(top_folder, description.MARKER_FILE_NAME))
    all_markers = all_required_markers(marker_text)
    if not all_markers or not base_remote(opening):
        return None
    if not opening.is_body_read:
        return description.UNREAD_BODY_REASON_TEMPLATE.format(
            marker_file=description.MARKER_FILE_NAME
        )
    all_findings = _findings(opening.body, all_markers)
    if not all_findings:
        return None
    return description.DESCRIPTION_REASON_TEMPLATE.format(
        marker_file=description.MARKER_FILE_NAME,
        findings=description.FINDING_SEPARATOR.join(all_findings),
    )


def description_reason(all_payload_fields: Mapping[str, object]) -> str | None:
    """Return the first reason a body this tool call sends must change, or None.

    Args:
        all_payload_fields: The parsed PreToolUse input.
    """
    all_reasons = (
        refusal_reason(each_opening) for each_opening in all_openings(all_payload_fields)
    )
    return next(filter(None, all_reasons), None)
