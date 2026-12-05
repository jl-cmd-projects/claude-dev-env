"""Decode one JSON text the same way in the extractor and the table builder.

A repeated key in any object, at any depth, and nesting past the interpreter's
recursion limit both raise ``StrictJsonRunFatal``, a ``ValueError``, so each
caller keeps one invalid-input path for every unusable line.
"""

from __future__ import annotations

import json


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
