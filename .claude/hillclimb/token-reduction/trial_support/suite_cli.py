"""Parse the ``run_trials.py --suite`` command line and start a suite run, dry run or pre-registration write.

::

    python run_trials.py --suite codex-cli --ladder-step 1 --account-digest D
                         [--arm baseline --arm request-compression] [--task-id ID] [--seed N]
                         [--dry-run | --write-preregistration]
    python run_trials.py --suite claude-web --ladder-step 1 --account-digest D
                         --arm baseline --task-id ID --capture C:/captures/one.json
    python run_trials.py --suite claude-web --ladder-step 1 --arm baseline --task-id ID
                         --dry-run --capture C:/captures/pilot.json
    python run_trials.py --suite claude-daytoday --ladder-step 1 [--account-digest D]
                         [--arm baseline] [--task-id ID] --pilot-out C:/outside/pilot [--pilot-trials N]

``run_trials.main`` hands every command line that holds ``--suite`` here, so
the Claude Code arguments (``--trials``, ``--interleave``, ``--direct``,
``--recollect``, ``--supersede-stale``) are refused for a suite: the suite
fixes the trial count, every multi-arm suite run interleaves, and the route
comes from the suite file. A ``claude-web`` command imports one saved chat
(``trial_support.web_suite_run``), or under ``--dry-run`` checks one saved
pilot page; ``--capture`` belongs to those two alone. A ``claude-daytoday``
command runs through ``trial_support.daytoday_suite_run``; ``--pilot-out`` and
``--pilot-trials`` belong to it alone.
"""

from __future__ import annotations

import argparse
import dataclasses
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from harness_extractors.config.claude_web_constants import CLAUDE_WEB_HARNESS
from harness_suites.config.constants import ALL_RECORD_HARNESSES_BY_SUITE
from harness_suites.config.daytoday_suite_constants import DAYTODAY_HARNESS
from trial_support.config.constants import (
    ACCOUNT_DIGEST_PATTERN,
    DEFAULT_ORDER_SEED,
    FILESYSTEM_FATAL_EXIT_CODE,
    RUN_DIRECTORY_PREFIX,
)
from trial_support.config.daytoday_suite_run_constants import (
    DEFAULT_PILOT_TRIAL_COUNT,
    PILOT_OUT_FLAG,
    PILOT_TRIALS_FLAG,
)
from trial_support.config.suite_constants import SUITE_FLAG
from trial_support.config.web_capture_constants import CAPTURE_FLAG
from trial_support.daytoday_suite_run import (
    DaytodayRequest,
    DaytodaySeams,
    dry_run_daytoday_suite,
    live_daytoday_seams,
    pilot_daytoday_suite,
    run_daytoday_suite,
    write_daytoday_preregistration_file,
)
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


@dataclass(frozen=True)
class LiveSeamsFactory:
    """Build the seams a live suite command uses from one broker, grader, checkout reader and sleep."""

    broker_script: Path
    grader: Grader
    source_check: Callable[[Path], str]
    sleep: Callable[[float], None]

    def __call__(self) -> SuiteSeams:
        """Return ``suite_run.live_suite_seams`` of these.

        Returns:
            The seams of a Codex, ChatGPT, Antigravity or Claude web command.
        """
        return live_suite_seams(
            self.broker_script, self.grader, self.source_check, self.sleep
        )

    def daytoday_seams(self) -> DaytodaySeams:
        """Return ``daytoday_suite_run.live_daytoday_seams`` of these.

        Returns:
            The seams of a ``claude-daytoday`` command.
        """
        return live_daytoday_seams(
            self.broker_script, self.grader, self.source_check, self.sleep
        )


def live_seams_factory(
    broker_script: Path,
    grader: Grader,
    source_check: Callable[[Path], str],
    sleep: Callable[[float], None],
) -> LiveSeamsFactory:
    """Return the builder of the seams a live suite command uses.

    Args:
        broker_script: The account broker a brokered launch starts.
        grader: Grades one trial.
        source_check: Returns the checkout commit, or refuses a dirty checkout.
        sleep: The wait between refused launches.

    Returns:
        A callable that builds ``suite_run.live_suite_seams`` from these, and
        whose ``daytoday_seams`` builds the ``claude-daytoday`` seams.
    """
    return LiveSeamsFactory(broker_script, grader, source_check, sleep)


