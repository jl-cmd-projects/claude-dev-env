"""Publish a commit series as stacked branches and pull requests.

Each level of the stack is a run of commits. Level 1 goes on the named branch,
level k on ``<branch>-k``, and each pull request merges into the level below
it, level 1 into the trunk::

    origin/main..HEAD = c1 c2 c3, no --cut   -> branch (c1), branch-2 (c2), branch-3 (c3)
    the same series with --cut c2            -> branch (c1 c2), branch-2 (c3)
    a second run with nothing changed        -> every branch and pull request unchanged

With ``--print-open`` the command pushes the branches and prints each
``gh api`` command that would open a pull request, for repositories whose
hooks check each pull request open. Run those, then rerun the command to link
the levels to each other.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from stack_command_constants.config.constants import (
    BODY_FILE_ARGUMENT_MESSAGE,
    BODY_FILE_ARGUMENT_SEPARATOR,
    BODY_FILE_ENCODING,
    BODY_FILE_LEVEL_MESSAGE,
    DEFAULT_HEAD_REVISION,
    DEFAULT_REMOTE_NAME,
    DEFAULT_TRUNK_NAME,
    EXIT_COMMAND_FAILED,
    EXIT_REFUSED,
    FIRST_LEVEL_POSITION,
    JSON_INDENT,
    LINE_SEPARATOR,
    PRINT_OPEN_NEEDS_DIRECTORY_MESSAGE,
)
from stack_git import (
    CommandRunFatal,
    StackRunFatal,
    level_line_count,
    push_level,
    read_series,
    resolve_cuts,
    run_command,
)
from stack_levels import LevelState, plan_levels
from stack_pull_requests import GhRunner, open_or_retarget, refresh_stack_blocks


def _parse_body_files(all_arguments: Sequence[str], level_count: int) -> dict[int, str]:
    all_bodies_by_position: dict[int, str] = {}
    for each_argument in all_arguments:
        position_text, separator, path_text = each_argument.partition(BODY_FILE_ARGUMENT_SEPARATOR)
        if not separator or not position_text.isdigit() or not path_text:
            raise StackRunFatal(BODY_FILE_ARGUMENT_MESSAGE.format(argument=each_argument))
        position = int(position_text)
        if not FIRST_LEVEL_POSITION <= position <= level_count:
            raise StackRunFatal(
                BODY_FILE_LEVEL_MESSAGE.format(position=position, level_count=level_count)
            )
        all_bodies_by_position[position] = Path(path_text).read_text(encoding=BODY_FILE_ENCODING)
    return all_bodies_by_position


def _summary(all_states: Sequence[LevelState]) -> list[dict[str, object]]:
    return [
        {
            "level": each_state.level.position,
            "branch": each_state.level.branch,
            "base": each_state.level.base_branch,
            "tip": each_state.level.tip,
            "commits": len(each_state.level.all_commits),
            "lines": each_state.line_count,
            "push": each_state.push_action,
            "pull_request": each_state.pull_request_number,
            "pull_request_action": each_state.pull_request_action,
            "open_command": each_state.open_command,
        }
        for each_state in all_states
    ]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--repo", required=True, help="owner/name of the GitHub repository")
    parser.add_argument("--branch", required=True, help="branch for level 1; level k goes on BRANCH-k")
    parser.add_argument("--trunk", default=DEFAULT_TRUNK_NAME)
    parser.add_argument("--remote", default=DEFAULT_REMOTE_NAME)
    parser.add_argument("--head", default=DEFAULT_HEAD_REVISION)
    parser.add_argument("--checkout", type=Path, default=Path.cwd())
    parser.add_argument("--cut", action="append", default=[], help="end a level after this commit")
    parser.add_argument(
        "--body-file", action="append", default=[], help="LEVEL=PATH body for a new pull request"
    )
    parser.add_argument("--body-directory", type=Path, help="where body files are written")
    parser.add_argument("--rewrite", dest="should_rewrite", action="store_true")
    parser.add_argument("--print-open", dest="should_print_open", action="store_true")
    parser.add_argument("--dry-run", dest="is_dry_run", action="store_true")
    return parser


def _measured_levels(arguments: argparse.Namespace) -> list[LevelState]:
    checkout: Path = arguments.checkout
    base_revision = f"{arguments.remote}/{arguments.trunk}"
    all_commits = read_series(checkout, base_revision, arguments.head)
    all_cut_shas = resolve_cuts(checkout, arguments.cut, all_commits, base_revision, arguments.head)
    all_levels = plan_levels(all_commits, all_cut_shas, arguments.branch, arguments.trunk)
    return [LevelState(each_level, level_line_count(checkout, each_level)) for each_level in all_levels]


def _publish(arguments: argparse.Namespace, gh: GhRunner, body_directory: Path) -> list[LevelState]:
    all_states = _measured_levels(arguments)
    all_bodies_by_position = _parse_body_files(arguments.body_file, len(all_states))
    if arguments.is_dry_run:
        return all_states
    for each_state in all_states:
        each_state.push_action = push_level(
            arguments.checkout, arguments.remote, each_state.level, arguments.should_rewrite
        )
    open_or_retarget(
        arguments.repo,
        all_states,
        all_bodies_by_position,
        body_directory,
        arguments.should_print_open,
        gh,
    )
    refresh_stack_blocks(arguments.repo, all_states, body_directory, gh)
    return all_states


def _publish_in_body_directory(arguments: argparse.Namespace, gh: GhRunner) -> list[LevelState]:
    if arguments.body_directory is not None:
        arguments.body_directory.mkdir(parents=True, exist_ok=True)
        return _publish(arguments, gh, arguments.body_directory)
    with tempfile.TemporaryDirectory() as scratch_directory:
        return _publish(arguments, gh, Path(scratch_directory))


def main(all_arguments: Sequence[str], *, gh: GhRunner) -> int:
    """Publish the stack and print a JSON summary with one entry per level.

    Args:
        all_arguments: The command-line arguments, without the program name.
        gh: Runs ``gh`` with the given arguments and returns its output.

    Returns:
        0 when published, 1 when the series or remote state is refused, 2 when a command failed.
    """
    arguments = _build_parser().parse_args(list(all_arguments))
    if arguments.should_print_open and arguments.body_directory is None:
        sys.stderr.write(PRINT_OPEN_NEEDS_DIRECTORY_MESSAGE)
        return EXIT_REFUSED
    try:
        all_states = _publish_in_body_directory(arguments, gh)
    except StackRunFatal as refusal:
        sys.stderr.write(str(refusal))
        return EXIT_REFUSED
    except CommandRunFatal as failure:
        sys.stderr.write(str(failure))
        return EXIT_COMMAND_FAILED
    sys.stdout.write(json.dumps(_summary(all_states), indent=JSON_INDENT) + LINE_SEPARATOR)
    return 0


def _run_gh(all_arguments: Sequence[str]) -> str:
    return run_command(["gh", *all_arguments])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:], gh=_run_gh))
