"""Check the strict JSON decoder both commands share."""

from __future__ import annotations

import pytest

from token_table_support.config.constants import (
    IDENTIFIER_PATTERN,
    MAXIMUM_IDENTIFIER_LENGTH,
)
from token_table_support.strict_json import (
    StrictJsonRunFatal,
    decode_strict_json,
    decode_strict_json_line,
)


def test_decodes_nested_objects_in_key_order() -> None:
    decoded = decode_strict_json('{"b": {"y": [1, {"z": null}]}, "a": 2}')
    assert decoded == {"b": {"y": [1, {"z": None}]}, "a": 2}
    assert isinstance(decoded, dict)
    assert list(decoded) == ["b", "a"]


@pytest.mark.parametrize(
    "json_text",
    ['{"a": 1, "a": 1}', '{"a": {"b": 1, "b": 2}}', '[{"c": 1}, {"d": [{"e": 1, "e": 2}]}]'],
)
def test_rejects_duplicate_key_at_any_depth(json_text: str) -> None:
    with pytest.raises(StrictJsonRunFatal, match="duplicate object key"):
        decode_strict_json(json_text)


@pytest.mark.parametrize(
    "json_text",
    [
        pytest.param("[" * 100000 + "]" * 100000, id="deep-array"),
        pytest.param('{"a": ' * 100000 + "1" + "}" * 100000, id="deep-object"),
    ],
)
def test_rejects_nesting_past_the_recursion_limit(json_text: str) -> None:
    with pytest.raises(StrictJsonRunFatal, match="nesting"):
        decode_strict_json(json_text)


def test_rejection_is_a_value_error() -> None:
    assert issubclass(StrictJsonRunFatal, ValueError)
    with pytest.raises(ValueError):
        decode_strict_json("{not json")


@pytest.mark.parametrize(
    ("label", "is_accepted"),
    [
        ("a", True),
        (".a", True),
        ("a" * MAXIMUM_IDENTIFIER_LENGTH, True),
        ("a" * (MAXIMUM_IDENTIFIER_LENGTH + 1), False),
        (".", False),
        ("..", False),
        ("", False),
        ("a\n", False),
        ("a b", False),
    ],
)
def test_identifier_pattern_grammar(label: str, is_accepted: bool) -> None:
    assert (IDENTIFIER_PATTERN.fullmatch(label) is not None) == is_accepted


@pytest.mark.parametrize("line_text", ['{"a": 1}\r', '{"a":\r 1}', '\r{"a": 1}'])
def test_committed_line_with_a_carriage_return_is_refused(line_text: str) -> None:
    assert decode_strict_json(line_text) == {"a": 1}
    with pytest.raises(StrictJsonRunFatal, match="carriage return"):
        decode_strict_json_line(line_text)


def test_committed_line_without_a_carriage_return_decodes() -> None:
    assert decode_strict_json_line('{"a": [1, "x"]}') == {"a": [1, "x"]}