def _add_suite_specific_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        CAPTURE_FLAG,
        type=Path,
        default=None,
        help="claude-web only: the saved events page to import as one trial, or to check as the pilot under --dry-run.",
    )
    parser.add_argument(
        PILOT_OUT_FLAG,
        type=Path,
        default=None,
        help="claude-daytoday only: run a pilot without a pre-registration and write only under this folder outside the repository.",
    )
    parser.add_argument(
        PILOT_TRIALS_FLAG,
        type=int,
        default=None,
        help=f"claude-daytoday pilot only: trials per task per arm, {DEFAULT_PILOT_TRIAL_COUNT} by default.",
    )


def _suite_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run, dry-run, pre-register or import one harness suite at one ladder step."
    )
    parser.add_argument(
        SUITE_FLAG,
        required=True,
        choices=sorted(
            [*ALL_RECORD_HARNESSES_BY_SUITE, CLAUDE_WEB_HARNESS, DAYTODAY_HARNESS]
        ),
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
    _add_suite_specific_flags(parser)
    return parser


def _refusal(parsed: argparse.Namespace) -> str | None:
    is_planning = parsed.dry_run or parsed.write_preregistration
    is_web = parsed.suite == CLAUDE_WEB_HARNESS
    is_daytoday = parsed.suite == DAYTODAY_HARNESS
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
        (
            parsed.pilot_out is not None
            and (not is_daytoday or parsed.write_preregistration),
            "--pilot-out runs a claude-daytoday pilot, or plans one under --dry-run",
        ),
        (
            parsed.pilot_trials is not None
            and (parsed.pilot_out is None or parsed.pilot_trials < 1),
            "--pilot-trials takes a count of 1 or more and goes with --pilot-out",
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


def _run_daytoday_command(
    parsed: argparse.Namespace,
    eval_root: Path,
    seams_factory: Callable[[], DaytodaySeams],
) -> int:
    lock_directory = Path(tempfile.gettempdir())
    request = DaytodayRequest(
        eval_root,
        parsed.ladder_step,
        tuple(parsed.arm),
        parsed.task_id,
        parsed.seed,
        parsed.account_digest,
        lock_directory,
        lock_directory,
        parsed.pilot_out,
        parsed.pilot_trials or DEFAULT_PILOT_TRIAL_COUNT,
    )
    seams = seams_factory()
    if parsed.dry_run:
        return dry_run_daytoday_suite(request, seams)
    if parsed.write_preregistration:
        return write_daytoday_preregistration_file(request, seams)
    try:
        run_directory = Path(tempfile.mkdtemp(prefix=RUN_DIRECTORY_PREFIX))
    except OSError as error:
        summary_logger.error(
            "fatal: cannot create the run directory: %s", error.strerror or error
        )
        return FILESYSTEM_FATAL_EXIT_CODE
    summary_logger.info("run directory: %s", run_directory)
    request = dataclasses.replace(request, run_directory=run_directory)
    if parsed.pilot_out is not None:
        return pilot_daytoday_suite(request, seams)
    return run_daytoday_suite(request, seams)


def _daytoday_seams_factory(
    seams_factory: Callable[[], SuiteSeams],
    daytoday_seams_factory: Callable[[], DaytodaySeams] | None,
) -> Callable[[], DaytodaySeams]:
    if daytoday_seams_factory is not None:
        return daytoday_seams_factory
    if isinstance(seams_factory, LiveSeamsFactory):
        return seams_factory.daytoday_seams
    raise TypeError(
        f"a {DAYTODAY_HARNESS} command needs day-to-day seams: pass daytoday_seams_factory"
    )


def run_suite_command(
    all_arguments: Sequence[str],
    eval_root: Path,
    seams_factory: Callable[[], SuiteSeams],
    daytoday_seams_factory: Callable[[], DaytodaySeams] | None = None,
) -> int:
    """Run a suite command line.

    Args:
        all_arguments: The command line words after the script name.
        eval_root: The eval root.
        seams_factory: Builds the seams the command uses.
        daytoday_seams_factory: Builds the seams of a ``claude-daytoday``
            command; None takes them from a ``LiveSeamsFactory``.

    Returns:
        The exit code ``trial_support.suite_run``, for claude-web
        ``trial_support.web_suite_run``, or for claude-daytoday
        ``trial_support.daytoday_suite_run``, documents.
    """
    parsed = parse_suite_arguments(all_arguments)
    if parsed.suite == DAYTODAY_HARNESS:
        return _run_daytoday_command(
            parsed,
            eval_root,
            _daytoday_seams_factory(seams_factory, daytoday_seams_factory),
        )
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
