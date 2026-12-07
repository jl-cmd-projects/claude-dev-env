"""Parse the ``run_trials.py --suite`` command line and start a suite run, dry run or pre-registration write.

::

    python run_trials.py --suite codex-cli --ladder-step 1 --account-digest D
                         [--arm baseline --arm request-compression] [--task-id ID] [--seed N]
                         [--dry-run | --write-preregistration]
    python run_trials.py --suite claude-web --ladder-step 1 --account-digest D
                         --arm baseline --task-id ID --capture C:/captures/one.json
    python run_trials.py --suite claude-web --ladder-step 1 --arm baseline --task-id ID
                         --dry-run --capture C:/captures/pilot.json

``run_trials.main`` hands every command line that holds ``--suite`` here, so
the Claude Code arguments (``--trials``, ``--interleave``, ``--direct``,
``--recollect``, ``--supersede-stale``) are refused for a suite: the suite
fixes the trial count, every multi-arm suite run interleaves, and the route
comes from the suite file. A ``claude-web`` command imports one saved chat
(``trial_support.web_suite_run``), or under ``--dry-run`` checks one saved
pilot page; ``--capture`` belongs to those two alone.
"""

from __future__ import annotations

import argparse
import dataclasses
import tempfile
from collections.abc import Callable, Sequence
from functools import partial
from pathlib import Path

from harness_extractors.config.claude_web_constants import CLAUDE_WEB_HARNESS
from harness_suites.config.constants import ALL_RECORD_HARNESSES_BY_SUITE
from trial_support.config.constants import (
    ACCOUNT_DIGEST_PATTERN,
    DEFAULT_ORDER_SEED,
    FILESYSTEM_FATAL_EXIT_CODE,
    RUN_DIRECTORY_PREFIX,
)
from trial_support.config.suite_constants import SUITE_FLAG
from trial_support.config.web_capture_constants import CAPTURE_FLAG
from trial_support.suite_run import (
    SuiteRequest,
    SuiteSeams,
    dry_run_suite,
    live_suite_seams,
    run_suite,
    summary_logger,
    write_suite_preregistration_file,
)
from trial_support.trial import Grader
from trial_support.web_suite_run import (
    WebRequest,
    dry_run_web_suite,
    import_web_capture,
    write_web_preregistration_file,
)


def live_seams_factory(
    broker_script: Path,
    grader: Grader,
    source_check: Callable[[Path], str],
    sleep: Callable[[float], None],
) -> Callable[[], SuiteSeams]:
    """Return the builder of the seams a live suite command uses.

    Args:
        broker_script: The account broker a brokered launch starts.
        grader: Grades one trial.
        source_check: Returns the checkout commit, or refuses a dirty checkout.
        sleep: The wait between refused launches.

    Returns:
        A callable that builds ``suite_run.live_suite_seams`` from these.
    """
    return partial(live_suite_seams, broker_script, grader, source_check, sleep)


def _suite_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run, dry-run, pre-register or import one harness suite at one ladder step."
    )
    parser.add_argument(
        SUITE_FLAG,
        required=True,
        choices=sorted([*ALL_RECORD_HARNESSES_BY_SUITE, CLAUDE_WEB_HARNESS]),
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
        help="Write the step's pre-registration file and exit.",
    )
    parser.add_argument(
        CAPTURE_FLAG,
        type=Path,
        default=None,
        help="claude-web only: the saved events page to import as one trial, or to check as the pilot under --dry-run.",
    )
    return parser


def _refusal(parsed: argparse.Namespace) -> str | None:
    is_planning = parsed.dry_run or parsed.write_preregistration
    is_web = parsed.suite == CLAUDE_WEB_HARNESS
    all_refusals = [
        (
            parsed.account_digest is not None
            and ACCOUNT_DIGEST_PATTERN.fullmatch(parsed.account_digest) is None,
            "--account-digest takes 12 lowercase hex digits, such as 0d6e4079e367",
        ),
        (
            parsed.dry_run and parsed.write_preregistration,
            "--dry-run and --write-preregistration are two separate commands",
        ),
        (
            parsed.write_preregistration
            and (bool(parsed.arm) or parsed.task_id is not None),
            "--write-preregistration covers the whole suite and takes no --arm or --task-id",
        ),
        (
            parsed.capture is not None and (not is_web or parsed.write_preregistration),
            "--capture imports one claude-web trial, or checks a pilot page under --dry-run",
        ),
        (
            is_web
            and not is_planning
            and (
                parsed.capture is None or len(parsed.arm) != 1 or parsed.task_id is None
            ),
            "a claude-web import names --capture, one --arm and --task-id",
        ),
        (
            is_web
            and parsed.dry_run
            and parsed.capture is not None
            and (len(parsed.arm) != 1 or parsed.task_id is None),
            "a claude-web pilot check names --capture, one --arm and --task-id",
        ),
    ]
    return next(
        (each_message for is_refused, each_message in all_refusals if is_refused), None
    )


def parse_suite_arguments(all_arguments: Sequence[str]) -> argparse.Namespace:
    """Parse a suite command line.

    Args:
        all_arguments: The command line words after the script name.

    Returns:
        The parsed arguments; argparse exits 2 on a refused combination.
    """
    parser = _suite_parser()
    parsed = parser.parse_args(list(all_arguments))
    refusal_message = _refusal(parsed)
    if refusal_message is not None:
        parser.error(refusal_message)
    return parsed


def _run_web_command(
    parsed: argparse.Namespace, eval_root: Path, seams: SuiteSeams
) -> int:
    request = WebRequest(
        eval_root,
        parsed.ladder_step,
        tuple(parsed.arm),
        parsed.task_id,
        parsed.seed,
        parsed.account_digest,
        parsed.capture,
        Path(tempfile.gettempdir()),
    )
    if parsed.dry_run:
        return dry_run_web_suite(request)
    if parsed.write_preregistration:
        return write_web_preregistration_file(request, seams)
    return import_web_capture(request, seams)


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
        The exit code ``trial_support.suite_run``, or for claude-web
        ``trial_support.web_suite_run``, documents.
    """
    parsed = parse_suite_arguments(all_arguments)
    seams = seams_factory()
    if parsed.suite == CLAUDE_WEB_HARNESS:
        return _run_web_command(parsed, eval_root, seams)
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
    return run_suite(dataclasses.replace(request, run_directory=run_directory), seams)
