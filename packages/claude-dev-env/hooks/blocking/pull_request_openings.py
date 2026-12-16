"""Read each pull request a tool call opens: its base, head, title, body, folder and diff."""

from __future__ import annotations

import os
import shlex
import sys
import tempfile
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from itertools import product
from pathlib import Path

from blocking import followup_pr_dedupe as dedupe
from blocking.gate_run_reads import ReadSlice, child_stdout
from blocking.merge_review_gate_parts.create_folders import all_placed_creates
from blocking.merge_review_gate_parts.create_options import all_option_values
from blocking.merge_review_gate_parts.quoted_lines import quote_aware_lines
from hooks_constants import pull_request_openings_constants as openings
from hooks_constants.followup_pr_dedupe_constants import ALL_REPOSITORY_OPTIONS
from hooks_constants.pytest_invocation import unquoted_token
from hooks_constants.shell_command_pipeline import (
    operator_aware_tokens,
    segments_with_following_operator,
)
from hooks_constants.shell_command_segments import git_subcommand_tokens
from hooks_constants.shell_command_wrappers import segment_program_and_arguments


@dataclass(frozen=True)
class Opening:
    """One pull request a call opens.

    Attributes:
        repository: The ``owner/name`` the call names, or empty for the checkout's own.
        base: The target branch, or empty for the default branch or a shell variable.
        head: The source branch, or empty for the one checked out.
        title: The title, or empty.
        body: The body, or empty when the hook cannot read it.
        text: The shell command and each ``.md`` or ``.txt`` file it names.
        folder: The checkout the call runs in, or None for the process folder.
        is_readable: False when the same command commits or checks out a branch as well.
    """

    repository: str
    base: str
    head: str
    title: str
    body: str
    text: str
    folder: str | None
    is_readable: bool = True


def read(all_words: Iterable[str], folder: str | None, text: str | None) -> str | None:
    """Return what a short read-only command prints, or None when it fails or runs too long."""
    seconds = openings.READ_SECONDS
    return child_stdout(list(all_words), seconds, ReadSlice.FOLLOWUP, folder, None, text)


def normalized_command(all_payload_fields: Mapping[str, object]) -> str:
    """Return the call's shell command with Git Bash paths written the way Python opens them."""
    command = dedupe.shell_command(all_payload_fields) or ""
    if sys.platform == openings.WINDOWS_PLATFORM:
        command = openings.GIT_BASH_DRIVE_PATTERN.sub(r"\1:/", command)
        temporary_folder = Path(tempfile.gettempdir()).as_posix()
        command = openings.GIT_BASH_TEMPORARY_PATTERN.sub(temporary_folder, command)
    return command


def with_named_files(command: str, folder: str | None) -> str:
    """Return the command followed by the text of each ``.md`` or ``.txt`` file it names."""
    all_texts = [command]
    for each_name in openings.BODY_FILE_PATTERN.findall(command):
        body_file = Path(folder or "", os.path.expanduser(each_name))
        if body_file.is_file():
            all_texts.append(body_file.read_text(encoding="utf-8", errors="replace"))
    return openings.FILE_SEPARATOR.join(all_texts)


def workflow_opening(command: str) -> dict[str, str] | None:
    """Return the inputs of the first ``gh workflow run`` when they name a head and a title."""
    all_runs = dedupe.all_pull_request_argument_lists(command, openings.ALL_WORKFLOW_RUN_WORDS, "")
    all_inputs = [
        openings.FIELD_OPTION_PATTERN.sub("", unquoted_token(each_word)).split("=", 1)
        for each_word in next(all_runs, [])
    ]
    text_by_input = {each_input[0]: each_input[-1] for each_input in all_inputs}
    return text_by_input if text_by_input.keys() >= openings.ALL_OPENING_INPUT_NAMES else None


