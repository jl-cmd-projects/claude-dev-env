"""Decode one JSON text the same way in the extractor and the table builder.

A repeated key in any object, at any depth, and nesting past the interpreter's
recursion limit both raise ``StrictJsonRunFatal``, a ``ValueError``, so each
caller keeps one invalid-input path for every unusable line. A committed JSONL
line also refuses any carriage return, so a CRLF copy of a record cannot
decode to the same value as the LF original.
"""

from __future__ import annotations

import json

from token_table_support.config.constants import CARRIAGE_RETURN


class StrictJsonRunFatal(ValueError):
    """Refuse JSON text whose decoded value would depend on key order or overflow the stack."""


def _unique_key_object(all_pairs: list[tuple[str, object]]) -> dict[str, object]:
    decoded_object: dict[str, object] = {}
    for each_key, each_entry in all_pairs:
        if each_key in decoded_object:
            raise StrictJsonRunFatal(f"duplicate object key {each_key!r}")
        decoded_object[each_key] = each_entry
    return decoded_object


def decode_strict_json(json_text: str) -> object:
    """Decode JSON text, refusing repeated object keys and runaway nesting.

    Args:
        json_text: One complete JSON text.

    Returns:
        The decoded value, with each object's keys in document order.

    Raises:
        StrictJsonRunFatal: An object repeats a key, or nesting exceeds the
            recursion limit.
        json.JSONDecodeError: The text is not JSON.
        ValueError: An integer literal exceeds the interpreter's digit limit.
    """
    try:
        return json.loads(json_text, object_pairs_hook=_unique_key_object)
    except RecursionError as error:
        raise StrictJsonRunFatal("nesting exceeds the recursion limit") from error


def decode_strict_json_line(line_text: str) -> object:
    """Decode one committed JSONL line, refusing any carriage return.

    Args:
        line_text: One line, its ``"\\n"`` terminator already removed.

    Returns:
        The decoded value, as ``decode_strict_json`` returns it.

    Raises:
        StrictJsonRunFatal: The line holds a carriage return, an object repeats
            a key, or nesting exceeds the recursion limit.
        json.JSONDecodeError: The line is not JSON.
        ValueError: An integer literal exceeds the interpreter's digit limit.
    """
    if CARRIAGE_RETURN in line_text:
        raise StrictJsonRunFatal("carriage return in a committed line; files use LF line endings only")
    return decode_strict_json(line_text)
