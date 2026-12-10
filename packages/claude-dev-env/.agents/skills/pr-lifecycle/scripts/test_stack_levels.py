"""Behaviour tests for how the stack command groups commits and writes each body's stack section."""

from __future__ import annotations

import sys
from pathlib import Path

_SCRIPTS_DIRECTORY = Path(__file__).resolve().parent
if str(_SCRIPTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIRECTORY))

from stack_levels import Commit, LevelState, commit_message_body, plan_levels, render_stack_block, with_stack_block

ALL_SERIES = (
    Commit("a1", "feat: add a", "Why a exists."),
    Commit("b2", "feat: add b", ""),
    Commit("c3", "feat: add c", ""),
)


def test_no_cuts_puts_each_commit_on_its_own_level_based_on_the_one_below() -> None:
    all_levels = plan_levels(ALL_SERIES, frozenset(), "topic", "main")
    assert [(each.branch, each.base_branch) for each in all_levels] == [
        ("topic", "main"),
        ("topic-2", "topic"),
        ("topic-3", "topic-2"),
    ]


def test_a_cut_ends_a_level_and_the_rest_form_the_next() -> None:
    all_levels = plan_levels(ALL_SERIES, frozenset({"b2"}), "topic", "main")
    assert [[each_commit.sha for each_commit in each.all_commits] for each in all_levels] == [
        ["a1", "b2"],
        ["c3"],
    ]


def test_a_one_commit_level_takes_the_commit_body_and_a_longer_one_lists_subjects() -> None:
    first_level, second_level = plan_levels(ALL_SERIES, frozenset({"a1"}), "topic", "main")
    assert commit_message_body(first_level) == "Why a exists."
    assert commit_message_body(second_level) == "- feat: add b\n- feat: add c"


def test_the_section_marks_this_level_and_links_the_others() -> None:
    all_levels = plan_levels(ALL_SERIES, frozenset(), "topic", "main")
    all_states = [LevelState(each, line_count=10) for each in all_levels]
    all_states[0].pull_request_number = 41
    section = render_stack_block(all_states, 2)
    assert "Level 2 of 3. This pull request merges into `topic`" in section
    assert "| 1 | `topic` | #41 | 10 |" in section
    assert "| 2 | `topic-2` | this pull request | 10 |" in section
    assert "| 3 | `topic-3` | not open yet | 10 |" in section


def test_the_stack_section_is_replaced_in_place_and_the_text_around_it_kept() -> None:
    body = "Intro.\n\n<!-- cde-stack:start -->\nold\n<!-- cde-stack:end -->\n\nOutro.\n"
    replaced = with_stack_block(body, "<!-- cde-stack:start -->\nnew\n<!-- cde-stack:end -->")
    assert replaced == "Intro.\n\n<!-- cde-stack:start -->\nnew\n<!-- cde-stack:end -->\n\nOutro.\n"


def test_a_body_without_a_section_gets_one_appended() -> None:
    assert with_stack_block("Intro.\n", "S") == "Intro.\n\nS\n"
