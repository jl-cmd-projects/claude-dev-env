"""Every harness tool name a hook matches, by role, so each check names a role and not a harness."""

from __future__ import annotations

BASH_TOOL_NAME: str = "Bash"
POWERSHELL_TOOL_NAME: str = "PowerShell"
WRITE_TOOL_NAME: str = "Write"
EDIT_TOOL_NAME: str = "Edit"
MULTI_EDIT_TOOL_NAME: str = "MultiEdit"
APPLY_PATCH_TOOL_NAME: str = "apply_patch"

ALL_BASH_AND_POWERSHELL_TOOL_NAMES: frozenset[str] = frozenset(
    {BASH_TOOL_NAME, POWERSHELL_TOOL_NAME}
)
ALL_WRITE_EDIT_MULTI_EDIT_TOOL_NAMES: frozenset[str] = frozenset(
    {WRITE_TOOL_NAME, EDIT_TOOL_NAME, MULTI_EDIT_TOOL_NAME}
)
ALL_WRITE_EDIT_MULTI_EDIT_APPLY_PATCH_TOOL_NAMES: frozenset[str] = frozenset(
    ALL_WRITE_EDIT_MULTI_EDIT_TOOL_NAMES | {APPLY_PATCH_TOOL_NAME}
)

ASK_USER_QUESTION_TOOL_NAME: str = "AskUserQuestion"
CODEX_QUESTION_TOOL_NAME: str = "request_user_input"
CODEX_ASYNC_QUESTION_TOOL_NAME: str = "request_user_input_async"
ALL_NATIVE_QUESTION_TOOL_NAMES: frozenset[str] = frozenset(
    {ASK_USER_QUESTION_TOOL_NAME, CODEX_QUESTION_TOOL_NAME, CODEX_ASYNC_QUESTION_TOOL_NAME}
)
ALL_DECISION_CARD_TOOL_NAMES: frozenset[str] = frozenset(
    {"mcp__hearthbot__ask_decision", "mcp__hearthbot__request_decision"}
)
ALL_QUESTION_TOOL_NAMES: frozenset[str] = ALL_NATIVE_QUESTION_TOOL_NAMES | ALL_DECISION_CARD_TOOL_NAMES
ALL_CHAT_MESSAGE_TOOL_NAMES: frozenset[str] = frozenset(
    {
        "mcp__hearthbot__reply",
        "mcp__hearthbot__post_message",
        "mcp__hearthbot__update_message",
        "mcp__hearthbot__this_task",
    }
)
ALL_USER_FACING_TOOL_NAMES: frozenset[str] = ALL_QUESTION_TOOL_NAMES | ALL_CHAT_MESSAGE_TOOL_NAMES
STATUS_CHECKLIST_TOOL_NAME: str = "mcp__hearthbot__update_status"
HOOK_MATCHER_SEPARATOR: str = "|"


def hook_matcher(all_tool_names: frozenset[str]) -> str:
    """Return the hooks.json matcher that names exactly these tools, in sorted order.

    ::

        hook_matcher(frozenset({"Edit", "Bash"}))  -> "Bash|Edit"
    """
    return HOOK_MATCHER_SEPARATOR.join(sorted(all_tool_names))
