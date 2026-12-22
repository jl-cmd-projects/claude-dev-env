"""The tool input fields that hold what a message tool shows the user."""

from __future__ import annotations

ALL_PROSE_FIELD_NAMES = frozenset(
    {
        "blocked_reason",
        "blocks",
        "body",
        "card",
        "columns",
        "context",
        "description",
        "done_note",
        "fields",
        "header",
        "label",
        "new_update",
        "options",
        "preview",
        "question",
        "questions",
        "reason",
        "rows",
        "text",
        "title",
        "value",
    }
)
PARAGRAPH_SEPARATOR = "\n\n"
