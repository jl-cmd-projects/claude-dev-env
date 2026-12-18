"""Read what a message or question tool call shows the user, whatever harness made the call.

Claude Code and Codex end a turn with a final message, but a Claude Duet
session talks to the user through tool calls such as ``mcp__hearthbot__reply``.
``user_facing_text`` returns the prose of such a call, so a check on what the
user reads can run on the call before it posts::

    {"text": "Done. Should I push?"}                           -> "Done. Should I push?"
    {"questions": [{"question": "Ship it?", "options": [{"label": "Yes"}]}]}
                                                               -> "Ship it?\n\nYes"
    {"message_id": "cmsg_1", "attached_outputs": [...]}       -> ""

Only the fields in ``ALL_PROSE_FIELD_NAMES`` count, at any depth, so ids,
links and file paths stay out.
"""

from __future__ import annotations

from collections.abc import Iterator

from hooks_constants.user_messages_constants import ALL_PROSE_FIELD_NAMES, PARAGRAPH_SEPARATOR


def _prose_runs(field_value: object, is_prose: bool) -> Iterator[str]:
    if isinstance(field_value, str):
        if is_prose and field_value.strip():
            yield field_value.strip()
        return
    if isinstance(field_value, list):
        for each_item in field_value:
            yield from _prose_runs(each_item, is_prose)
        return
    if isinstance(field_value, dict):
        for each_name, each_value in field_value.items():
            yield from _prose_runs(each_value, each_name in ALL_PROSE_FIELD_NAMES)


def user_facing_text(all_tool_input_fields: object) -> str:
    """Return the prose a message or question tool call shows the user, one paragraph per field."""
    return PARAGRAPH_SEPARATOR.join(_prose_runs(all_tool_input_fields, is_prose=False))
