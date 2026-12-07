"""Read the checkout commit a run starts from, and refuse a checkout whose run inputs differ from that commit.

::

    git -C <eval root> rev-parse --verify --quiet HEAD^{commit}
        40 lowercase hex digits                   the run's source_commit
        anything else, or git missing             TrialRunFatal: not a checkout
    git -C <eval root> status --porcelain=v1 -z --untracked-files=all --ignored=matching -- <guarded paths>
        no entry                                  the commit
        an entry                                  TrialRunFatal naming up to 10 paths

The guarded paths, relative to the eval root, are what decides a trial's
launch, grade and verdict: ``arms.json``, ``tasks.json``, ``fixture/``,
``grade.py``, ``grade_support/``, ``ladder.json``, ``token_table_support/``,
``trial_support/``, ``comparison_support/``, ``preregistration/``,
``shipped_arms.json`` (the headline arm each harness reports),
``harness_suites/``, ``harness_launchers/``, ``harness_extractors/``,
``run_trials.py`` and ``extract_usage.py``, and, relative to the repository
top, the two modules the launcher loads from beside the eval root:
``.claude/hillclimb/features-start-with-an-eval/session_eval_support/`` and
``.claude/hillclimb/rules-index/rules_eval_support/``. A Claude Code run and a
suite run guard the same paths, so a changed suite file refuses either run. Files that
``.gitignore`` hides are checked too. An untracked ``trial_support/evaluate.py``
matches the ``eval*`` rule, and it still refuses the run. Python build
files are skipped: ``__pycache__/``, ``.pyc`` and tool caches. A modified, staged, deleted or
untracked file under one of them is refused. The records and tables the
runner and the table builders write (``trials.jsonl``, ``usage_records/``,
``run_logs/``, ``fixture_hashes/``, ``results.md``, ``comparisons.md``) are
not guarded, so a resumed run starts from a checkout whose records differ
from its commit. The commit is a full SHA-1 and names no person, host or
path.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from trial_support.config.run_guard_constants import (
    ALL_GUARDED_CHECKOUT_PATHS,
    ALL_IGNORED_BUILD_PARTS,
    ALL_IGNORED_BUILD_SUFFIXES,
    ALL_GUARDED_REPOSITORY_PATHS,
    ALL_HEAD_COMMIT_ARGUMENTS,
    ALL_STATUS_ARGUMENTS,
    ALL_TWO_PATH_STATUS_LETTERS,
    COMMIT_PATTERN,
    DIRTY_PATH_SEPARATOR,
    DIRTY_PATHS_SHOWN,
    GIT_DECODE_ERROR_HANDLER,
    GIT_DIRECTORY_FLAG,
    GIT_EXECUTABLE,
    GIT_OUTPUT_ENCODING,
    GIT_TIMEOUT_SECONDS,
    IGNORED_STATUS_PREFIX,
    PATH_PART_SEPARATOR,
    STATUS_CODE_LENGTH,
    STATUS_ENTRY_SEPARATOR,
)
from trial_support.definitions import TrialRunFatal


def _git_stdout_text(eval_root: Path, all_arguments: tuple[str, ...]) -> str:
    try:
        completed = subprocess.run(
            [GIT_EXECUTABLE, GIT_DIRECTORY_FLAG, str(eval_root), *all_arguments],
            capture_output=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise TrialRunFatal(
            f"cannot read the eval root's checkout: git {all_arguments[0]}: {error}"
        ) from error
    if completed.returncode != 0:
        stderr_text = completed.stderr.decode(
            GIT_OUTPUT_ENCODING, GIT_DECODE_ERROR_HANDLER
        ).strip()
        raise TrialRunFatal(
            f"cannot read the eval root's checkout: git {all_arguments[0]} exited {completed.returncode}: {stderr_text}"
        )
    return completed.stdout.decode(GIT_OUTPUT_ENCODING, GIT_DECODE_ERROR_HANDLER)


def _is_python_build_file(status_entry: str) -> bool:
    entry_path = status_entry[STATUS_CODE_LENGTH:]
    is_build_path = bool(ALL_IGNORED_BUILD_PARTS & set(entry_path.split(PATH_PART_SEPARATOR))) or entry_path.endswith(
        ALL_IGNORED_BUILD_SUFFIXES
    )
    return status_entry.startswith(IGNORED_STATUS_PREFIX) and is_build_path


def _changed_paths(status_text: str) -> list[str]:
    all_entries = status_text.split(STATUS_ENTRY_SEPARATOR)
    all_changed: list[str] = []
    entry_index = 0
    while entry_index < len(all_entries):
        each_entry = all_entries[entry_index]
        entry_index += 1
        if not each_entry or _is_python_build_file(each_entry):
            continue
        all_changed.append(each_entry[STATUS_CODE_LENGTH:])
        if ALL_TWO_PATH_STATUS_LETTERS & set(each_entry[: STATUS_CODE_LENGTH - 1]):
            entry_index += 1
    return sorted(set(all_changed))


def clean_checkout_commit(eval_root: Path) -> str:
    """Return the checkout's HEAD commit when no guarded run input differs from it.

    Args:
        eval_root: The eval root, inside a git checkout.

    Returns:
        The 40-hex-digit HEAD commit.

    Raises:
        TrialRunFatal: git is missing, the eval root is not inside a checkout
            with a commit, or a guarded path is modified, staged, deleted or
            untracked; the message names up to 10 such paths.
    """
    head_commit = _git_stdout_text(eval_root, ALL_HEAD_COMMIT_ARGUMENTS).strip()
    if COMMIT_PATTERN.fullmatch(head_commit) is None:
        raise TrialRunFatal(
            f"cannot read the eval root's checkout: HEAD is {head_commit!r}, not a commit"
        )
    all_changed = _changed_paths(
        _git_stdout_text(
            eval_root, (*ALL_STATUS_ARGUMENTS, *ALL_GUARDED_CHECKOUT_PATHS, *ALL_GUARDED_REPOSITORY_PATHS)
        )
    )
    if all_changed:
        shown = DIRTY_PATH_SEPARATOR.join(all_changed[:DIRTY_PATHS_SHOWN])
        more = (
            f" and {len(all_changed) - DIRTY_PATHS_SHOWN} more"
            if len(all_changed) > DIRTY_PATHS_SHOWN
            else ""
        )
        raise TrialRunFatal(
            f"the checkout differs from HEAD {head_commit} in run inputs: {shown}{more};"
            " commit or restore them so each trial's source_commit names the code that ran"
        )
    return head_commit
