"""Find a diagram drawn out of text characters in the prose an agent shows a person.

A diagram is a connector standing on its own line, or two drawn lines in the
same block. A drawn line holds a box character, an ``+---+`` border, or, in a
plain fence, an arrow. Fences tagged with a code language or ``mermaid`` pass,
and so do lines a tool in this session printed.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path

from hooks_constants.final_reply_gate_constants import LINE_BREAK
from hooks_constants.text_art_gate_constants import (
    ALL_DRAWING_FENCE_LANGUAGES,
    ALL_TOOL_OUTPUT_KEYS,
    ALL_TOOL_OUTPUT_RECORD_TYPES,
    ARROW_GLYPH_PATTERN,
    ASCII_BORDER_PATTERN,
    ASCII_EDGE_PATTERN,
    BOX_CHARACTER_PATTERN,
    CONNECTOR_LINE_PATTERN,
    FENCE_BLOCK_PATTERN,
    HTML_COMMENT_PATTERN,
    INLINE_CODE_PATTERN,
    MINIMUM_DRAWN_LINES,
    QUOTE_PREFIX_PATTERN,
    RULE_LINE_PATTERN,
    SWITCH_ENVIRONMENT_VARIABLE,
    SWITCH_OFF_VALUE,
    TABLE_SEPARATOR_PATTERN,
    TOOL_LINE_NUMBER_PATTERN,
    VERTICAL_CONNECTOR_PATTERN,
)


def _segments(text: str) -> Iterator[tuple[bool, list[str]]]:
    unquoted_text = LINE_BREAK.join(QUOTE_PREFIX_PATTERN.sub("", each) for each in text.splitlines())
    for each_block in FENCE_BLOCK_PATTERN.finditer(unquoted_text):
        if each_block["language"].lower() in ALL_DRAWING_FENCE_LANGUAGES:
            yield True, each_block["body"].splitlines()
    prose_text = FENCE_BLOCK_PATTERN.sub("", unquoted_text)
    yield False, INLINE_CODE_PATTERN.sub("code", prose_text).splitlines()


def _is_connector_line(line: str) -> bool:
    return bool(
        CONNECTOR_LINE_PATTERN.match(line)
        and VERTICAL_CONNECTOR_PATTERN.search(line)
        and not TABLE_SEPARATOR_PATTERN.match(line)
    )


def _is_drawn_line(line: str, is_fenced: bool) -> bool:
    if RULE_LINE_PATTERN.match(line):
        return False
    if BOX_CHARACTER_PATTERN.search(line) or ASCII_BORDER_PATTERN.search(line) or _is_connector_line(line):
        return True
    if HTML_COMMENT_PATTERN.search(line):
        return False
    return is_fenced and bool(ARROW_GLYPH_PATTERN.search(line) or ASCII_EDGE_PATTERN.search(line))


def _tool_output_texts(node: object, is_output: bool = False) -> Iterator[str]:
    if isinstance(node, str) and is_output:
        yield node
    all_children = list(node) if isinstance(node, list) else []
    if isinstance(node, dict):
        all_children = list(node.values())
        if str(node.get("type")) in ALL_TOOL_OUTPUT_RECORD_TYPES:
            is_output = True
            all_children = [node.get(each_key) for each_key in ALL_TOOL_OUTPUT_KEYS]
    for each_child in all_children:
        yield from _tool_output_texts(each_child, is_output)


def _record_lines(record_line: str) -> Iterator[str]:
    if not any(each_type in record_line for each_type in ALL_TOOL_OUTPUT_RECORD_TYPES):
        return
    try:
        record = json.loads(record_line)
    except ValueError:
        return
    for each_text in _tool_output_texts(record):
        yield from (TOOL_LINE_NUMBER_PATTERN.sub("", each).strip() for each in each_text.splitlines())


def _printed_lines(transcript_path: object) -> set[str]:
    if not isinstance(transcript_path, str) or not Path(transcript_path).is_file():
        return set()
    with Path(transcript_path).open(encoding="utf-8", errors="replace") as transcript_file:
        return {each for each_record in transcript_file for each in _record_lines(each_record)}


def text_art_line(text: str, transcript_path: object) -> str | None:
    """Return the first drawn line no tool printed, or None when the text passes."""
    if os.environ.get(SWITCH_ENVIRONMENT_VARIABLE) == SWITCH_OFF_VALUE:
        return None
    all_diagram_lines: list[str] = []
    for each_is_fenced, each_segment in _segments(text):
        all_drawn_lines = [
            each_line.strip()
            for each_line in each_segment
            if _is_drawn_line(each_line, each_is_fenced)
        ]
        if len(all_drawn_lines) >= MINIMUM_DRAWN_LINES or any(
            map(_is_connector_line, all_drawn_lines)
        ):
            all_diagram_lines.extend(all_drawn_lines)
    if not all_diagram_lines:
        return None
    all_printed_lines = _printed_lines(transcript_path)
    return next((each for each in all_diagram_lines if each not in all_printed_lines), None)
