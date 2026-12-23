"""Patterns, switch and fixed texts for the text-art gate."""

from __future__ import annotations

import re

SWITCH_ENVIRONMENT_VARIABLE = "CLAUDE_TEXT_ART_GATE"
SWITCH_OFF_VALUE = "off"
FENCE_BLOCK_PATTERN = re.compile(
    r"^[ \t]*(?P<fence>`{3,}|~{3,})[ \t]*(?P<language>[^\s`{]*)[^\n]*\n?"
    r"(?P<body>.*?)(?:^[ \t]*(?P=fence)[`~]*[ \t]*$|\Z)",
    re.MULTILINE | re.DOTALL,
)
ALL_DRAWING_FENCE_LANGUAGES = frozenset({"", "text", "txt", "plain", "plaintext", "ascii"})
INLINE_CODE_PATTERN = re.compile(r"(?<!`)(`+)(?!`).+?(?<!`)\1(?!`)")
QUOTE_PREFIX_PATTERN = re.compile(r"^\s*(?:>\s?)+")
HTML_COMMENT_PATTERN = re.compile(r"<!--|--!?>(?=\s*$)")
TOOL_LINE_NUMBER_PATTERN = re.compile(r"^\s*\d+(?:\t|→)")
RULE_LINE_PATTERN = re.compile(r"^[\s─━═╌╍┄┅┈┉-]+$")
TABLE_BLOCK_PATTERN = re.compile(
    r"^.*\|.*\n[ \t]*\|?(?:[ \t]*:?-+:?[ \t]*\|)+(?:[ \t]*:?-+:?)?[ \t]*$(?:\n.*\|.*)*",
    re.MULTILINE,
)
BOX_CHARACTER_PATTERN = re.compile(r"[─-╿]")
ASCII_BORDER_PATTERN = re.compile(r"\+[-=]{2,}\+|^[ \t|]*(?:(?:\|--[ \t]*|`--[ \t]+)[\w./-]|\+--[ \t]*[\w./-]+(?:[ \t]+#.*|[ \t]*)$)")
ASCII_EDGE_PATTERN = re.compile(r"<?-{2,}>|<?={2,}>|(?<!\))(?:^|\s)->(?=\s|$)")
ARROW_GLYPH_PATTERN = re.compile(r"[↑-⇿▲▶▼◀➔➜⟵-⟿]")
CONNECTOR_LINE_PATTERN = re.compile(r"^[\s|v^+<>=/\\─-╿←-⇿▲▶▼◀➔➜⟵-⟿-]+$")
VERTICAL_CONNECTOR_PATTERN = re.compile(r"[|v│┃║↑↓⇑⇓▲▼]|/\s+\\|\\\s+/|^\s*[/\\]\s*$")
MINIMUM_DRAWN_LINES = 2
ALL_TOOL_OUTPUT_RECORD_TYPES = frozenset(
    {"tool_result", "function_call_output", "custom_tool_call_output"}
)
ALL_TOOL_OUTPUT_KEYS = ("content", "output")
SYMBOL_CELL_PATTERN = re.compile(r'"\s*[←-⇿▲▼]\s*"')
TOOL_INPUT_KEY = "tool_input"
TOOL_NAME_KEY = "tool_name"
HOOK_EVENT_NAME = "PreToolUse"

DENY_REASON = (
    "This message draws a diagram out of text characters, so it was not sent. Say it in"
    " sentences or a list, use a Mermaid block, or send an image. Command output and file"
    " trees pass when a tool in this session printed those lines."
)
CLOSING_REPLY_NOTE = (
    "Your last reply drew a text-art diagram, which the user does not want. Use sentences,"
    " a list, a Mermaid block, or an image from now on."
)
