"""Open, retarget, and describe each stack level's pull request through the GitHub REST API."""

from __future__ import annotations

import json
import shlex
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from stack_command_constants.config.constants import (
    ACTION_FOUND,
    ACTION_OPENED,
    ACTION_PRINTED,
    ACTION_RETARGETED,
    BODY_FILE_ENCODING,
    BODY_FILE_NAME_TEMPLATE,
    OPEN_PULLS_ON_HEAD_ENDPOINT_TEMPLATE,
    PULL_ENDPOINT_TEMPLATE,
    PULLS_ENDPOINT_TEMPLATE,
    REPOSITORY_OWNER_SEPARATOR,
    UNREADABLE_PULL_REQUEST_MESSAGE,
)
from stack_git import CommandRunFatal
from stack_levels import LevelState, StackLevel, commit_message_body, render_stack_block, with_stack_block

GhRunner = Callable[[Sequence[str]], str]


@dataclass(frozen=True)
class OpenPullRequest:
    number: int
    base_branch: str
    body: str


def _parse_pull_request(raw_pull_request: object) -> OpenPullRequest:
    if not isinstance(raw_pull_request, dict):
        raise CommandRunFatal(UNREADABLE_PULL_REQUEST_MESSAGE.format(text=raw_pull_request))
    raw_base = raw_pull_request.get("base")
    base_branch = raw_base.get("ref") if isinstance(raw_base, dict) else None
    raw_number = raw_pull_request.get("number")
    if not isinstance(raw_number, int) or not isinstance(base_branch, str):
        raise CommandRunFatal(UNREADABLE_PULL_REQUEST_MESSAGE.format(text=raw_pull_request))
    raw_body = raw_pull_request.get("body")
    return OpenPullRequest(raw_number, base_branch, raw_body if isinstance(raw_body, str) else "")


def _find_open_pull_request(repository: str, branch: str, gh: GhRunner) -> OpenPullRequest | None:
    owner = repository.split(REPOSITORY_OWNER_SEPARATOR)[0]
    endpoint = OPEN_PULLS_ON_HEAD_ENDPOINT_TEMPLATE.format(
        repository=repository, owner=owner, branch=quote(branch, safe="")
    )
    all_pull_requests = json.loads(gh(["api", endpoint]))
    if not isinstance(all_pull_requests, list):
        raise CommandRunFatal(UNREADABLE_PULL_REQUEST_MESSAGE.format(text=all_pull_requests))
    return _parse_pull_request(all_pull_requests[0]) if all_pull_requests else None


def _open_command(repository: str, level: StackLevel, body_path: Path) -> list[str]:
    return [
        "gh",
        "api",
        PULLS_ENDPOINT_TEMPLATE.format(repository=repository),
        "-X",
        "POST",
        "-f",
        f"title={level.title}",
        "-f",
        f"head={level.branch}",
        "-f",
        f"base={level.base_branch}",
        "-F",
        f"body=@{body_path}",
    ]


def _patch_pull_request(
    repository: str, number: int, all_field_arguments: Sequence[str], gh: GhRunner
) -> None:
    endpoint = PULL_ENDPOINT_TEMPLATE.format(repository=repository, number=number)
    gh(["api", endpoint, "-X", "PATCH", *all_field_arguments])


def _write_body(directory: Path, position: int, body: str) -> Path:
    body_path = directory / BODY_FILE_NAME_TEMPLATE.format(position=position)
    body_path.write_text(body, encoding=BODY_FILE_ENCODING)
    return body_path


def _adopt_existing(
    repository: str, each_state: LevelState, existing: OpenPullRequest, gh: GhRunner
) -> None:
    level = each_state.level
    each_state.pull_request_number = existing.number
    each_state.pull_request_body = existing.body
    each_state.pull_request_action = ACTION_FOUND
    if existing.base_branch != level.base_branch:
        _patch_pull_request(repository, existing.number, ["-f", f"base={level.base_branch}"], gh)
        each_state.pull_request_action = ACTION_RETARGETED


def open_or_retarget(
    repository: str,
    all_states: Sequence[LevelState],
    all_bodies_by_position: Mapping[int, str],
    body_directory: Path,
    should_print_open: bool,
    gh: GhRunner,
) -> None:
    """Open each level's pull request, or set the base of one already open on its branch.

    Args:
        repository: The ``owner/name`` repository.
        all_states: The levels, bottom first, updated in place with each pull request.
        all_bodies_by_position: Body text by level for pull requests not yet open.
        body_directory: Where each body file is written for ``gh api -F body=@PATH``.
        should_print_open: Whether to record each open command for the caller to run.
        gh: Runs ``gh`` with the given arguments and returns its output.

    Raises:
        CommandRunFatal: GitHub answered with something this command cannot read.
    """
    for each_state in all_states:
        level = each_state.level
        existing = _find_open_pull_request(repository, level.branch, gh)
        if existing is not None:
            _adopt_existing(repository, each_state, existing, gh)
            continue
        initial_body = all_bodies_by_position.get(level.position) or commit_message_body(level)
        body = with_stack_block(initial_body, render_stack_block(all_states, level.position))
        command = _open_command(repository, level, _write_body(body_directory, level.position, body))
        if should_print_open:
            each_state.open_command = shlex.join(command)
            each_state.pull_request_action = ACTION_PRINTED
            continue
        created = _parse_pull_request(json.loads(gh(command[1:])))
        each_state.pull_request_number = created.number
        each_state.pull_request_body = created.body or body
        each_state.pull_request_action = ACTION_OPENED


def refresh_stack_blocks(
    repository: str, all_states: Sequence[LevelState], body_directory: Path, gh: GhRunner
) -> None:
    """Rewrite each open pull request's stack section when its numbers or line counts moved.

    Args:
        repository: The ``owner/name`` repository.
        all_states: The levels, bottom first, with the pull requests found or opened.
        body_directory: Where each new body file is written.
        gh: Runs ``gh`` with the given arguments and returns its output.
    """
    for each_state in all_states:
        if each_state.pull_request_number is None:
            continue
        stack_block = render_stack_block(all_states, each_state.level.position)
        refreshed = with_stack_block(each_state.pull_request_body, stack_block)
        if refreshed == each_state.pull_request_body:
            continue
        body_path = _write_body(body_directory, each_state.level.position, refreshed)
        body_field = ["-F", f"body=@{body_path}"]
        _patch_pull_request(repository, each_state.pull_request_number, body_field, gh)
        each_state.pull_request_body = refreshed
