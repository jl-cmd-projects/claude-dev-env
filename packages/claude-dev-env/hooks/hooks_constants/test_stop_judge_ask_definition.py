"""Behavioral tests that every ask tool runs the needless-ask judge, and that both judges read one definition of a needed ask."""

import json
from pathlib import Path

from hooks_constants.stop_judge_constants import (
    ASK_JUDGE_STATUS_MESSAGE,
    JUDGE_RULES,
    NEEDED_ASK_CRITERIA,
    NEEDLESS_ASK_EXAMPLES,
    REPLY_ASK_JUDGE_STATUS_MESSAGE,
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


def test_one_prompt_hook_judges_every_tool_that_can_ask_the_user() -> None:
    all_judges = _ask_judge_groups()
    assert len(all_judges) == 1
    matcher, judge_hook = all_judges[0]
    assert judge_hook["type"] == "prompt"
    assert judge_hook["continueOnBlock"] is True
    assert set(matcher.split("|")) >= set(ALL_ASK_TOOL_NAMES)


def test_chat_message_judge_reads_the_tool_input_and_the_shared_definition() -> None:
    judge_prompt = _ask_judge_groups()[0][1]["prompt"]
    assert "$ARGUMENTS" in judge_prompt
    assert NEEDED_ASK_CRITERIA in judge_prompt
    assert NEEDLESS_ASK_EXAMPLES in judge_prompt


def test_one_prompt_stop_hook_judges_the_closing_reply() -> None:
    all_groups = json.loads(HOOKS_CONFIG_PATH.read_text(encoding="utf-8-sig"))["hooks"]["Stop"]
    all_judges = [each_hook for each_group in all_groups for each_hook in each_group["hooks"] if each_hook["type"] == "prompt"]
    assert [each_judge["statusMessage"] for each_judge in all_judges] == [REPLY_ASK_JUDGE_STATUS_MESSAGE]
    judge_prompt = all_judges[0]["prompt"]
    assert "$ARGUMENTS" in judge_prompt
    assert "stop_hook_active is true" in judge_prompt
    assert NEEDED_ASK_CRITERIA in judge_prompt
    assert NEEDLESS_ASK_EXAMPLES in judge_prompt


def test_stop_judge_reads_the_same_definition_of_a_needed_ask() -> None:
    assert NEEDED_ASK_CRITERIA in JUDGE_RULES
    assert NEEDLESS_ASK_EXAMPLES in JUDGE_RULES


def test_definition_names_the_past_needless_asks_as_needless() -> None:
    assert "approve again after a push" in NEEDLESS_ASK_EXAMPLES
    assert "pushing to a branch or pull request the agent drives" in NEEDLESS_ASK_EXAMPLES
    assert "already said yes to" in NEEDLESS_ASK_EXAMPLES
    assert "work the user paused or stopped" in NEEDLESS_ASK_EXAMPLES
    assert "which implementation approach, order, or fix round" in NEEDLESS_ASK_EXAMPLES
