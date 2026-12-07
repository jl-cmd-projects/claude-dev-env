"""Write a CLI suite's pre-registration, and refuse a suite run whose frozen inputs differ from it.

``run_trials.py --suite <harness> --write-preregistration --account-digest D``
writes ``preregistration/<record harness>/s<step>-<8 hex>.json``, named by
``preregistration.comparison_relative_path`` over every suite arm from a clean checkout, with the same canonical bytes as a
Claude Code pre-registration::

    {
      "account_digest": "0d6e4079e367",     the account every trial is pinned or declared to
      "cli_version": "codex-cli 0.174.0",   the first line of <cli> --version
      "decision_digest": "...",             the comparison's decision rule, as for Claude Code
      "decision_rule_paths": [...],
      "fixture_sha256": "...",
      "grader_digest": "...",
      "harness": "codex-cli",               the record harness
      "ladder_step": 1,                      the step; each step has its own file
      "order_seed": 20261205,
      "run_arms": ["baseline", ...],        the suite's arm names; a run names some or all of them
      "runner_digest": "...",
      "suite_digest": "...",                first 12 hex digits of SHA-256 over the suite file's bytes
      "suite_harness": "codex-cli",
      "suite_path": "harness_suites/codex.json",
      "tasks_sha256": "...",
      "trials_per_task": 5,                 the suite's trials_per_task_per_arm
      "user_config_digest": "...",          trial_support.user_config for the pinned account's home
      "written_from_commit": "..."          never compared
    }

Each ladder step has its own file, so a later step is pre-registered after an
earlier step ran. A suite run needs its step's file. Every field but ``written_from_commit`` must
equal the run's value, and the run's arm names must all be in ``run_arms``.
Otherwise ``TrialRunFatal`` names each difference before any record changes,
and the runner exits 2. The writer refuses when a suite arm already holds a
trial the file would count. Such a trial's provenance line names the same
account, suite, grader, runner, CLI version and user configuration.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from harness_suites.suite import HarnessSuite
from token_table_support.config.constants import LINE_TERMINATOR, TEXT_ENCODING
from token_table_support.strict_json import decode_strict_json
from trial_support.config.constants import (
    EVAL_ROOT,
    FIXTURE_DIRECTORY_NAME,
    TASKS_FILE_NAME,
)
from trial_support.config.run_guard_constants import (
    ACCOUNT_DIGEST_KEY,
    DIFFERENCE_SEPARATOR,
    GRADER_DIGEST_KEY,
    HARNESS_KEY,
    ORDER_SEED_KEY,
    RUN_ARMS_KEY,
    RUNNER_DIGEST_KEY,
    SUITE_RUNNER_ENTRY_PATH,
    TRIALS_PER_TASK_KEY,
    WRITTEN_FROM_COMMIT_KEY,
)
from trial_support.config.suite_run_constants import (
    ALL_COUNTED_PROVENANCE_KEYS,
    CLI_VERSION_KEY,
    LADDER_STEP_KEY,
    SUITE_DIGEST_KEY,
    SUITE_DIGEST_LENGTH,
    SUITE_HARNESS_KEY,
    SUITE_PATH_KEY,
    USER_CONFIG_DIGEST_KEY,
)
from trial_support.definitions import Arm, TrialRunFatal
from trial_support.fixture_tree import fixture_tree_hash
from trial_support.manifest import replace_file
from trial_support.preregistration import (
    comparison_relative_path,
    decision_digest,
    decision_rule_paths,
    preregistration_bytes,
    registered_fields,
)
from trial_support.provenance import provenance_relative_path, runner_digest


@dataclass(frozen=True)
class SuiteTerms:
    order_seed: int
    account_digest: str
    cli_version: str
    user_config_digest: str
    runner_digest: str
    grader_digest: str


def suite_runner_digest(code_root: Path = EVAL_ROOT) -> str:
    """Return the runner digest of a suite run.

    Args:
        code_root: The eval root holding ``trial_support/``.

    Returns:
        ``provenance.runner_digest`` over ``run_trials.py``, ``trial_support/suite_cli.py`` and what they import.

    Raises:
        OSError: A source file cannot be read.
    """
    return runner_digest(code_root, (SUITE_RUNNER_ENTRY_PATH,))


def suite_digest(suite_path: Path) -> str:
    """Return the first 12 hex digits of the SHA-256 over a suite file's bytes.

    Args:
        suite_path: The suite file.

    Returns:
        The digest.

    Raises:
        OSError: The file cannot be read.
    """
    return hashlib.sha256(suite_path.read_bytes()).hexdigest()[:SUITE_DIGEST_LENGTH]


def suite_frozen_fields(
    eval_root: Path,
    suite: HarnessSuite,
    suite_path: Path,
    record_harness: str,
    terms: SuiteTerms,
) -> dict[str, object]:
    """Return every field of a suite pre-registration a run must match.

    Args:
        eval_root: The eval root holding ``tasks.json`` and ``fixture/``.
        suite: The suite.
        suite_path: The suite file.
        record_harness: The record harness.
        terms: The run's seed, account, CLI version, user configuration and code digests.

    Returns:
        The fields, without ``written_from_commit``.

    Raises:
        OSError: A frozen input cannot be read.
    """
    return {
        ACCOUNT_DIGEST_KEY: terms.account_digest,
        CLI_VERSION_KEY: terms.cli_version,
        "decision_digest": decision_digest(),
        "decision_rule_paths": decision_rule_paths(),
        "fixture_sha256": fixture_tree_hash(eval_root / FIXTURE_DIRECTORY_NAME),
        GRADER_DIGEST_KEY: terms.grader_digest,
        HARNESS_KEY: record_harness,
        LADDER_STEP_KEY: suite.ladder_step,
        ORDER_SEED_KEY: terms.order_seed,
        RUN_ARMS_KEY: sorted(each_arm.arm for each_arm in suite.arms),
        RUNNER_DIGEST_KEY: terms.runner_digest,
        SUITE_DIGEST_KEY: suite_digest(suite_path),
        SUITE_HARNESS_KEY: suite.harness,
        SUITE_PATH_KEY: suite_path.relative_to(eval_root).as_posix(),
        "tasks_sha256": hashlib.sha256(
            (eval_root / TASKS_FILE_NAME).read_bytes()
        ).hexdigest(),
        TRIALS_PER_TASK_KEY: suite.trials_per_task_per_arm,
        USER_CONFIG_DIGEST_KEY: terms.user_config_digest,
    }


def log_lines(log_path: Path) -> list[dict[str, object]]:
    """Return the JSON object lines of a run log, skipping any other line.

    Args:
        log_path: The run log.

    Returns:
        The decoded objects in file order; empty when the file is missing.

    Raises:
        OSError: The file exists and cannot be read.
    """
    if not log_path.is_file():
        return []
    all_lines: list[dict[str, object]] = []
    for each_line in log_path.read_bytes().decode(TEXT_ENCODING).split(LINE_TERMINATOR):
        try:
            decoded_line = decode_strict_json(each_line) if each_line else None
        except ValueError:
            continue
        if isinstance(decoded_line, dict):
            all_lines.append(decoded_line)
    return all_lines


def countable_suite_trial_count(
    eval_root: Path, arm: Arm, all_frozen: dict[str, object]
) -> int:
    """Count a suite arm's trials whose provenance names the frozen account, suite, code, CLI and user configuration.

    Args:
        eval_root: The eval root holding ``run_logs/``.
        arm: The record arm.
        all_frozen: From ``suite_frozen_fields``.

    Returns:
        The number of provenance lines a pre-registration with these fields would count.

    Raises:
        OSError: The run log exists and cannot be read.
    """
    return sum(
        all(
            each_line.get(each_key) == all_frozen.get(each_key)
            for each_key in ALL_COUNTED_PROVENANCE_KEYS
        )
        for each_line in log_lines(
            eval_root / provenance_relative_path(arm.harness, arm.arm)
        )
    )


def require_no_stale_suite_trials(eval_root: Path, all_record_arms: list[Arm], all_frozen: dict[str, object]) -> None:
    """Refuse a run whose arms hold trials that the frozen fields would not count.

    ::

        baseline-s1 holds 35 trials, all under the frozen fields    ok
        baseline-s1 holds 35 trials, 35 from codex-cli 0.174.0      TrialRunFatal: 35 trials under other terms

    Args:
        eval_root: The eval root holding ``run_logs/``.
        all_record_arms: The record arms the run names.
        all_frozen: From ``suite_frozen_fields`` for this run.

    Raises:
        TrialRunFatal: An arm holds a trial whose account, suite, runner, grader,
            CLI version or user configuration differs from the frozen fields.
        OSError: A run log exists and cannot be read.
    """
    for each_arm in all_record_arms:
        all_lines = log_lines(eval_root / provenance_relative_path(each_arm.harness, each_arm.arm))
        stale_count = len(all_lines) - countable_suite_trial_count(eval_root, each_arm, all_frozen)
        if stale_count:
            raise TrialRunFatal(
                f"arm {each_arm.arm} holds {stale_count} trials recorded under another account, suite,"
                " runner, grader, CLI version or user configuration; a suite run never pairs them with"
                " trials under this pre-registration"
            )


def _require_no_governed_suite_trials(
    eval_root: Path, file_path: Path, all_record_arms: list[Arm]
) -> None:
    if not file_path.is_file():
        return
    display_name = file_path.relative_to(eval_root).as_posix()
    all_existing = registered_fields(file_path, display_name)
    for each_arm in all_record_arms:
        governed_count = countable_suite_trial_count(eval_root, each_arm, all_existing)
        if governed_count:
            raise TrialRunFatal(
                f"arm {each_arm.arm} holds {governed_count} trials that {display_name} governs;"
                " a pre-registration is not replaced after its trials ran"
            )


def write_suite_preregistration(
    eval_root: Path,
    all_frozen: dict[str, object],
    all_record_arms: list[Arm],
    source_commit: str | None,
) -> Path:
    """Write a suite's pre-registration, replacing any earlier one.

    Args:
        eval_root: The eval root.
        all_frozen: From ``suite_frozen_fields``.
        all_record_arms: The record arms of every suite arm at the run's ladder step.
        source_commit: The checkout commit, kept as ``written_from_commit``.

    Returns:
        The written file.

    Raises:
        TrialRunFatal: A suite arm already holds a trial this file would count, or
            the file it would replace governs a trial.
        OSError: The file cannot be written, or a run log cannot be read.
    """
    for each_arm in all_record_arms:
        countable_count = countable_suite_trial_count(eval_root, each_arm, all_frozen)
        if countable_count:
            raise TrialRunFatal(
                f"arm {each_arm.arm} already holds {countable_count} trials that this pre-registration would count;"
                " a pre-registration comes before the first trial it governs"
            )
    file_path = frozen_comparison_path(eval_root, all_frozen)
    _require_no_governed_suite_trials(eval_root, file_path, all_record_arms)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    replace_file(
        file_path,
        preregistration_bytes({**all_frozen, WRITTEN_FROM_COMMIT_KEY: source_commit}),
    )
    return file_path


def suite_comparison_path(
    eval_root: Path,
    record_harness: str,
    ladder_step: int,
    all_suite_arm_names: list[str],
) -> Path:
    """Return the pre-registration file of a suite at one ladder step.

    Args:
        eval_root: The eval root.
        record_harness: The record harness, such as ``codex-cli``.
        ladder_step: The ladder step.
        all_suite_arm_names: Every arm name of the suite.

    Returns:
        ``preregistration.comparison_relative_path`` of these under ``eval_root``.
    """
    return eval_root / comparison_relative_path(
        record_harness, ladder_step, all_suite_arm_names
    )


def frozen_comparison_path(eval_root: Path, all_frozen: dict[str, object]) -> Path:
    """Return the pre-registration file the frozen fields of a suite run belong to.

    Args:
        eval_root: The eval root.
        all_frozen: From ``suite_frozen_fields``, or the Claude web frozen fields.

    Returns:
        ``suite_comparison_path`` of their harness, ladder step and ``run_arms``.
    """
    all_run_arms = all_frozen[RUN_ARMS_KEY]
    return suite_comparison_path(
        eval_root,
        str(all_frozen[HARNESS_KEY]),
        int(str(all_frozen[LADDER_STEP_KEY])),
        [str(each_name) for each_name in all_run_arms]
        if isinstance(all_run_arms, list)
        else [],
    )


def registered_suite_fields(eval_root: Path, file_path: Path) -> dict[str, object]:
    """Read a suite's committed pre-registration.

    Args:
        eval_root: The eval root.
        file_path: The file, from ``suite_comparison_path``.

    Returns:
        The file's fields.

    Raises:
        TrialRunFatal: The file is missing or is not a JSON object.
        OSError: The file exists and cannot be read.
    """
    display_name = file_path.relative_to(eval_root).as_posix()
    if not file_path.is_file():
        raise TrialRunFatal(
            f"{display_name}: missing; write it with --suite ... --write-preregistration before the first trial"
        )
    return registered_fields(file_path, display_name)


def suite_differences(
    all_registered: dict[str, object],
    all_frozen: dict[str, object],
    all_run_arm_names: list[str],
) -> list[str]:
    """List how a suite run differs from its pre-registration.

    Args:
        all_registered: From ``registered_suite_fields``.
        all_frozen: The run's ``suite_frozen_fields``.
        all_run_arm_names: The suite arm names the run names.

    Returns:
        One line per differing field, and one per arm the file does not list; empty when the run matches.
    """
    all_differences = [
        f"{each_key} pre-registered {all_registered.get(each_key)!r}, current {each_frozen!r}"
        for each_key, each_frozen in all_frozen.items()
        if each_key != RUN_ARMS_KEY and all_registered.get(each_key) != each_frozen
    ]
    registered_arms = all_registered.get(RUN_ARMS_KEY)
    all_listed = set(registered_arms) if isinstance(registered_arms, list) else set()
    all_differences.extend(
        f"arm {each_name} is not pre-registered"
        for each_name in all_run_arm_names
        if each_name not in all_listed
    )
    return all_differences


def require_suite_preregistration(
    eval_root: Path, all_frozen: dict[str, object], all_run_arm_names: list[str]
) -> str:
    """Refuse a suite run whose frozen inputs differ from its pre-registration.

    Args:
        eval_root: The eval root.
        all_frozen: The run's ``suite_frozen_fields``.
        all_run_arm_names: The suite arm names the run names.

    Returns:
        A status line naming the file.

    Raises:
        TrialRunFatal: The file is missing, unreadable, or differs from the run.
        OSError: The file exists and cannot be read.
    """
    file_path = frozen_comparison_path(eval_root, all_frozen)
    display_name = file_path.relative_to(eval_root).as_posix()
    all_differences = suite_differences(
        registered_suite_fields(eval_root, file_path),
        all_frozen,
        all_run_arm_names,
    )
    if all_differences:
        raise TrialRunFatal(
            f"{display_name}: the run differs from the pre-registration: {DIFFERENCE_SEPARATOR.join(all_differences)}"
        )
    return f"{display_name} matches"
