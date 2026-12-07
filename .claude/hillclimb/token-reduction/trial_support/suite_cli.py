"""Parse the ``run_trials.py --suite`` command line and start a suite run, dry run or pre-registration write.

::

    python run_trials.py --suite chatgpt-codex-exec --ladder-step 1 --account-digest D
                         [--arm baseline --arm no-apps-plugins] [--task-id ID] [--seed N]
                         [--dry-run | --write-preregistration]

``run_trials.main`` hands every command line that holds ``--suite`` here, so
the Claude Code arguments (``--trials``, ``--interleave``, ``--direct``,
``--recollect``, ``--supersede-stale``) are refused for a suite: the suite
fixes the trial count, every multi-arm suite run interleaves, and the route
comes from the suite file.
"""

from __future__ import annotations

import argparse
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

from harness_suites.config.constants import ALL_SUITE_PATHS_BY_HARNESS
from trial_support.config.constants import (
    ACCOUNT_DIGEST_PATTERN,
    DEFAULT_ORDER_SEED,
    FILESYSTEM_FATAL_EXIT_CODE,
    RUN_DIRECTORY_PREFIX,
)
from trial_support.config.suite_constants import SUITE_FLAG, SUITE_FLAG_VALUE_SEPARATOR
from trial_support.suite_run import (
    SuiteRequest,
    SuiteSeams,
    dry_run_suite,
    run_suite,
    summary_logger,
    write_suite_preregistration_file,
)


def is_suite_command(all_arguments: Sequence[str]) -> bool:
    """Report whether a command line names a suite.

    Args:
        all_arguments: The command line words after the script name.

    Returns:
        Whether ``--suite`` appears, alone or as ``--suite=<harness>``.
    """
    return any(
        each_word == SUITE_FLAG or each_word.startswith(SUITE_FLAG + SUITE_FLAG_VALUE_SEPARATOR)
        for each_word in all_arguments
    )


def parse_suite_arguments(all_arguments: Sequence[str]) -> argparse.Namespace:
    """Parse a suite command line.

    Args:
        all_arguments: The command line words after the script name.

    Returns:
        The parsed arguments.
    """
    parser = argparse.ArgumentParser(
        description="Run, dry-run or pre-register one harness suite at one ladder step."
    )
    parser.add_argument(
        SUITE_FLAG, required=True, choices=sorted(ALL_SUITE_PATHS_BY_HARNESS)
    )
    parser.add_argument(
        "--ladder-step", type=int, required=True, help="The ladder step the run uses."
    )
    parser.add_argument(
        "--arm",
        action="append",
        default=[],
        help="A suite arm; repeat; every arm when none is named.",
    )
    parser.add_argument("--task-id", default=None, help="Run only this task.")
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_ORDER_SEED,
        help="Seed of the per-trial shuffle.",
    )
    parser.add_argument(
        "--account-digest",
        default=None,
        help="The 12-hex-digit account every trial runs on.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and print the plan; launch and write nothing.",
    )
    parser.add_argument(
        "--write-preregistration",
        action="store_true",
        help="Write preregistration/<record harness>.json and exit.",
    )
    parsed = parser.parse_args(list(all_arguments))
    if (
        parsed.account_digest is not None
        and ACCOUNT_DIGEST_PATTERN.fullmatch(parsed.account_digest) is None
    ):
        parser.error(
            "--account-digest takes 12 lowercase hex digits, such as 0d6e4079e367"
        )
    if parsed.dry_run and parsed.write_preregistration:
        parser.error("--dry-run and --write-preregistration are two separate commands")
    if parsed.write_preregistration and (parsed.arm or parsed.task_id is not None):
        parser.error(
            "--write-preregistration covers the whole suite and takes no --arm or --task-id"
        )
    return parsed


def run_suite_command(
    all_arguments: Sequence[str],
    eval_root: Path,
    seams_factory: Callable[[], SuiteSeams],
) -> int:
    """Run a suite command line.

    Args:
        all_arguments: The command line words after the script name.
        eval_root: The eval root.
        seams_factory: Builds the seams the command uses.

    Returns:
        The exit code ``trial_support.suite_run`` documents.
    """
    parsed = parse_suite_arguments(all_arguments)
    seams = seams_factory()
    lock_directory = Path(tempfile.gettempdir())
    request = SuiteRequest(
        eval_root,
        parsed.suite,
        parsed.ladder_step,
        tuple(parsed.arm),
        parsed.task_id,
        parsed.seed,
        parsed.account_digest,
        lock_directory,
        lock_directory,
    )
    if parsed.dry_run:
        return dry_run_suite(request, seams)
    if parsed.write_preregistration:
        return write_suite_preregistration_file(request, seams)
    try:
        run_directory = Path(tempfile.mkdtemp(prefix=RUN_DIRECTORY_PREFIX))
    except OSError as error:
        summary_logger.error(
            "fatal: cannot create the run directory: %s", error.strerror or error
        )
        return FILESYSTEM_FATAL_EXIT_CODE
    return run_suite(
        SuiteRequest(
            eval_root,
            parsed.suite,
            parsed.ladder_step,
            tuple(parsed.arm),
            parsed.task_id,
            parsed.seed,
            parsed.account_digest,
            run_directory,
            lock_directory,
        ),
        seams,
    )
