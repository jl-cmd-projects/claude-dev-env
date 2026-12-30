#!/usr/bin/env python3
"""Record that a stack of branches was cleaned together, and check it before one opens.

::

    record --combined all-parts reader writer  -> the stack, saved beside the cleanup record of all-parts
    check --count 2 writer                     -> exit 0 once a saved stack of two or more branches covers writer

``record`` merges the branches again and refuses unless that gives the exact tree of
the combined branch, so a fix made there has to be on a branch of the stack first.
"""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from collections.abc import Sequence
from functools import partial
from pathlib import Path

from cleanup_push_gate import (
    _read_and_validate_tree_record,
    _repository_slug,
    _resolve_commit_sha,
    _run_git,
    default_record_directory,
)
from git_hooks_constants import DEFAULT_REMOTE_BASE_REFERENCE, DEFAULT_REMOTE_NAME, LOCAL_BRANCH_REFERENCE_PREFIX
from git_hooks_constants import stack_cleanup_constants as stack
from git_hooks_constants.cleanup_push_gate_constants import MODE_TARGETED
from pre_push_base_reference import resolve_usable_base_reference

_ask_git = partial(_run_git, Path())


class StackCleanupItemBlocked(Exception):
    """The stack cannot go on; the message names the next step."""


def _git(*all_words: str) -> str:
    exit_code, printed = _ask_git(list(all_words))
    if exit_code != 0:
        raise StackCleanupItemBlocked(stack.GIT_FAILED_REASON_TEMPLATE.format(command=shlex.join(all_words)))
    return printed


def _commit_of(branch: str) -> str:
    name = branch.removeprefix(stack.ORIGIN_PREFIX)
    commit = _resolve_commit_sha(Path(), branch) or _resolve_commit_sha(Path(), stack.ORIGIN_PREFIX + name)
    if not commit:
        _, pushed = _ask_git(["ls-remote", DEFAULT_REMOTE_NAME, LOCAL_BRANCH_REFERENCE_PREFIX + name])
        commit = _resolve_commit_sha(Path(), pushed.partition("\t")[0])
    if commit:
        return commit
    raise StackCleanupItemBlocked(stack.UNKNOWN_BRANCH_REASON_TEMPLATE.format(branch=branch))


def _merged(commit: str, branch: str) -> str:
    added_commit = _commit_of(branch)
    _, printed = _ask_git(["merge-tree", "--write-tree", "--name-only", "--no-messages", commit, added_commit])
    tree, *all_conflicts = printed.splitlines() or [""]
    if all_conflicts:
        files = stack.FILE_NAME_SEPARATOR.join(all_conflicts)
        raise StackCleanupItemBlocked(stack.CONFLICT_REASON_TEMPLATE.format(branch=branch, files=files))
    all_identity_words = ("-c", "user.name=stack-cleanup", "-c", "user.email=stack-cleanup@localhost")
    all_parent_words = ("-p", commit, "-p", added_commit)
    return _git(*all_identity_words, "commit-tree", tree, *all_parent_words, "-m", f"Combine {branch}")


def record(combined_branch: str, all_branches: Sequence[str]) -> None:
    """Save the stack beside the combined branch's cleanup record."""
    combined = _commit_of(combined_branch)
    tree = _git("rev-parse", f"{combined}^{{tree}}")
    directory = default_record_directory()
    is_cleaned, detail = _read_and_validate_tree_record(directory, tree, MODE_TARGETED)
    if not is_cleaned:
        raise StackCleanupItemBlocked(stack.NO_CLEANUP_REASON_TEMPLATE.format(combined=combined_branch, detail=detail))
    main = resolve_usable_base_reference(DEFAULT_REMOTE_BASE_REFERENCE, DEFAULT_REMOTE_NAME, _ask_git)
    rebuilt = _git("merge-base", main or DEFAULT_REMOTE_BASE_REFERENCE, combined)
    for each_branch in all_branches:
        rebuilt = _merged(rebuilt, each_branch)
    if differing_files := _git("diff", "--name-only", rebuilt, combined):
        files = stack.FILE_NAME_SEPARATOR.join(differing_files.splitlines())
        raise StackCleanupItemBlocked(stack.FIX_LEFT_REASON_TEMPLATE.format(combined=combined_branch, files=files))
    saved_stack = {
        "repository": _repository_slug(Path(), DEFAULT_REMOTE_NAME).casefold(),
        "commit_by_branch": {each.removeprefix(stack.ORIGIN_PREFIX): _commit_of(each) for each in all_branches},
    }
    stack_path = directory / f"{tree}{stack.STACK_FILE_SUFFIX}"
    temporary_path = stack_path.with_suffix(stack.TEMPORARY_FILE_SUFFIX)
    temporary_path.write_text(json.dumps(saved_stack), encoding="utf-8")
    temporary_path.replace(stack_path)


def _holds(head: str, cleaned_commit: str) -> bool:
    try:
        return not _git("diff", "--name-only", head, _merged(head, cleaned_commit))
    except StackCleanupItemBlocked:
        return False


def check(branch: str, count: int) -> None:
    """Return when a combined cleanup covers a branch, or raise when none does.

    A branch is covered while merging its cleaned commit into it changes nothing.
    """
    head = _commit_of(branch)
    name = branch.removeprefix(stack.ORIGIN_PREFIX)
    repository = _repository_slug(Path(), DEFAULT_REMOTE_NAME).casefold()
    for each_path in default_record_directory().glob(f"*{stack.STACK_FILE_SUFFIX}"):
        saved_stack = json.loads(each_path.read_text(encoding="utf-8"))
        commit_by_branch = saved_stack["commit_by_branch"]
        is_counted = saved_stack["repository"] == repository and len(commit_by_branch) >= count
        if not is_counted or name not in commit_by_branch:
            continue
        if _holds(head, commit_by_branch[name]):
            return
    raise StackCleanupItemBlocked(stack.UNCLEANED_REASON_TEMPLATE.format(branch=branch, count=count))


def main(all_arguments: Sequence[str]) -> int:
    """Run one command and return 0, or write why it stopped and return 1."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    all_commands = parser.add_subparsers(dest="command", required=True)
    record_command = all_commands.add_parser("record")
    record_command.add_argument("--combined", required=True)
    record_command.add_argument("all_branches", nargs="+")
    check_command = all_commands.add_parser("check")
    check_command.add_argument("--count", type=int, required=True)
    check_command.add_argument("branch")
    arguments = parser.parse_args(all_arguments)
    try:
        if arguments.command == "check":
            check(arguments.branch, arguments.count)
        else:
            record(arguments.combined, arguments.all_branches)
    except StackCleanupItemBlocked as stop:
        sys.stderr.write(f"{stop}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
