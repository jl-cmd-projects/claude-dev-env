"""Behavioral tests that every ask tool runs the needless-ask judge, and that both judges read one definition of a needed ask."""

import json
import re
from pathlib import Path

import pytest

from hooks_constants.ask_judge_constants import HOOK_INPUT_PLACEHOLDER, NEEDED_ASK_PROMPT
from hooks_constants.stop_judge_constants import (
    ASK_JUDGE_STATUS_MESSAGE,
    JUDGE_RULES,
    NEEDED_ASK_CRITERIA,
    NEEDLESS_ASK_EXAMPLES,
)

HOOKS_CONFIG_PATH = Path(__file__).resolve().parent.parent / "hooks.json"
ALL_ASK_TOOL_NAMES = (
    "mcp__hearthbot__reply",
    "mcp__hearthbot__post_message",
    "mcp__hearthbot__update_message",
    "mcp__hearthbot__ask_decision",
    "mcp__hearthbot__this_task",
    "AskUserQuestion",
)


def _ask_judge_groups() -> list[tuple[str, dict]]:
    all_registrations = json.loads(HOOKS_CONFIG_PATH.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    return [
        (each_group.get("matcher", ""), each_hook)
        for each_group in all_registrations
        for each_hook in each_group["hooks"]
        if each_hook.get("statusMessage") == ASK_JUDGE_STATUS_MESSAGE
    ]


def test_one_command_hook_judges_every_tool_that_can_ask_the_user() -> None:
    all_judges = _ask_judge_groups()
    assert len(all_judges) == 1
    matcher, judge_hook = all_judges[0]
    assert judge_hook["type"] == "command"
    assert judge_hook["command"].endswith("blocking/ask_judge.py")
    assert set(matcher.split("|")) >= set(ALL_ASK_TOOL_NAMES)


def test_chat_message_judge_reads_the_tool_input_and_the_shared_definition() -> None:
    assert HOOK_INPUT_PLACEHOLDER in NEEDED_ASK_PROMPT
    assert NEEDED_ASK_CRITERIA in NEEDED_ASK_PROMPT
    assert NEEDLESS_ASK_EXAMPLES in NEEDED_ASK_PROMPT


def test_stop_judge_reads_the_same_definition_of_a_needed_ask() -> None:
    assert NEEDED_ASK_CRITERIA in JUDGE_RULES
    assert NEEDLESS_ASK_EXAMPLES in JUDGE_RULES


def test_definition_names_the_past_needless_asks_as_needless() -> None:
    assert "approve again after a push" in NEEDLESS_ASK_EXAMPLES
    assert "pushing to a branch or pull request the agent drives" in NEEDLESS_ASK_EXAMPLES
    assert "already said yes to" in NEEDLESS_ASK_EXAMPLES
    assert "work the user paused or stopped" in NEEDLESS_ASK_EXAMPLES
    assert "which implementation approach, order, or fix round" in NEEDLESS_ASK_EXAMPLES
    assert "how much to spend, of credits" in NEEDLESS_ASK_EXAMPLES


def test_definition_names_pull_request_housekeeping_asks_as_needless() -> None:
    assert "watching a pull request the agent opened or fixing its checks" in NEEDLESS_ASK_EXAMPLES
    assert "marking that pull request ready" in NEEDLESS_ASK_EXAMPLES
    assert "choosing a merge method the repository or the user already sets" in NEEDLESS_ASK_EXAMPLES


def test_definition_names_overriding_a_check_and_a_required_second_branch_as_needless() -> None:
    assert "overriding a check whose cause is known and can be fixed" in NEEDLESS_ASK_EXAMPLES
    assert "also when it pushes a second branch" in NEEDLESS_ASK_EXAMPLES
    assert "push only to its own branch" not in NEEDED_ASK_CRITERIA


@pytest.mark.parametrize(
    "file_name",
    [
        "AGENTS.md",
        ".agents/skills/orchestrator/reference/oversee-delegated-work.md",
        "hooks/hooks_constants/spawn_oversight_hook_constants.py",
        "hooks/hooks_constants/stop_judge_constants.py",
    ],
)
def test_every_list_of_reasons_to_ask_names_a_new_charge_and_no_plain_cost(file_name: str) -> None:
    text = (HOOKS_CONFIG_PATH.parent.parent / file_name).read_text(encoding="utf-8")
    assert "new charge" in text
    assert re.search(r"\ba cost,|, cost,|or cost\b|spending money", text) is None