def _opening(all_fields: Mapping[str, object], folder: str | None, command: str) -> Opening:
    all_repository_names = (all_fields.get("owner"), all_fields.get("repo"))
    base, head, title, body = (
        "" if command and openings.EXPANSION_PATTERN.match(each_text) else each_text
        for each_text in (str(all_fields.get(each) or "") for each in openings.ALL_FIELD_NAMES)
    )
    return Opening(
        repository=openings.NAME_SEPARATOR.join(str(each) for each in all_repository_names if each),
        base=base,
        head=head,
        title=title,
        body=body,
        text=with_named_files(command, folder),
        folder=folder,
    )


def opening_from_words(all_words: list[str], folder: str | None, command: str) -> Opening:
    """Return the pull request the options of one create name."""
    all_fields = {
        "repo": dedupe.option_value(all_words, ALL_REPOSITORY_OPTIONS),
        "base": next(iter(all_option_values(all_words, "--base", "B")), ""),
        "head": next(iter(all_option_values(all_words, "--head", "H")), ""),
        "title": dedupe.title_from_arguments(all_words),
        "body": dedupe.body_from_arguments(all_words, folder or ""),
    }
    return _opening(all_fields, folder, command)


def moves_branch(command: str) -> bool:
    """Return whether a shell command commits or checks out a branch, outside quoted text."""
    return any(
        openings.BRANCH_MOVE_PATTERN.match(
            shlex.join((program, *git_subcommand_tokens(all_arguments)))
        )
        for each_line in quote_aware_lines(command) or []
        for each_segment, _ in segments_with_following_operator(
            operator_aware_tokens(each_line, True) or []
        )
        for program, all_arguments in [segment_program_and_arguments(each_segment)]
    )


def all_openings(all_payload_fields: Mapping[str, object]) -> Iterator[Opening]:
    """Yield each pull request one tool call opens.

    ::

        gh pr create, gh pr new, pull_request.py create  -> one for each, in its own folder
        git commit -m x && gh pr create                  -> one, with is_readable False
        gh workflow run <file> -f head=h -f title=t      -> one, from the inputs
        a create_pull_request tool                       -> one, from its fields
        gh pr create --help, or any other command        -> nothing

    Args:
        all_payload_fields: The parsed PreToolUse input.
    """
    working_directory = all_payload_fields.get("cwd")
    folder = working_directory if isinstance(working_directory, str) else None
    command = normalized_command(all_payload_fields)
    all_fields = dedupe.create_tool_fields(all_payload_fields) or workflow_opening(command)
    if all_fields:
        yield _opening(all_fields, folder, command)
    all_creates = [
        each_create
        for each_create in all_placed_creates(command, folder)
        if each_create.is_folder_followed
        and openings.ALL_HELP_OPTIONS.isdisjoint(each_create.all_arguments)
    ]
    for each_create in all_creates:
        opening = opening_from_words(list(each_create.all_arguments), each_create.folder, command)
        is_readable = each_create.is_head_settled or not moves_branch(command)
        yield replace(opening, is_readable=is_readable)


def _base_remote(opening: Opening) -> str:
    remote_text = (read(openings.ALL_REMOTE_WORDS, opening.folder, None) or "").lower()
    all_matches = (
        each_line.split(".")[1]
        for each_line in openings.URL_END_PATTERN.sub("", remote_text).splitlines()
        if each_line.endswith(opening.repository.lower() or openings.GH_DEFAULT_REMOTE_END)
    )
    return next(all_matches, "" if opening.repository else openings.ORIGIN_REMOTE)


def diff_against_base(opening: Opening, all_diff_words: Iterable[str]) -> str:
    """Return what a ``git diff`` prints for the pull request, or empty text when git cannot say.

    Args:
        opening: The pull request.
        all_diff_words: The diff command without its range.
    """
    branch = opening.head.rpartition(openings.HEAD_OWNER_SEPARATOR)[2]
    remote = _base_remote(opening)
    all_bases = [opening.base] if opening.base else openings.ALL_DEFAULT_BASES
    all_heads = [branch, f"{openings.ORIGIN_REMOTE}/{branch}"] if branch else ["HEAD"]
    all_ranges = (f"{remote}/{base}...{head}" for base, head in product(all_bases, all_heads))
    all_answers = (read((*all_diff_words, each, "--"), opening.folder, None) for each in all_ranges)
    return next(filter(None, all_answers), "")
