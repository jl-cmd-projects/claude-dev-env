"""Every hook names user-facing tools through ``tool_names``, so a new harness tool is added in one place."""

from __future__ import annotations

import ast
import json
from pathlib import Path

from hooks_constants.tool_names import (
    ALL_CHAT_MESSAGE_TOOL_NAMES,
    ALL_USER_FACING_TOOL_NAMES,
    hook_matcher,
)

HOOKS_DIRECTORY = Path(__file__).resolve().parent.parent
REGISTRY_PATH = Path(__file__).resolve().parent / "tool_names.py"


def _production_python_files() -> list[Path]:
    return [
        each_path
        for each_path in sorted(HOOKS_DIRECTORY.rglob("*.py"))
        if not each_path.name.startswith("test_")
        and each_path.name != "conftest.py"
        and "__pycache__" not in each_path.parts
        and each_path != REGISTRY_PATH
    ]


def test_should_name_user_facing_tools_only_in_the_registry() -> None:
    all_strays = [
        f"{each_path.relative_to(HOOKS_DIRECTORY)}:{each_node.lineno} {each_node.value}"
        for each_path in _production_python_files()
        for each_node in ast.walk(ast.parse(each_path.read_text(encoding="utf-8")))
        if isinstance(each_node, ast.Constant) and each_node.value in ALL_USER_FACING_TOOL_NAMES
    ]
    assert all_strays == []


def test_should_match_every_user_facing_tool_wherever_hooks_json_matches_a_chat_message_tool() -> None:
    all_events = json.loads((HOOKS_DIRECTORY / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    all_chat_matchers = {
        each_group["matcher"]
        for each_groups in all_events.values()
        for each_group in each_groups
        if any(each_name in str(each_group.get("matcher", "")) for each_name in ALL_CHAT_MESSAGE_TOOL_NAMES)
    }
    assert all_chat_matchers == {hook_matcher(ALL_USER_FACING_TOOL_NAMES)}
