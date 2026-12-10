"""The levels of a stack and the section each level's pull request body carries."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from stack_command_constants.config.constants import (
    BODY_BLOCK_SEPARATOR,
    CHILD_BRANCH_SEPARATOR,
    COMMIT_LIST_ITEM_TEMPLATE,
    FIRST_LEVEL_POSITION,
    LINE_SEPARATOR,
    NOT_OPEN_LABEL,
    PULL_REQUEST_REFERENCE_TEMPLATE,
    STACK_BLOCK_END_MARKER,
    STACK_BLOCK_HEADING,
    STACK_BLOCK_START_MARKER,
    STACK_BLOCK_SUMMARY_TEMPLATE,
    STACK_TABLE_DIVIDER,
    STACK_TABLE_HEADER,
    STACK_TABLE_ROW_TEMPLATE,
    THIS_PULL_REQUEST_LABEL,
)


@dataclass(frozen=True)
class Commit:
    sha: str
    subject: str
    body: str


@dataclass(frozen=True)
class StackLevel:
    position: int
    branch: str
    base_branch: str
    all_commits: tuple[Commit, ...]

    @property
    def tip(self) -> str:
        return self.all_commits[-1].sha

    @property
    def title(self) -> str:
        return self.all_commits[0].subject


@dataclass
class LevelState:
    level: StackLevel
    line_count: int
    push_action: str = ""
    pull_request_action: str = ""
    pull_request_number: int | None = None
    pull_request_body: str = ""
    open_command: str = ""


def _level_branch_name(branch: str, position: int) -> str:
    if position == FIRST_LEVEL_POSITION:
        return branch
    return f"{branch}{CHILD_BRANCH_SEPARATOR}{position}"


def _group_commits(
    all_commits: Sequence[Commit], all_cut_shas: frozenset[str]
) -> list[tuple[Commit, ...]]:
    all_groups: list[tuple[Commit, ...]] = []
    all_pending: list[Commit] = []
    for each_commit in all_commits:
        all_pending.append(each_commit)
        if not all_cut_shas or each_commit.sha in all_cut_shas:
            all_groups.append(tuple(all_pending))
            all_pending = []
    if all_pending:
        all_groups.append(tuple(all_pending))
    return all_groups


def plan_levels(
    all_commits: Sequence[Commit],
    all_cut_shas: frozenset[str],
    branch: str,
    trunk: str,
) -> tuple[StackLevel, ...]:
    """Group the series into levels, each based on the level below it.

    ::

        c1 c2 c3, no cuts   -> feature (c1) on trunk, feature-2 (c2), feature-3 (c3)
        c1 c2 c3, cut c2    -> feature (c1 c2) on trunk, feature-2 (c3)

    Args:
        all_commits: The series, oldest first.
        all_cut_shas: The commits that end a level. With none, every commit ends one.
        branch: The branch for level 1. Level k goes on ``<branch>-k``.
        trunk: The branch level 1 merges into.

    Returns:
        The levels, bottom first.
    """
    all_levels: list[StackLevel] = []
    base_branch = trunk
    all_groups = _group_commits(all_commits, all_cut_shas)
    for each_position, each_group in enumerate(all_groups, start=FIRST_LEVEL_POSITION):
        level_branch = _level_branch_name(branch, each_position)
        all_levels.append(StackLevel(each_position, level_branch, base_branch, each_group))
        base_branch = level_branch
    return tuple(all_levels)


def _pull_request_label(each_state: LevelState, position: int) -> str:
    if each_state.level.position == position:
        return THIS_PULL_REQUEST_LABEL
    if each_state.pull_request_number is None:
        return NOT_OPEN_LABEL
    return PULL_REQUEST_REFERENCE_TEMPLATE.format(number=each_state.pull_request_number)


def render_stack_block(all_states: Sequence[LevelState], position: int) -> str:
    """Return the stack section for one level's pull request body.

    Args:
        all_states: Every level of the stack with its line count and pull request number.
        position: The level whose body the section goes in.

    Returns:
        The section between its start and end markers, with one table row per level.
    """
    current = all_states[position - FIRST_LEVEL_POSITION].level
    summary_line = STACK_BLOCK_SUMMARY_TEMPLATE.format(
        position=position, level_count=len(all_states), base_branch=current.base_branch
    )
    all_rows = [
        STACK_TABLE_ROW_TEMPLATE.format(
            position=each_state.level.position,
            branch=each_state.level.branch,
            pull_request=_pull_request_label(each_state, position),
            line_count=each_state.line_count,
        )
        for each_state in all_states
    ]
    all_lines = [
        STACK_BLOCK_START_MARKER,
        STACK_BLOCK_HEADING,
        "",
        summary_line,
        "",
        STACK_TABLE_HEADER,
        STACK_TABLE_DIVIDER,
        *all_rows,
        STACK_BLOCK_END_MARKER,
    ]
    return LINE_SEPARATOR.join(all_lines)


def with_stack_block(body: str, stack_block: str) -> str:
    """Return the body with its stack section replaced, or appended when it has none.

    Args:
        body: A pull request body that may already hold a stack section.
        stack_block: The new section, as ``render_stack_block`` returns it.

    Returns:
        The body with the text around the section kept as it was.
    """
    start_index = body.find(STACK_BLOCK_START_MARKER)
    end_index = body.find(STACK_BLOCK_END_MARKER)
    if start_index != -1 and end_index > start_index:
        after_index = end_index + len(STACK_BLOCK_END_MARKER)
        return body[:start_index] + stack_block + body[after_index:]
    stripped_body = body.rstrip()
    if not stripped_body:
        return stack_block + LINE_SEPARATOR
    return stripped_body + BODY_BLOCK_SEPARATOR + stack_block + LINE_SEPARATOR


def commit_message_body(level: StackLevel) -> str:
    """Return a pull request body drawn from the level's commit messages.

    ::

        one commit with a body    -> that body
        one commit with no body   -> its subject
        several commits           -> a list of their subjects, then each body

    Args:
        level: The level whose commits supply the text.

    Returns:
        The body text, without the stack section.
    """
    if len(level.all_commits) == 1:
        only_commit = level.all_commits[0]
        return only_commit.body.strip() or only_commit.subject
    all_subject_lines = [
        COMMIT_LIST_ITEM_TEMPLATE.format(subject=each_commit.subject)
        for each_commit in level.all_commits
    ]
    all_bodies = [
        each_commit.body.strip() for each_commit in level.all_commits if each_commit.body.strip()
    ]
    return BODY_BLOCK_SEPARATOR.join([LINE_SEPARATOR.join(all_subject_lines), *all_bodies])
