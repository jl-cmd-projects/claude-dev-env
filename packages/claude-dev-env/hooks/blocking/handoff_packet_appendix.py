"""Recognize a handoff, and read and write its 'Full contents of files referred to' section."""

from __future__ import annotations

import sys
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)

from hooks_constants.handoff_packet_constants import (
    APPENDIX_HEADING_PATTERN,
    BACKTICK,
    ENTRY_HEADING_TEMPLATE,
    ENTRY_PATTERN,
    FENCE_INFO,
    FOLD_CLOSE_PATTERN,
    FOLD_SUMMARY_PATTERN,
    HANDOFF_FILE_NAME_WORD,
    MINIMUM_FENCE_LENGTH,
    NEWLINE,
    PARAGRAPH_BREAK,
)


def split_appendix(text: str) -> tuple[str, dict[str, str]]:
    """Split a handoff into its text and the file contents its section carries.

    ::

        "Read `a.md`.\n\n## Full contents of files referred to\n\n### `a.md`\n\n```text\nhi\n```"
            -> ("Read `a.md`.\n\n", {"a.md": "hi"})

    Entries are read one after another from the section heading, so a heading
    inside a carried file's fence never ends the section early.

    Args:
        text: The handoff text.

    Returns:
        The handoff with the section removed, and each entry's contents by name.
    """
    heading_match = APPENDIX_HEADING_PATTERN.search(text)
    if heading_match is None:
        return text, {}
    body_by_reference: dict[str, str] = {}
    position = heading_match.end()
    while True:
        while position < len(text) and text[position] in " \t\n":
            position += 1
        line_start = text.rfind(NEWLINE, 0, position) + 1
        entry_match = ENTRY_PATTERN.match(text, line_start)
        if entry_match is None:
            break
        body_by_reference[entry_match.group("path").strip()] = entry_match.group("body")
        position = entry_match.end()
    return text[: heading_match.start()] + text[position:], body_by_reference


def _fence_for(file_text: str) -> str:
    longest_run = 0
    current_run = 0
    for each_character in file_text:
        current_run = current_run + 1 if each_character == BACKTICK else 0
        longest_run = max(longest_run, current_run)
    return BACKTICK * max(MINIMUM_FENCE_LENGTH, longest_run + 1)


def appendix_entry(reference: str, file_text: str) -> str:
    """Render one entry: the name as a heading, then the file in a fence longer than any it holds."""
    fence = _fence_for(file_text)
    return NEWLINE.join(
        (
            ENTRY_HEADING_TEMPLATE.format(path=reference),
            "",
            fence + FENCE_INFO,
            file_text.rstrip(NEWLINE),
            fence,
        )
    )


def insert_appendix(body_text: str, appendix_text: str) -> str:
    """Place the section just before the Full detail fold closes, or at the end."""
    all_fold_closes = list(FOLD_CLOSE_PATTERN.finditer(body_text))
    if FOLD_SUMMARY_PATTERN.search(body_text) and all_fold_closes:
        insert_at = all_fold_closes[-1].start()
        before = body_text[:insert_at].rstrip(NEWLINE)
        return before + PARAGRAPH_BREAK + appendix_text + PARAGRAPH_BREAK + body_text[insert_at:]
    return body_text.rstrip(NEWLINE) + PARAGRAPH_BREAK + appendix_text + NEWLINE


def is_handoff_text(text: str) -> bool:
    """Return whether the text has the handoff skill's ``Full detail`` fold.

    >>> is_handoff_text("<details><summary>Full detail</summary>")
    True
    >>> is_handoff_text("A short reply.")
    False
    """
    return FOLD_SUMMARY_PATTERN.search(text) is not None


def is_handoff_file_name(file_path: str) -> bool:
    """Return whether a file's name or folder says it holds a handoff.

    >>> is_handoff_file_name("/mnt/project-files/handoffs/e2e-tests.md")
    True
    >>> is_handoff_file_name("/mnt/project-files/order-ledger/plan.md")
    False
    """
    return any(HANDOFF_FILE_NAME_WORD in each_part.lower() for each_part in Path(file_path).parts)
