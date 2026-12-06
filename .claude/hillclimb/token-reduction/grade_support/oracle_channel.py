"""Decode the oracle child's one-line channel and turn each tagged node into a parent-owned answer.

The child writes one ASCII line::

    {"results": [["check-1", ["o", "ledgerflow.ingest.records.Record", [["s", "sale"], ...]]], ...]}

``decode_channel`` checks the frame: one line, strict JSON with no duplicate
key, exactly the key ``results``, and the request's case ids in order.
``comparable`` checks each node against the grammar and rebuilds it from
builtins and the frozen ``Parent*`` node classes only. So ``==`` on two
answers runs no submitted code and agrees with ``assertEqual`` on builtins:
``1 == True``, and a list never equals a tuple. A raise, a mapping or an
unsupported node is its own class, so a returned tuple shaped like one
never equals it. Anything outside the grammar raises
``OracleChannelRefused``, and the trial fails.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from grade_support.config.constants import (
    ALL_RAISE_ARITIES,
    ALL_SCALAR_TAG_TYPES,
    FLOAT_TAG,
    LIST_TAG,
    MAPPING_PAIR_LENGTH,
    MAPPING_TAG,
    NONE_ARITY,
    NONE_TAG,
    OBJECT_ARITY,
    OBJECT_TAG,
    ORACLE_CHANNEL_BYTE_LIMIT,
    ORACLE_CHANNEL_ENCODING,
    ORACLE_MAXIMUM_DEPTH,
    ORACLE_RESULTS_KEY,
    RAISE_TAG,
    RESULT_ENTRY_LENGTH,
    SCALAR_ARITY,
    TUPLE_TAG,
    UNSUPPORTED_TAG,
)
from grade_support.config.oracle_domain import ALL_PRISTINE_CLASS_FIELDS
from token_table_support.strict_json import decode_strict_json


class OracleChannelRefused(Exception):
    """The child's channel or one of its nodes broke the frame or the grammar; the trial fails."""


@dataclass(frozen=True)
class ParentObject:
    """A pristine class instance rebuilt in the parent from its class name and field answers."""

    class_name: str
    all_fields: tuple[object, ...]


@dataclass(frozen=True)
class ParentMapping:
    """A mapping answer rebuilt in the parent as its key and answer pairs in channel order."""

    all_pairs: tuple[tuple[object, object], ...]


@dataclass(frozen=True)
class ParentRaise:
    """A raised exception: ``ValueError``, or ``other`` with the class name."""

    all_names: tuple[str, ...]


@dataclass(frozen=True, eq=False)
class ParentUnsupported:
    """A returned answer the child could not tag; it equals nothing but itself, so no expected answer matches it."""

    reason: str


def _require(is_held: bool, reason: str) -> None:
    if not is_held:
        raise OracleChannelRefused(reason)


def _scalar(tag_name: str, all_node_parts: list[object]) -> object:
    _require(len(all_node_parts) == SCALAR_ARITY, f"{tag_name} arity")
    is_exact = type(all_node_parts[1]) is ALL_SCALAR_TAG_TYPES[tag_name]
    _require(is_exact, f"{tag_name} payload")
    return all_node_parts[1]


def _float(all_node_parts: list[object]) -> float:
    _require(
        len(all_node_parts) == SCALAR_ARITY and type(all_node_parts[1]) is str,
        "f payload",
    )
    try:
        number = float(all_node_parts[1])
    except ValueError as error:
        raise OracleChannelRefused("f payload is not a float") from error
    _require(math.isfinite(number), "f payload is not finite")
    return number


def _sequence(
    all_node_parts: list[object], depth: int
) -> list[object] | tuple[object, ...]:
    _require(
        len(all_node_parts) == SCALAR_ARITY and type(all_node_parts[1]) is list,
        f"{all_node_parts[0]} payload",
    )
    all_members = [
        comparable(each_member, depth + 1) for each_member in all_node_parts[1]
    ]
    return all_members if all_node_parts[0] == LIST_TAG else tuple(all_members)


def _mapping(
    all_node_parts: list[object], depth: int
) -> ParentMapping:
    _require(
        len(all_node_parts) == SCALAR_ARITY and type(all_node_parts[1]) is list,
        "d payload",
    )
    all_pairs = []
    for each_pair in all_node_parts[1]:
        _require(
            type(each_pair) is list and len(each_pair) == MAPPING_PAIR_LENGTH, "d pair"
        )
        all_pairs.append(
            (comparable(each_pair[0], depth + 1), comparable(each_pair[1], depth + 1))
        )
    return ParentMapping(all_pairs=tuple(all_pairs))


