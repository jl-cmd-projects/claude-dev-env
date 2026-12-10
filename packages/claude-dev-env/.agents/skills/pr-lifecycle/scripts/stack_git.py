"""Read a commit series out of git and push each stack level to the remote."""

from __future__ import annotations

import shlex
import subprocess
from collections.abc import Sequence
from pathlib import Path

from stack_command_constants.config.constants import (
    ACTION_CREATED,
    ACTION_FAST_FORWARDED,
    ACTION_REWRITTEN,
    ACTION_UNCHANGED,
    BINARY_NUMSTAT_MARKER,
    BRANCH_REF_PREFIX,
    COMMAND_FAILED_MESSAGE,
    COMMIT_FIELD_SEPARATOR,
    COMMIT_FORMAT,
    DIVERGED_BRANCH_MESSAGE,
    EMPTY_SERIES_MESSAGE,
    MERGE_COMMIT_MESSAGE,
    NUMSTAT_COLUMN_SEPARATOR,
    PUSH_NEGOTIATE_OPTION,
    STRAY_CUT_MESSAGE,
)
from stack_levels import Commit, StackLevel


class StackRunFatal(Exception):
    """The series or the remote state cannot be published as asked."""


class CommandRunFatal(Exception):
    """A git or gh command exited non-zero, or GitHub answered with something unreadable."""


def run_command(all_arguments: Sequence[str]) -> str:
    """Run a command and return its standard output.

    Args:
        all_arguments: The program and its arguments.

    Returns:
        What the command wrote to standard output.

    Raises:
        CommandRunFatal: The command exited non-zero.
    """
    completed = subprocess.run(list(all_arguments), capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise CommandRunFatal(
            COMMAND_FAILED_MESSAGE.format(
                exit_code=completed.returncode,
                command=shlex.join(all_arguments),
                stderr=completed.stderr.strip(),
            )
        )
    return completed.stdout


def _git(checkout: Path, *all_arguments: str) -> str:
    return run_command(["git", "-C", str(checkout), *all_arguments])


def read_series(checkout: Path, base_revision: str, head_revision: str) -> tuple[Commit, ...]:
    """Return the commits from base to head, oldest first.

    Args:
        checkout: The working tree to read.
        base_revision: The revision the series starts after, such as ``origin/main``.
        head_revision: The last commit of the series.

    Returns:
        Each commit with its subject and body.

    Raises:
        StackRunFatal: The range holds a merge commit or no commits.
    """
    commit_range = f"{base_revision}..{head_revision}"
    all_merge_shas = _git(checkout, "rev-list", "--merges", commit_range).split()
    if all_merge_shas:
        raise StackRunFatal(MERGE_COMMIT_MESSAGE.format(sha=all_merge_shas[0]))
    all_shas = _git(checkout, "rev-list", "--reverse", commit_range).split()
    if not all_shas:
        raise StackRunFatal(EMPTY_SERIES_MESSAGE.format(base=base_revision, head=head_revision))
    all_commits: list[Commit] = []
    for each_sha in all_shas:
        message = _git(checkout, "show", "-s", COMMIT_FORMAT, each_sha)
        subject, _, body = message.partition(COMMIT_FIELD_SEPARATOR)
        all_commits.append(Commit(each_sha, subject.strip(), body.strip()))
    return tuple(all_commits)


def resolve_cuts(
    checkout: Path,
    all_cut_revisions: Sequence[str],
    all_commits: Sequence[Commit],
    base_revision: str,
    head_revision: str,
) -> frozenset[str]:
    """Return the commit each cut names.

    Args:
        checkout: The working tree to read.
        all_cut_revisions: The revisions passed with ``--cut``.
        all_commits: The series the cuts must fall in.
        base_revision: The series start, for the refusal message.
        head_revision: The series end, for the refusal message.

    Returns:
        The full commit hash of each cut.

    Raises:
        StackRunFatal: A cut names a commit outside the series.
    """
    all_series_shas = {each_commit.sha for each_commit in all_commits}
    all_cut_shas: set[str] = set()
    for each_revision in all_cut_revisions:
        cut_sha = _git(checkout, "rev-parse", "--verify", f"{each_revision}^{{commit}}").strip()
        if cut_sha not in all_series_shas:
            raise StackRunFatal(
                STRAY_CUT_MESSAGE.format(revision=each_revision, base=base_revision, head=head_revision)
            )
        all_cut_shas.add(cut_sha)
    return frozenset(all_cut_shas)


def level_line_count(checkout: Path, level: StackLevel) -> int:
    """Return the lines a level adds and deletes against the level below it.

    Args:
        checkout: The working tree to read.
        level: The level to measure.

    Returns:
        Added plus deleted lines, with binary files counted as 0.
    """
    numstat = _git(checkout, "diff", "--numstat", f"{level.all_commits[0].sha}^", level.tip)
    line_count = 0
    for each_line in numstat.splitlines():
        added, _, rest = each_line.partition(NUMSTAT_COLUMN_SEPARATOR)
        deleted, _, _ = rest.partition(NUMSTAT_COLUMN_SEPARATOR)
        if added != BINARY_NUMSTAT_MARKER:
            line_count += int(added) + int(deleted)
    return line_count


def _remote_branch_sha(checkout: Path, remote: str, branch: str) -> str:
    listing = _git(checkout, "ls-remote", remote, f"{BRANCH_REF_PREFIX}{branch}").split()
    return listing[0] if listing else ""


def _is_ancestor(checkout: Path, ancestor_sha: str, descendant_sha: str) -> bool:
    completed = subprocess.run(
        ["git", "-C", str(checkout), "merge-base", "--is-ancestor", ancestor_sha, descendant_sha],
        capture_output=True,
        check=False,
    )
    return completed.returncode == 0


def push_level(checkout: Path, remote: str, level: StackLevel, should_rewrite: bool) -> str:
    """Point the level's remote branch at the level's tip.

    ::

        remote branch at the tip           -> unchanged, nothing pushed
        no remote branch                   -> created
        remote branch behind the tip       -> fast-forwarded
        remote branch diverged, --rewrite  -> rewritten with a lease on the old tip

    Args:
        checkout: The working tree holding the commits.
        remote: The remote to push to.
        level: The level to publish.
        should_rewrite: Whether a diverged remote branch may be replaced.

    Returns:
        The push action, one of the ``ACTION_`` push constants.

    Raises:
        StackRunFatal: The remote branch diverged and ``should_rewrite`` is false.
    """
    remote_sha = _remote_branch_sha(checkout, remote, level.branch)
    if remote_sha == level.tip:
        return ACTION_UNCHANGED
    refspec = f"{level.tip}:{BRANCH_REF_PREFIX}{level.branch}"
    push_command = ["-c", PUSH_NEGOTIATE_OPTION, "push", remote]
    if not remote_sha:
        _git(checkout, *push_command, refspec)
        return ACTION_CREATED
    _git(checkout, "fetch", "--quiet", remote, f"{BRANCH_REF_PREFIX}{level.branch}")
    if _is_ancestor(checkout, remote_sha, level.tip):
        _git(checkout, *push_command, refspec)
        return ACTION_FAST_FORWARDED
    if not should_rewrite:
        raise StackRunFatal(
            DIVERGED_BRANCH_MESSAGE.format(branch=level.branch, remote=remote, remote_sha=remote_sha)
        )
    lease = f"--force-with-lease={BRANCH_REF_PREFIX}{level.branch}:{remote_sha}"
    _git(checkout, *push_command, lease, refspec)
    return ACTION_REWRITTEN
