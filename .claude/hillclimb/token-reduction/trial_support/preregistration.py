"""Write a harness's pre-registration, and refuse a run whose frozen inputs differ from it.

``run_trials.py --write-preregistration`` writes ``preregistration/<harness>.json``
from a clean checkout, sorted keys, two-space indent, LF, one final newline::

    {
      "account_digest": "0d6e4079e367",        the --account-digest the arms are pinned to
      "arm_digests": {"baseline": "...", ...},  treatments.arm_digest of each named arm and, with a
                                                ladder, of every ladder-step arm of the harness
      "decision_digest": "...",                 first 12 hex digits of framed SHA-256 over decision_rule_paths
      "decision_rule_paths": [...],             comparison_support/decision.py and every eval-root file
                                                its imports load (decision_rule_paths)
      "fixture_sha256": "...",                  fixture_tree.fixture_tree_hash of fixture/
      "grader_digest": "...",                   provenance.grader_digest()
      "harness": "claude-code",
      "ladder": {...},                          ladder.json as decoded, or null when the eval root has none
      "runner_digest": "...",                   provenance.runner_digest(): run_trials.py and what it imports
      "order_seed": 20261205,
      "run_arms": ["baseline", ...],            the arm names a run must name, sorted, each
                                                ladder arm's -s<step> ending left out
      "tasks_sha256": "...",                    SHA-256 over the bytes of tasks.json
      "trials_per_task": 5,
      "written_from_commit": "..."              the checkout commit the writer ran from; never compared
    }

The writer refuses a named arm that already holds a trial the file would
count, one whose account, arm, grader and launch digests match. It lists the
ladder arms of the other steps by digest and does not count their trials, so
a step that ran before the file was written keeps its records and a later
step can still be pre-registered. It holds the run lock of every arm it
lists.

``require_preregistration`` runs before any record changes::

    no file for the run's harness    no check; refused under --supersede-stale
    a file                           every field above but written_from_commit equal to the run's
                                     current value, --trials, --seed, --account-digest and the arm
                                     names included, and every arm of the run listed with its
                                     current arm_digest; else TrialRunFatal naming each differing
                                     field (runner exit 2); a --recollect run of one arm passes
                                     when run_arms lists that arm

``grader_digest`` and ``decision_digest`` hash the runner's own eval root.
The arms, ``tasks.json`` and ``fixture/`` come from the eval root the run names.
The file names no account, person or host.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from token_table_support.config.constants import LINE_TERMINATOR, TEXT_ENCODING
from token_table_support.strict_json import decode_strict_json
from trial_support.config.constants import (
    ARMS_FILE_NAME,
    EVAL_ROOT,
    FIXTURE_DIRECTORY_NAME,
    TASKS_FILE_NAME,
)
from trial_support.config.ladder_constants import LADDER_DOCUMENT_KEY, LADDER_STEP_SUFFIX_TEMPLATE
from trial_support.config.run_guard_constants import (
    ACCOUNT_DIGEST_KEY,
    ARM_DIGESTS_KEY,
    DECISION_DIGEST_LENGTH,
    DECISION_RULE_ENTRY_PATH,
    DIFFERENCE_SEPARATOR,
    GRADER_DIGEST_KEY,
    HARNESS_KEY,
    ORDER_SEED_KEY,
    PREREGISTRATION_DIRECTORY_NAME,
    PREREGISTRATION_JSON_INDENT,
    PREREGISTRATION_SUFFIX,
    RUN_ARMS_KEY,
    RUNNER_DIGEST_KEY,
    TRIALS_PER_TASK_KEY,
    WRITTEN_FROM_COMMIT_KEY,
)
from trial_support.definitions import Arm, TrialRunFatal, load_arms
from trial_support.fixture_tree import fixture_tree_hash
from trial_support.ladder import load_ladder
from trial_support.manifest import replace_file
from trial_support.provenance import (
    framed_sha256,
    grader_digest,
    import_closure,
    runner_digest,
)
from trial_support.supersede import countable_trial_count
from trial_support.treatments import arm_digest


@dataclass(frozen=True)
class PreregistrationTerms:
    trial_count: int
    order_seed: int
    account_digest: str | None
    is_recollect: bool = False
    run_runner_digest: str | None = None
    run_grader_digest: str | None = None


def preregistration_relative_path(harness: str) -> str:
    """Return a harness's pre-registration file, relative to the eval root.

    Args:
        harness: The harness name.

    Returns:
        ``preregistration/<harness>.json``.
    """
    return PurePosixPath(
        PREREGISTRATION_DIRECTORY_NAME, harness + PREREGISTRATION_SUFFIX
    ).as_posix()


def preregistration_path(eval_root: Path, harness: str) -> Path:
    """Return a harness's pre-registration file under ``eval_root``.

    Args:
        eval_root: The eval root.
        harness: The harness name.

    Returns:
        ``<eval_root>/preregistration/<harness>.json``.
    """
    return eval_root / preregistration_relative_path(harness)


def decision_rule_paths(code_root: Path = EVAL_ROOT) -> list[str]:
    """Return the files that decide a comparison's verdict, relative to ``code_root``, sorted.

    Args:
        code_root: The eval root holding ``comparison_support/``.

    Returns:
        ``comparison_support/decision.py`` and every eval-root file its
        imports load, followed transitively (``provenance.import_closure``):
        its constants, ``arm_samples.py``, ``mann_whitney.py`` and the
        table-builder modules they read.

    Raises:
        OSError: A source file cannot be read.
        SyntaxError: A source file does not parse.
    """
    all_paths = import_closure(code_root, [code_root / DECISION_RULE_ENTRY_PATH])
    return sorted(each_path.relative_to(code_root).as_posix() for each_path in all_paths)


def decision_digest(code_root: Path = EVAL_ROOT) -> str:
    """Return the digest of the comparison's decision rule and every file it imports.

    Args:
        code_root: The eval root holding ``comparison_support/``.

    Returns:
        The first 12 hex digits of ``framed_sha256`` over each of
        ``decision_rule_paths``, named by its relative POSIX path.

    Raises:
        OSError: A decision-rule file cannot be read.
        SyntaxError: A source file does not parse.
    """
    all_inputs = [
        (each_relative, (code_root / each_relative).read_bytes()) for each_relative in decision_rule_paths(code_root)
    ]
    return framed_sha256(all_inputs)[:DECISION_DIGEST_LENGTH]


def run_arm_name(arm: Arm) -> str:
    """Return the name ``run_arms`` lists for an arm: a ladder arm's name without its step ending.

    ::

        baseline-s1 (ladder_step 1) -> baseline        baseline (no step) -> baseline

    Args:
        arm: An arm of ``arms.json``.

    Returns:
        The arm name, less ``-s<step>`` when the arm has a ``ladder_step``.
    """
    if arm.ladder_step is None:
        return arm.arm
    return arm.arm.removesuffix(LADDER_STEP_SUFFIX_TEMPLATE.format(ladder_step=arm.ladder_step))


def _one_harness(all_arms: list[Arm]) -> str:
    all_harnesses = sorted({each_arm.harness for each_arm in all_arms})
    if len(all_harnesses) != 1:
        raise TrialRunFatal(
            f"a pre-registration covers one harness; the arms name {all_harnesses}"
        )
    return all_harnesses[0]


def _frozen_fields(
    eval_root: Path, all_harness_arms: list[Arm], terms: PreregistrationTerms
) -> dict[str, object]:
    return {
        ACCOUNT_DIGEST_KEY: terms.account_digest,
        "decision_digest": decision_digest(),
        "decision_rule_paths": decision_rule_paths(),
        RUNNER_DIGEST_KEY: terms.run_runner_digest or runner_digest(),
        RUN_ARMS_KEY: sorted(run_arm_name(each_arm) for each_arm in all_harness_arms),
        "fixture_sha256": fixture_tree_hash(eval_root / FIXTURE_DIRECTORY_NAME),
        GRADER_DIGEST_KEY: terms.run_grader_digest or grader_digest(),
        HARNESS_KEY: _one_harness(all_harness_arms),
        LADDER_DOCUMENT_KEY: load_ladder(eval_root),
        ORDER_SEED_KEY: terms.order_seed,
        "tasks_sha256": hashlib.sha256(
            (eval_root / TASKS_FILE_NAME).read_bytes()
        ).hexdigest(),
        TRIALS_PER_TASK_KEY: terms.trial_count,
    }


def preregistration_bytes(all_fields: dict[str, object]) -> bytes:
    """Return the canonical file bytes of a pre-registration.

    Args:
        all_fields: The pre-registration's fields.

    Returns:
        Sorted-key JSON, two-space indent, ASCII only, with one final LF.
    """
    canonical_text = json.dumps(
        all_fields,
        indent=PREREGISTRATION_JSON_INDENT,
        sort_keys=True,
        ensure_ascii=True,
    )
    return (canonical_text + LINE_TERMINATOR).encode(TEXT_ENCODING)


def _require_no_countable_trials(
    eval_root: Path, all_arms: list[Arm], account_digest: str, claude_version: str | None
) -> None:
    current_grader_digest, current_runner_digest = grader_digest(), runner_digest()
    for each_arm in all_arms:
        countable_count = countable_trial_count(
            eval_root, each_arm, account_digest, current_grader_digest, claude_version, current_runner_digest
        )
        if countable_count:
            raise TrialRunFatal(
                f"arm {each_arm.arm} already holds {countable_count} trials that this pre-registration would count;"
                " a pre-registration comes before the first trial it governs"
            )


def governed_arms(eval_root: Path, harness: str) -> tuple[list[Arm], str | None]:
    """Return the arms the harness's existing pre-registration lists, and its pinned account.

    Args:
        eval_root: The eval root holding ``arms.json`` and ``preregistration/``.
        harness: The harness name.

    Returns:
        The listed arms that ``arms.json`` still defines, and the file's
        ``account_digest``; ``([], None)`` when there is no file.

    Raises:
        TrialRunFatal: The file or ``arms.json`` cannot be read.
        OSError: A file exists and cannot be read.
    """
    file_path = preregistration_path(eval_root, harness)
    if not file_path.is_file():
        return [], None
    all_registered = registered_fields(file_path, preregistration_relative_path(harness))
    registered_arms = all_registered.get(ARM_DIGESTS_KEY)
    registered_account = all_registered.get(ACCOUNT_DIGEST_KEY)
    all_listed = registered_arms if isinstance(registered_arms, dict) else {}
    all_governed = [
        each_arm
        for each_arm in load_arms(eval_root / ARMS_FILE_NAME)
        if each_arm.harness == harness and each_arm.arm in all_listed
    ]
    return all_governed, registered_account if isinstance(registered_account, str) else None


def _require_no_governed_trials(eval_root: Path, harness: str, claude_version: str | None) -> None:
    all_governed, registered_account = governed_arms(eval_root, harness)
    if registered_account is not None:
        _require_no_countable_trials(eval_root, all_governed, registered_account, claude_version)


def registered_arms(eval_root: Path, all_arms: list[Arm]) -> list[Arm]:
    """Return the arms a pre-registration of ``all_arms`` lists in ``arm_digests``.

    Args:
        eval_root: The eval root holding ``arms.json`` and ``ladder.json``.
        all_arms: The named arms, of one harness.

    Returns:
        The named arms, then every ladder arm of their harness that is not
        named; only the named arms when the eval root has no ladder.

    Raises:
        TrialRunFatal: The arms span two harnesses, or ``arms.json`` or
            ``ladder.json`` breaks a rule.
        OSError: A file exists and cannot be read.
    """
    harness = _one_harness(all_arms)
    if load_ladder(eval_root) is None:
        return list(all_arms)
    all_ladder_arms = [
        each_arm
        for each_arm in load_arms(eval_root / ARMS_FILE_NAME)
        if each_arm.harness == harness and each_arm.ladder_step is not None
    ]
    return all_arms + [each_arm for each_arm in all_ladder_arms if each_arm not in all_arms]


def write_preregistration(
    eval_root: Path,
    all_arms: list[Arm],
    terms: PreregistrationTerms,
    source_commit: str | None = None,
    claude_version: str | None = None,
) -> Path:
    """Write the pre-registration of the named arms of one harness, and of its ladder, replacing any earlier one.

    When the eval root holds ``ladder.json``, the file also names every
    ladder-step arm of the harness in ``arms.json``, so one file covers
    every step before the first trial of step 1.

    Args:
        eval_root: The eval root holding ``arms.json``, ``tasks.json`` and ``fixture/``.
        all_arms: The arms the comparison runs, of one harness.
        terms: The trials per task, order seed and pinned account digest.
        source_commit: The checkout commit the file is written from, kept as
            ``written_from_commit`` and never compared, or None.
        claude_version: The ``claude --version`` text a run would compare
            records with, so a record from another version does not count,
            or None to leave versions out.

    Returns:
        The written file.

    Raises:
        TrialRunFatal: The account digest is missing, the arms span two
            harnesses, a named arm already holds a trial whose account, arm,
            grader and launch digests match (one the pre-registration would count),
            or an arm the existing pre-registration lists holds such a trial
            under that file's account.
        OSError: A frozen input cannot be read or the file cannot be written.
    """
    if terms.account_digest is None:
        raise TrialRunFatal(
            "a pre-registration pins one account; pass --account-digest"
        )
    harness = _one_harness(all_arms)
    all_registered_arms = registered_arms(eval_root, all_arms)
    _require_no_countable_trials(eval_root, all_arms, terms.account_digest, claude_version)
    _require_no_governed_trials(eval_root, harness, claude_version)
    all_fields = {
        **_frozen_fields(eval_root, all_arms, terms),
        ARM_DIGESTS_KEY: {each_arm.arm: arm_digest(each_arm) for each_arm in all_registered_arms},
        WRITTEN_FROM_COMMIT_KEY: source_commit,
    }
    file_path = preregistration_path(eval_root, harness)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    replace_file(file_path, preregistration_bytes(all_fields))
    return file_path


def registered_fields(file_path: Path, display_name: str) -> dict[str, object]:
    """Read a pre-registration file as one strict JSON object.

    Args:
        file_path: The file.
        display_name: Its name for failure messages.

    Returns:
        The file's fields.

    Raises:
        TrialRunFatal: The file is not UTF-8 strict JSON or holds no object.
        OSError: The file cannot be read.
    """
    try:
        registered = decode_strict_json(file_path.read_bytes().decode(TEXT_ENCODING))
    except (UnicodeDecodeError, ValueError) as error:
        raise TrialRunFatal(
            f"{display_name}: cannot be read as a JSON object ({error})"
        ) from error
    if not isinstance(registered, dict):
        raise TrialRunFatal(f"{display_name}: must hold a JSON object")
    return registered


def _arm_difference(arm: Arm, all_arm_digest_by_name: dict[object, object]) -> str | None:
    registered_digest = all_arm_digest_by_name.get(arm.arm)
    if registered_digest is None:
        return f"arm {arm.arm} is not pre-registered"
    if registered_digest != arm_digest(arm):
        return f"{ARM_DIGESTS_KEY}.{arm.arm} pre-registered {registered_digest!r}, current {arm_digest(arm)!r}"
    return None


def _differences(
    all_registered: dict[str, object], all_frozen: dict[str, object], all_arms: list[Arm], is_recollect: bool
) -> list[str]:
    registered_run_arms = all_registered.get(RUN_ARMS_KEY)
    run_arm_names = {run_arm_name(each_arm) for each_arm in all_arms}
    if is_recollect and isinstance(registered_run_arms, list) and run_arm_names <= set(registered_run_arms):
        all_frozen = {**all_frozen, RUN_ARMS_KEY: registered_run_arms}
    all_differences = [
        f"{each_key} pre-registered {all_registered.get(each_key)!r}, current {each_frozen!r}"
        for each_key, each_frozen in all_frozen.items()
        if all_registered.get(each_key) != each_frozen
    ]
    registered_arms = all_registered.get(ARM_DIGESTS_KEY)
    all_arm_digest_by_name = registered_arms if isinstance(registered_arms, dict) else {}
    all_arm_differences = [_arm_difference(each_arm, all_arm_digest_by_name) for each_arm in all_arms]
    return all_differences + [each for each in all_arm_differences if each is not None]


def _harness_status(
    eval_root: Path, harness: str, all_arms: list[Arm], terms: PreregistrationTerms, is_required: bool
) -> str:
    display_name = preregistration_relative_path(harness)
    file_path = preregistration_path(eval_root, harness)
    if not file_path.is_file() and is_required:
        raise TrialRunFatal(f"{display_name}: missing; a --supersede-stale run needs a committed pre-registration")
    if not file_path.is_file():
        return f"{display_name} is missing; a live --supersede-stale run refuses"
    harness_arms = [each_arm for each_arm in all_arms if each_arm.harness == harness]
    all_differences = _differences(
        registered_fields(file_path, display_name), _frozen_fields(eval_root, harness_arms, terms), harness_arms, terms.is_recollect
    )
    if all_differences:
        raise TrialRunFatal(
            f"{display_name}: the run differs from the pre-registration: {DIFFERENCE_SEPARATOR.join(all_differences)}"
        )
    return f"{display_name} matches"


def require_preregistration(
    eval_root: Path, all_arms: list[Arm], terms: PreregistrationTerms, is_required: bool
) -> list[str]:
    """Refuse a run whose frozen inputs differ from its harness's pre-registration.

    Args:
        eval_root: The eval root the run names.
        all_arms: The arms of the run.
        terms: The run's trial count, order seed and pinned account digest.
        is_required: Whether a missing pre-registration refuses the run.

    Returns:
        One status line per harness of the run, naming its file and whether
        it matches or is missing.

    Raises:
        TrialRunFatal: The file differs from the run, cannot be read, or is
            missing while ``is_required``.
        OSError: A frozen input cannot be read.
    """
    return [
        _harness_status(eval_root, each_harness, all_arms, terms, is_required)
        for each_harness in sorted({each_arm.harness for each_arm in all_arms})
    ]