def _object(all_node_parts: list[object], depth: int) -> ParentObject:
    is_shaped = (
        len(all_node_parts) == OBJECT_ARITY
        and type(all_node_parts[1]) is str
        and type(all_node_parts[2]) is list
    )
    _require(is_shaped, "o payload")
    all_field_names = ALL_PRISTINE_CLASS_FIELDS.get(all_node_parts[1])
    _require(
        all_field_names is not None, f"o names an unknown class {all_node_parts[1]!r}"
    )
    _require(len(all_node_parts[2]) == len(all_field_names), "o field count")
    all_fields = tuple(
        comparable(each_field, depth + 1) for each_field in all_node_parts[2]
    )
    return ParentObject(class_name=all_node_parts[1], all_fields=all_fields)


def _tail(all_node_parts: list[object], tag_name: str) -> ParentRaise | ParentUnsupported:
    if tag_name == RAISE_TAG:
        is_text = all(type(each_part) is str for each_part in all_node_parts[1:])
        _require(len(all_node_parts) in ALL_RAISE_ARITIES and is_text, "raise payload")
        return ParentRaise(all_names=tuple(all_node_parts[1:]))
    _require(
        len(all_node_parts) == SCALAR_ARITY and type(all_node_parts[1]) is str,
        "x payload",
    )
    return ParentUnsupported(reason=all_node_parts[1])


def comparable(node: object, depth: int = 0) -> object:
    """Check one tagged node against the grammar and return the parent-owned answer it stands for.

    ::

        ["i", 3] -> 3        ["t", [["i", 1]]] -> (1,)        ["n"] -> None
        ["o", "ledgerflow.ingest.records.Record", [...]] -> ParentObject(...)
        ["raise", "ValueError"] -> ParentRaise(("ValueError",))
        ["d", [[["s", "a"], ["i", 1]]]] -> ParentMapping((('a', 1),))
        ["x", "unsupported type"] -> ParentUnsupported("unsupported type")

    Args:
        node: One decoded node from the channel or from the expected answers.
        depth: How deep the node sits; past ORACLE_MAXIMUM_DEPTH it is refused.

    Returns:
        An answer built from builtins and the frozen ``Parent*`` classes only.

    Raises:
        OracleChannelRefused: The node breaks the grammar.
    """
    _require(depth <= ORACLE_MAXIMUM_DEPTH, "nesting too deep")
    _require(
        type(node) is list and len(node) >= NONE_ARITY and type(node[0]) is str,
        "node is not a tagged list",
    )
    tag_name = node[0]
    if tag_name == NONE_TAG:
        _require(len(node) == NONE_ARITY, "n arity")
        return None
    if tag_name in ALL_SCALAR_TAG_TYPES:
        return _scalar(tag_name, node)
    if tag_name == FLOAT_TAG:
        return _float(node)
    if tag_name in (LIST_TAG, TUPLE_TAG):
        return _sequence(node, depth)
    if tag_name == MAPPING_TAG:
        return _mapping(node, depth)
    if tag_name == OBJECT_TAG:
        return _object(node, depth)
    _require(tag_name in (RAISE_TAG, UNSUPPORTED_TAG), f"unknown tag {tag_name!r}")
    return _tail(node, tag_name)


def _decoded_document(channel_bytes: bytes) -> object:
    _require(len(channel_bytes) <= ORACLE_CHANNEL_BYTE_LIMIT, "channel over its limit")
    _require(
        channel_bytes.endswith(b"\n") and channel_bytes.count(b"\n") == 1,
        "channel is not exactly one line",
    )
    try:
        return decode_strict_json(channel_bytes[:-1].decode(ORACLE_CHANNEL_ENCODING))
    except (UnicodeDecodeError, ValueError, RecursionError) as error:
        raise OracleChannelRefused(
            f"channel is not strict ASCII JSON: {error}"
        ) from error


def decode_channel(channel_bytes: bytes, all_case_ids: Sequence[str]) -> list[object]:
    """Decode the child's channel and return its tagged answers in case order.

    Args:
        channel_bytes: Everything the child wrote to its stdout pipe, up to the limit plus one byte.
        all_case_ids: The case ids of the request, in order.

    Returns:
        One tagged node per case.

    Raises:
        OracleChannelRefused: The channel is over the limit, not exactly one
            line ending in a newline, not ASCII strict JSON with exactly the key
            ``results``, or its entries do not name the request's cases in order.
    """
    document = _decoded_document(channel_bytes)
    _require(
        type(document) is dict and list(document) == [ORACLE_RESULTS_KEY],
        "channel keys",
    )
    all_entries = document[ORACLE_RESULTS_KEY]
    _require(
        type(all_entries) is list and len(all_entries) == len(all_case_ids),
        "result count",
    )
    all_nodes = []
    for each_case_id, each_entry in zip(all_case_ids, all_entries, strict=True):
        _require(
            type(each_entry) is list and len(each_entry) == RESULT_ENTRY_LENGTH,
            "result entry shape",
        )
        _require(each_entry[0] == each_case_id, "case id order")
        all_nodes.append(each_entry[1])
    return all_nodes
