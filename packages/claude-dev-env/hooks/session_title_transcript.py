"""Read the entries of a Claude Code transcript.

::

    one JSON object per line    -> one entry each, oldest first
    any other line              -> left out
    a path that cannot be read  -> []
"""

from __future__ import annotations

import json
from pathlib import Path

from hooks_constants.session_title_constants import (
    DECODE_ERRORS_POLICY,
    UTF8_ENCODING,
)


def _parsed_entry(line: str) -> dict[str, object] | None:
    try:
        parsed_entry = json.loads(line)
    except json.JSONDecodeError:
        return None
    return parsed_entry if isinstance(parsed_entry, dict) else None


def read_transcript_entries(transcript_path: object) -> list[dict[str, object]]:
    """Return the transcript's JSON object entries, or an empty list when it cannot be read."""
    if not isinstance(transcript_path, str) or not transcript_path:
        return []
    try:
        all_lines = (
            Path(transcript_path)
            .read_text(encoding=UTF8_ENCODING, errors=DECODE_ERRORS_POLICY)
            .splitlines()
        )
    except OSError:
        return []
    all_parsed_entries = (_parsed_entry(each_line) for each_line in all_lines)
    return [each_entry for each_entry in all_parsed_entries if each_entry is not None]
