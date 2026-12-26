"""Snapshot a checkout's working tree as a commit, for the turn review Stop gate.

A snapshot is a commit built from a copy of the repository's index after
``git add -A``, so untracked files count and the user's own index stays as it
was::

    prompt  ->  working_tree_snapshot(root, None)  ->  A  (parent HEAD)
    stop    ->  working_tree_snapshot(root, A)     ->  B  (parent A)
    turn_changed_paths(root, A, B)                 ->  ["src/service.py"]

Chaining each snapshot onto the last one makes ``A..B`` a single commit that
holds only the edits made between the two calls.

A turn that moves HEAD to another line of history needs a new base, since
snapshot A holds the old line's files::

    head_commit(root)                ->  the commit HEAD names
    default_branch_tip(root)         ->  the commit of the first of origin/HEAD,
                                         origin/main, origin/master, main, master
                                         that exists, or None
    pulled_default_tip(root, [old])  ->  the newest commit of the remote default
                                         branch HEAD took in since old, or None
                                         when HEAD made one of those commits here
    merge_base(root, "HEAD", tip)    ->  the newest commit HEAD and tip share
    is_ancestor(root, base, old)     ->  True when base is in old's history
    is_on_a_branch(root, old)        ->  whether a local branch still holds old
    merged_snapshot(root, A, tip)    ->  a commit holding the clean merge of A
                                         and tip, or None on a conflict
    changed_line_counts(root, X, B)  ->  (lines added, lines deleted) from X to B
    snapshot_onto(root, B, X)        ->  a commit holding B's files, parent X
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from hooks_constants.hook_time_budget import call_timeout
from hooks_constants.subprocess_window import hidden_window_creation_flags
from hooks_constants.turn_review_gate_constants import (
    ALL_BRANCH_CONTAINING_ARGUMENTS,
    ALL_CHANGED_PATH_ARGUMENTS,
    ALL_DEFAULT_BRANCH_REFERENCES,
    ALL_HEAD_MOVE_ARGUMENTS,
    ALL_INDEX_PATH_ARGUMENTS,
    ALL_LINE_COUNT_ARGUMENTS,
    ALL_MERGE_TREE_ARGUMENTS,
    ALL_REMOTE_DEFAULT_BRANCH_REFERENCES,
    ALL_SNAPSHOT_IDENTITY_VARIABLES,
    BINARY_FILE_LINE_COUNT,
    CHANGED_PATH_SEPARATOR,
    GIT_COMMAND_TIMEOUT_SECONDS,
    GIT_OUTPUT_ENCODING,
    GIT_OUTPUT_ERROR_HANDLING,
    GIT_INDEX_FILE_ENVIRONMENT_VARIABLE,
    HEAD_MOVE_WITHOUT_COMMIT_PATTERN,
    HEAD_REVISION,
    LINE_COUNT_COLUMN_SEPARATOR,
    LOCAL_BRANCH_NAMESPACE,
    SNAPSHOT_COMMIT_MESSAGE,
    TEMPORARY_INDEX_FILE_NAME,
)


def _git_output(
    repository_root: Path,
    all_arguments: list[str],
    all_environment_variables: dict[str, str] | None,
) -> str | None:
    timeout_seconds = call_timeout(GIT_COMMAND_TIMEOUT_SECONDS)
    if timeout_seconds is None:
        return None
    try:
        completed_process = subprocess.run(
            ["git", "-c", "gc.auto=0", "-c", "maintenance.auto=false", *all_arguments],
            check=False,
            capture_output=True,
            text=True,
            encoding=GIT_OUTPUT_ENCODING,
            errors=GIT_OUTPUT_ERROR_HANDLING,
            timeout=timeout_seconds,
            cwd=str(repository_root),
            env=all_environment_variables,
            creationflags=hidden_window_creation_flags(),
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    if completed_process.returncode != 0:
        return None
    return completed_process.stdout.rstrip("\n")


def _working_tree_object(repository_root: Path) -> str | None:
    index_path_text = _git_output(repository_root, list(ALL_INDEX_PATH_ARGUMENTS), None)
    if index_path_text is None:
        return None
    with tempfile.TemporaryDirectory() as index_directory:
        temporary_index = Path(index_directory) / TEMPORARY_INDEX_FILE_NAME
        try:
            shutil.copyfile(repository_root / index_path_text, temporary_index)
        except OSError:
            return None
        all_index_environment_variables = {
            **os.environ,
            GIT_INDEX_FILE_ENVIRONMENT_VARIABLE: str(temporary_index),
        }
        if _git_output(repository_root, ["add", "-A"], all_index_environment_variables) is None:
            return None
        return _git_output(repository_root, ["write-tree"], all_index_environment_variables)


def working_tree_snapshot(repository_root: Path, base_commit: str | None) -> str | None:
    """Return a commit that holds the working tree as it is now.

    Args:
        repository_root: The checkout to snapshot.
        base_commit: The previous snapshot, used as the parent. None uses HEAD.

    Returns:
        The snapshot commit, ``base_commit`` itself when the tree has not
        changed since it, or None when git cannot build one.
    """
    tree = _working_tree_object(repository_root)
    if tree is None:
        return None
    if (
        base_commit
        and _git_output(repository_root, ["rev-parse", f"{base_commit}^{{tree}}"], None) == tree
    ):
        return base_commit
    return _snapshot_commit(repository_root, tree, [base_commit or HEAD_REVISION])


def _snapshot_commit(repository_root: Path, tree: str, all_parents: list[str]) -> str | None:
    all_parent_arguments = [
        each_argument for each_parent in all_parents for each_argument in ("-p", each_parent)
    ]
    return _git_output(
        repository_root,
        ["commit-tree", tree, *all_parent_arguments, "-m", SNAPSHOT_COMMIT_MESSAGE],
        {**os.environ, **ALL_SNAPSHOT_IDENTITY_VARIABLES},
    )


def head_commit(repository_root: Path) -> str | None:
    """Return the commit HEAD names, or None when HEAD names no commit yet."""
    return _git_output(repository_root, ["rev-parse", "--verify", "-q", HEAD_REVISION], None)


def default_branch_tip(repository_root: Path) -> str | None:
    """Return the commit the default branch names now.

    Returns:
        The commit of the first of origin/HEAD, origin/main, origin/master,
        main and master that exists, or None when none exists.
    """
    return _first_commit(repository_root, ALL_DEFAULT_BRANCH_REFERENCES)


def _first_commit(repository_root: Path, all_references: tuple[str, ...]) -> str | None:
    for each_reference in all_references:
        tip = _git_output(
            repository_root, ["rev-parse", "--verify", "-q", f"{each_reference}^{{commit}}"], None
        )
        if tip:
            return tip
    return None


def _commits_made_here(repository_root: Path) -> set[str] | None:
    head_moves = _git_output(repository_root, list(ALL_HEAD_MOVE_ARGUMENTS), None)
    if not head_moves:
        return None
    all_moves = [each_line.partition("\t") for each_line in head_moves.splitlines()]
    return {
        commit
        for commit, _, description in all_moves
        if re.match(HEAD_MOVE_WITHOUT_COMMIT_PATTERN, description) is None
    }


def pulled_default_tip(repository_root: Path, all_known_commits: list[str]) -> str | None:
    """Return the newest remote default branch commit HEAD took in since the known commits.

    ::

        an updater fast-forwards main onto origin/main  ->  that origin/main commit
        the turn commits on main and pushes it          ->  None, so its work is reviewed

    Args:
        repository_root: The checkout to read.
        all_known_commits: The commits the checkout already knew.

    Returns:
        That commit, or None when HEAD took in nothing new, HEAD's own log cannot be
        read, or that log shows that one of the new commits was made in this checkout.
    """
    remote_tip = _first_commit(repository_root, ALL_REMOTE_DEFAULT_BRANCH_REFERENCES)
    if remote_tip is None:
        return None
    shared_commit = merge_base(repository_root, HEAD_REVISION, remote_tip)
    if shared_commit is None or shared_commit in all_known_commits:
        return None
    new_commits = _git_output(
        repository_root, ["rev-list", shared_commit, "--not", *all_known_commits], None
    )
    if not new_commits:
        return None
    commits_made_here = _commits_made_here(repository_root)
    if commits_made_here is None or commits_made_here & set(new_commits.splitlines()):
        return None
    return shared_commit


def merge_base(repository_root: Path, first_revision: str, second_revision: str) -> str | None:
    """Return the newest commit both revisions share, or None when they share none."""
    return _git_output(repository_root, ["merge-base", first_revision, second_revision], None)


def is_ancestor(repository_root: Path, ancestor: str, descendant: str) -> bool:
    """Return True when ``ancestor`` is ``descendant`` or in its history."""
    return (
        _git_output(repository_root, ["merge-base", "--is-ancestor", ancestor, descendant], None)
        is not None
    )


def is_on_a_branch(repository_root: Path, commit: str) -> bool:
    """Return whether some local branch is ``commit`` or has it in its history."""
    return bool(
        _git_output(
            repository_root,
            [*ALL_BRANCH_CONTAINING_ARGUMENTS, commit, LOCAL_BRANCH_NAMESPACE],
            None,
        )
    )


def merged_snapshot(repository_root: Path, first_commit: str, second_commit: str) -> str | None:
    """Return a commit that holds the clean merge of two commits.

    Returns:
        A commit whose parents are both commits, or None when the merge
        conflicts or git cannot build it.
    """
    merged_tree = _git_output(
        repository_root, [*ALL_MERGE_TREE_ARGUMENTS, first_commit, second_commit], None
    )
    if not merged_tree:
        return None
    return _snapshot_commit(repository_root, merged_tree, [first_commit, second_commit])


def changed_line_counts(
    repository_root: Path, base_commit: str, turn_commit: str
) -> tuple[int, int] | None:
    """Return how many lines the diff from ``base_commit`` to ``turn_commit`` adds and deletes.

    Returns:
        The added and deleted line totals, with each binary file counted as
        one line of each, or None when git cannot diff the two commits.
    """
    line_count_text = _git_output(
        repository_root, [*ALL_LINE_COUNT_ARGUMENTS, base_commit, turn_commit], None
    )
    if line_count_text is None:
        return None
    added_total = 0
    deleted_total = 0
    for each_line in line_count_text.splitlines():
        added_text, _, remaining_text = each_line.partition(LINE_COUNT_COLUMN_SEPARATOR)
        deleted_text, _, _ = remaining_text.partition(LINE_COUNT_COLUMN_SEPARATOR)
        added_total += int(added_text) if added_text.isdigit() else BINARY_FILE_LINE_COUNT
        deleted_total += int(deleted_text) if deleted_text.isdigit() else BINARY_FILE_LINE_COUNT
    return added_total, deleted_total


def snapshot_onto(repository_root: Path, snapshot_commit: str, base_commit: str) -> str | None:
    """Return a commit that holds the files of ``snapshot_commit`` with ``base_commit`` as its parent.

    Returns:
        ``base_commit`` itself when both hold the same files, the new commit
        otherwise, or None when git cannot build it.
    """
    snapshot_tree = _git_output(repository_root, ["rev-parse", f"{snapshot_commit}^{{tree}}"], None)
    if snapshot_tree is None:
        return None
    if _git_output(repository_root, ["rev-parse", f"{base_commit}^{{tree}}"], None) == snapshot_tree:
        return base_commit
    return _snapshot_commit(repository_root, snapshot_tree, [base_commit])


def turn_changed_paths(repository_root: Path, base_commit: str, turn_commit: str) -> list[str]:
    """Return the repository-relative paths that differ between two snapshots."""
    if base_commit == turn_commit:
        return []
    diff_names = _git_output(
        repository_root, [*ALL_CHANGED_PATH_ARGUMENTS, base_commit, turn_commit], None
    )
    return [each for each in (diff_names or "").split(CHANGED_PATH_SEPARATOR) if each]
