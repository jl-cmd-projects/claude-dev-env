"""Write the pre-registration of one comparison, and refuse a run whose frozen inputs differ from it.

``run_trials.py --write-preregistration`` writes one file per comparison: the
named arms of one harness at one ladder step. The file name holds the step and
the first 8 hex digits of the SHA-256 over the sorted run arm names, one per line::

    preregistration/claude-code/s1-3f9a0c12.json    baseline-s1, no-mcp-servers-s1, ... (step 1)
    preregistration/claude-code/s2-3f9a0c12.json    the same arms at step 2
    preregistration/claude-code/s1-77d0b4e1.json    the M3 arms at step 1
    preregistration/claude-code/5b1d77e0.json       arms outside the ladder

The writer writes it from a clean checkout, sorted keys, two-space indent, LF,
one final newline::

    {
      "account_digest": "0d6e4079e367",        the --account-digest the arms are pinned to
      "arm_digests": {"baseline-s1": "...", ...},  treatments.arm_digest of each named arm
      "decision_digest": "...",                 first 12 hex digits of framed SHA-256 over decision_rule_paths
      "decision_rule_paths": [...],             comparison_support/decision.py and every eval-root file
                                                its imports load (decision_rule_paths)
      "fixture_sha256": "...",                  fixture_tree.fixture_tree_hash of fixture/
      "grader_digest": "...",                   provenance.grader_digest()
      "harness": "claude-code",
      "ladder": {...},                          ladder.json as decoded, or null when the eval root has none
      "runner_digest": "...",                   provenance.runner_digest(): run_trials.py and what it imports
      "order_seed": 20261205,
      "claude_version": "2.5.0 (Claude Code)",  claude --version when the file was written
      "user_config_digest": "...",              trial_support.claude_user_config for the pinned account
      "prior_trial_counts": {"baseline-s1": 35},  trials a named arm held when the file was written;
                                                never compared
      "run_arms": ["baseline", ...],            the arm names a run must name, sorted, each
                                                ladder arm's -s<step> ending left out
      "tasks_sha256": "...",                    SHA-256 over the bytes of tasks.json
      "trials_per_task": 5,
      "written_from_commit": "..."              the checkout commit the writer ran from; never compared
    }

A named arm may already hold trials whose account, arm, grader and launch
digests match when it is the ``baseline`` arm or another file of the step
lists it, such as a baseline that an earlier comparison collected. The writer
does not refuse it; ``prior_trial_counts`` names each such arm and its count
when the file is written, and no run compares that field. Any other named arm
that holds such trials is refused, so a comparison is never written after its
own treatment trials ran. The writer
refuses to replace a file whose arms hold such trials beyond those counts, and
refuses a comparison that lists an arm another file of its step lists under
another account, decision digest, seed or trial count. Another step, or
another arm set at the same step, is another file, so a later step and a
later comparison can be pre-registered after earlier ones ran. The writer
holds the run lock of every arm it names, and of every arm an earlier file of
the same comparison names.

``require_preregistration`` runs before any record changes. It reads the
file of the run's arms, or, for a ``--recollect`` run, every file of the
run's step whose ``run_arms`` hold the arm, and the run must match each::

    no file names a run arm          no check; refused under --supersede-stale
    another file names a run arm     TrialRunFatal: a run names the arms of one pre-registration
    a file                           every field above but written_from_commit equal to the run's
                                     current value, --trials, --seed, --account-digest and the arm
                                     names included, and every arm of the run listed with its
                                     current arm_digest; else TrialRunFatal naming each differing
                                     field (runner exit 2); a --recollect run of one arm passes
                                     when run_arms lists that arm

A run compares ``claude_version`` and ``user_config_digest`` only when both
the file and the run name one: a dry run probes neither, and a file written
without them pins neither. A live pre-registered run counts a record only when
its ``claude_version`` and ``user_config_digest`` equal the run's
(``trial_support.supersede``); a record without ``user_config_digest``, such as
one written before the runner recorded it, is stale under a run that probes
one, and the writer leaves it out of ``prior_trial_counts``. ``grader_digest`` and ``decision_digest`` hash the
runner's own eval root.
The arms, ``tasks.json`` and ``fixture/`` come from the eval root the run names.
The file names no account, person or host.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

from token_table_support.config.constants import LINE_TERMINATOR, TEXT_ENCODING
from token_table_support.strict_json import decode_strict_json
from trial_support.config.constants import (
    ARMS_FILE_NAME,
    EVAL_ROOT,
    FIXTURE_DIRECTORY_NAME,
    TASKS_FILE_NAME,
)
from trial_support.config.ladder_constants import (
    LADDER_DOCUMENT_KEY,
    LADDER_STEP_SUFFIX_TEMPLATE,
)
from trial_support.config.run_guard_constants import (
    ACCOUNT_DIGEST_KEY,
    ALL_PROBED_PIN_KEYS,
    ARM_DIGESTS_KEY,
    BASELINE_RUN_ARM_NAME,
    CLAUDE_VERSION_KEY,
    COMPARISON_ARM_SEPARATOR,
    COMPARISON_DIGEST_LENGTH,
    COMPARISON_DIGEST_PATTERN,
    COMPARISON_FILE_PATTERN,
    COMPARISON_STEP_PREFIX_TEMPLATE,
    DECISION_DIGEST_KEY,
    DECISION_DIGEST_LENGTH,
    DECISION_RULE_ENTRY_PATH,
    DIFFERENCE_SEPARATOR,
    GRADER_DIGEST_KEY,
    HARNESS_KEY,
    ORDER_SEED_KEY,
    PREREGISTRATION_DIRECTORY_NAME,
    PREREGISTRATION_JSON_INDENT,
    PREREGISTRATION_SUFFIX,
    PRIOR_TRIAL_COUNTS_KEY,
    RUN_ARMS_KEY,
    RUNNER_DIGEST_KEY,
    TRIALS_PER_TASK_KEY,
    USER_CONFIG_DIGEST_KEY,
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
    run_claude_version: str | None = None
    run_user_config_digest: str | None = None


def _step_prefix(ladder_step: int | None) -> str:
    return "" if ladder_step is None else COMPARISON_STEP_PREFIX_TEMPLATE.format(ladder_step=ladder_step)


def comparison_relative_path(harness: str, ladder_step: int | None, all_run_arm_names: Iterable[str]) -> str:
    """Return the pre-registration file of one comparison, relative to the eval root.

    ::

        "claude-code", 1, ["baseline", "no-mcp-servers"]  ->  "preregistration/claude-code/s1-<8 hex>.json"
        "claude-code", None, ["baseline"]                  ->  "preregistration/claude-code/<8 hex>.json"

    Args:
        harness: The record harness.
        ladder_step: The comparison's ladder step, or None for arms outside the ladder.
        all_run_arm_names: The run arm names, each ladder arm's ``-s<step>`` ending left out.

    Returns:
        The path; the 8 hex digits start the SHA-256 over the sorted distinct names, one per line.
    """
    arms_text = COMPARISON_ARM_SEPARATOR.join(sorted(set(all_run_arm_names)))
    arms_digest = hashlib.sha256(arms_text.encode(TEXT_ENCODING)).hexdigest()[:COMPARISON_DIGEST_LENGTH]
    return PurePosixPath(
        PREREGISTRATION_DIRECTORY_NAME, harness, _step_prefix(ladder_step) + arms_digest + PREREGISTRATION_SUFFIX
    ).as_posix()


def _one_step(all_arms: list[Arm]) -> int | None:
    all_steps = {each_arm.ladder_step for each_arm in all_arms}
    if len(all_steps) != 1:
        raise TrialRunFatal(f"a pre-registration covers one ladder step; the arms name {sorted(all_steps, key=str)}")
    return all_steps.pop()


def arms_comparison_path(eval_root: Path, all_arms: list[Arm]) -> Path:
    """Return the pre-registration file of the comparison these arms make.

    Args:
        eval_root: The eval root.
        all_arms: The arms, of one harness and one ladder step.

    Returns:
        ``<eval_root>/`` joined with ``comparison_relative_path`` of their harness, step and run arm names.

    Raises:
        TrialRunFatal: The arms span two harnesses or two steps.
    """
    return eval_root / comparison_relative_path(
        _one_harness(all_arms), _one_step(all_arms), [run_arm_name(each_arm) for each_arm in all_arms]
    )


def _registered_run_arms(file_path: Path, eval_root: Path) -> set[str]:
    run_arms = registered_fields(file_path, file_path.relative_to(eval_root).as_posix()).get(RUN_ARMS_KEY)
    return {str(each_name) for each_name in run_arms} if isinstance(run_arms, list) else set()


def overlapping_files(eval_root: Path, all_arms: list[Arm]) -> list[Path]:
    """List the pre-registration files of the arms' harness and step that name one of the arms.

    Args:
        eval_root: The eval root.
        all_arms: The arms, of one harness and one ladder step.

    Returns:
        The files, sorted, whose ``run_arms`` hold a run arm name of the arms.

    Raises:
        TrialRunFatal: The arms span two harnesses or two steps, or a file is not a JSON object.
        OSError: A file exists and cannot be read.
    """
    directory = eval_root / PREREGISTRATION_DIRECTORY_NAME / _one_harness(all_arms)
    if not directory.is_dir():
        return []
    step_prefix = _step_prefix(_one_step(all_arms))
    all_names = {run_arm_name(each_arm) for each_arm in all_arms}
    return [
        each_path
        for each_path in sorted(directory.glob(COMPARISON_FILE_PATTERN))
        if each_path.stem.startswith(step_prefix)
        and COMPARISON_DIGEST_PATTERN.fullmatch(each_path.stem.removeprefix(step_prefix)) is not None
        and all_names & _registered_run_arms(each_path, eval_root)
    ]


def governing_files(eval_root: Path, all_arms: list[Arm], is_recollect: bool) -> list[Path]:
    """Return the pre-registration files a run of these arms must match.

    ::

        --recollect of baseline-s1, two step-1 files list it -> [both files]; the run matches each,
                                                     its own single-arm file included
        the arms' own comparison file exists          -> [that file]
        no file of the step names a run arm           -> []

    Args:
        eval_root: The eval root.
        all_arms: The run's arms, of one harness and one ladder step.
        is_recollect: Whether the run recollects trials of a registered comparison.

    Returns:
        The files, sorted.

    Raises:
        TrialRunFatal: A file of the step names a run arm with other arms, and the run is not
            a recollect run whose arms that file lists.
        OSError: A file exists and cannot be read.
    """
    all_overlapping = overlapping_files(eval_root, all_arms)
    all_names = {run_arm_name(each_arm) for each_arm in all_arms}
    all_covering = [
        each_path for each_path in all_overlapping if all_names <= _registered_run_arms(each_path, eval_root)
    ]
    if is_recollect and all_covering and len(all_covering) == len(all_overlapping):
        return all_covering
    exact_path = arms_comparison_path(eval_root, all_arms)
    if exact_path.is_file():
        return [exact_path]
    if all_overlapping:
        all_display = [each_path.relative_to(eval_root).as_posix() for each_path in all_overlapping]
        raise TrialRunFatal(
            f"{sorted(all_names)} are pre-registered with other arms in {all_display};"
            " a run names the arms of one pre-registration"
        )
    return []


def has_preregistration(eval_root: Path, all_arms: list[Arm]) -> bool:
    """Report whether a pre-registration file names an arm of the run.

    Args:
        eval_root: The eval root.
        all_arms: The run's arms.

    Returns:
        Whether, for some harness of the run, its comparison's file exists or a file of its step names one of its arms.

    Raises:
        TrialRunFatal: The arms of one harness span two steps, or a file is not a JSON object.
        OSError: A file exists and cannot be read.
    """
    for each_harness in sorted({each_arm.harness for each_arm in all_arms}):
        harness_arms = [each_arm for each_arm in all_arms if each_arm.harness == each_harness]
        if arms_comparison_path(eval_root, harness_arms).is_file() or overlapping_files(eval_root, harness_arms):
            return True
    return False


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
        DECISION_DIGEST_KEY: decision_digest(),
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
        CLAUDE_VERSION_KEY: terms.run_claude_version,
        USER_CONFIG_DIGEST_KEY: terms.run_user_config_digest,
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


def _countable_counts(
    eval_root: Path,
    all_arms: list[Arm],
    account_digest: str,
    claude_version: str | None,
    user_config_digest: str | None,
) -> dict[str, int]:
    current_grader_digest, current_runner_digest = grader_digest(), runner_digest()
    all_counts = {
        each_arm.arm: countable_trial_count(
            eval_root,
            each_arm,
            account_digest,
            current_grader_digest,
            claude_version,
            current_runner_digest,
            user_config_digest,
        )
        for each_arm in all_arms
    }
    return {each_name: each_count for each_name, each_count in all_counts.items() if each_count}


def governed_arms(eval_root: Path, file_path: Path) -> tuple[list[Arm], str | None]:
    """Return the arms an existing pre-registration file lists, and its pinned account.

    Args:
        eval_root: The eval root holding ``arms.json`` and ``preregistration/``.
        file_path: The pre-registration file, such as ``arms_comparison_path`` of a run's arms.

    Returns:
        The listed arms that ``arms.json`` still defines, and the file's
        ``account_digest``; ``([], None)`` when there is no file.

    Raises:
        TrialRunFatal: The file or ``arms.json`` cannot be read.
        OSError: A file exists and cannot be read.
    """
    if not file_path.is_file():
        return [], None
    all_registered = registered_fields(file_path, file_path.relative_to(eval_root).as_posix())
    registered_arms = all_registered.get(ARM_DIGESTS_KEY)
    registered_account = all_registered.get(ACCOUNT_DIGEST_KEY)
    all_listed = registered_arms if isinstance(registered_arms, dict) else {}
    all_governed = [
        each_arm
        for each_arm in load_arms(eval_root / ARMS_FILE_NAME)
        if each_arm.harness == all_registered.get(HARNESS_KEY) and each_arm.arm in all_listed
    ]
    return all_governed, registered_account if isinstance(registered_account, str) else None


def _require_no_governed_trials(
    eval_root: Path, file_path: Path, claude_version: str | None, user_config_digest: str | None
) -> None:
    all_governed, registered_account = governed_arms(eval_root, file_path)
    if registered_account is None:
        return
    display_name = file_path.relative_to(eval_root).as_posix()
    prior_counts = registered_fields(file_path, display_name).get(PRIOR_TRIAL_COUNTS_KEY)
    all_prior_counts = prior_counts if isinstance(prior_counts, dict) else {}
    all_counts = _countable_counts(eval_root, all_governed, registered_account, claude_version, user_config_digest)
    for each_name, each_count in all_counts.items():
        prior_count = all_prior_counts.get(each_name)
        governed_count = each_count - (prior_count if isinstance(prior_count, int) else 0)
        if governed_count > 0:
            raise TrialRunFatal(
                f"arm {each_name} already holds {governed_count} trials that {display_name} governs;"
                " a pre-registration comes before the first trial it governs"
            )


def _require_listed_prior_arms(
    eval_root: Path, all_arms: list[Arm], all_counts: dict[str, int], file_path: Path
) -> None:
    all_listed_elsewhere = {
        each_name
        for each_path in overlapping_files(eval_root, all_arms)
        if each_path != file_path
        for each_name in _registered_run_arms(each_path, eval_root)
    }
    for each_arm in all_arms:
        name = run_arm_name(each_arm)
        if each_arm.arm in all_counts and name != BASELINE_RUN_ARM_NAME and name not in all_listed_elsewhere:
            raise TrialRunFatal(
                f"arm {each_arm.arm} already holds {all_counts[each_arm.arm]} trials and no other"
                " pre-registration of its step lists it; a pre-registration comes before the first"
                " trial of a treatment arm"
            )


def _require_shared_terms(eval_root: Path, all_arms: list[Arm], terms: PreregistrationTerms, file_path: Path) -> None:
    all_terms = {
        ACCOUNT_DIGEST_KEY: terms.account_digest,
        DECISION_DIGEST_KEY: decision_digest(),
        ORDER_SEED_KEY: terms.order_seed,
        TRIALS_PER_TASK_KEY: terms.trial_count,
    }
    for each_path in overlapping_files(eval_root, all_arms):
        if each_path == file_path:
            continue
        display_name = each_path.relative_to(eval_root).as_posix()
        all_registered = registered_fields(each_path, display_name)
        all_differences = [
            f"{each_key} {all_registered.get(each_key)!r} there, {each_term!r} here"
            for each_key, each_term in all_terms.items()
            if all_registered.get(each_key) != each_term
        ]
        if all_differences:
            raise TrialRunFatal(
                f"{display_name} lists an arm of this comparison under other terms: {DIFFERENCE_SEPARATOR.join(all_differences)}"
            )


def write_preregistration(
    eval_root: Path,
    all_arms: list[Arm],
    terms: PreregistrationTerms,
    source_commit: str | None = None,
    claude_version: str | None = None,
) -> Path:
    """Write the pre-registration of one comparison, the named arms of one harness at one step, replacing an earlier one.

    Args:
        eval_root: The eval root holding ``arms.json``, ``tasks.json`` and ``fixture/``.
        all_arms: The arms the comparison runs, of one harness.
        terms: The trials per task, order seed and pinned account digest; a
            ``run_user_config_digest`` also leaves out of the counts every
            record with another ``user_config_digest`` or none.
        source_commit: The checkout commit the file is written from, kept as
            ``written_from_commit`` and never compared, or None.
        claude_version: The ``claude --version`` text a run would compare
            records with, so a record from another version does not count,
            or None to leave versions out.

    Returns:
        The written file.

    Raises:
        TrialRunFatal: The account digest is missing, the arms span two
            harnesses or two steps, or an arm the file it would replace lists
            holds a trial whose account, arm, grader and launch digests match
            under that file's account, or a named arm other than ``baseline``
            holds such a trial and no other file of the step lists it.
        OSError: A frozen input cannot be read or the file cannot be written.
    """
    if terms.account_digest is None:
        raise TrialRunFatal(
            "a pre-registration pins one account; pass --account-digest"
        )
    file_path = arms_comparison_path(eval_root, all_arms)
    _require_no_governed_trials(eval_root, file_path, claude_version, terms.run_user_config_digest)
    _require_shared_terms(eval_root, all_arms, terms, file_path)
    all_prior_counts = _countable_counts(
        eval_root, all_arms, terms.account_digest, claude_version, terms.run_user_config_digest
    )
    _require_listed_prior_arms(eval_root, all_arms, all_prior_counts, file_path)
    terms = replace(terms, run_claude_version=terms.run_claude_version or claude_version)
    all_fields = {
        **_frozen_fields(eval_root, all_arms, terms),
        ARM_DIGESTS_KEY: {each_arm.arm: arm_digest(each_arm) for each_arm in all_arms},
        PRIOR_TRIAL_COUNTS_KEY: all_prior_counts,
        WRITTEN_FROM_COMMIT_KEY: source_commit,
    }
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
        and not (each_key in ALL_PROBED_PIN_KEYS and None in (all_registered.get(each_key), each_frozen))
    ]
    registered_arms = all_registered.get(ARM_DIGESTS_KEY)
    all_arm_digest_by_name = registered_arms if isinstance(registered_arms, dict) else {}
    all_arm_differences = [_arm_difference(each_arm, all_arm_digest_by_name) for each_arm in all_arms]
    return all_differences + [each for each in all_arm_differences if each is not None]


def _harness_status(
    eval_root: Path, harness: str, all_arms: list[Arm], terms: PreregistrationTerms, is_required: bool
) -> str:
    harness_arms = [each_arm for each_arm in all_arms if each_arm.harness == harness]
    all_files = governing_files(eval_root, harness_arms, terms.is_recollect)
    if not all_files:
        display_name = arms_comparison_path(eval_root, harness_arms).relative_to(eval_root).as_posix()
        if is_required:
            raise TrialRunFatal(f"{display_name}: missing; a --supersede-stale run needs a committed pre-registration")
        return f"{display_name} is missing; a live --supersede-stale run refuses"
    return DIFFERENCE_SEPARATOR.join(_file_status(eval_root, each_path, harness_arms, terms) for each_path in all_files)


def _file_status(eval_root: Path, file_path: Path, all_harness_arms: list[Arm], terms: PreregistrationTerms) -> str:
    display_name = file_path.relative_to(eval_root).as_posix()
    all_differences = _differences(
        registered_fields(file_path, display_name), _frozen_fields(eval_root, all_harness_arms, terms), all_harness_arms, terms.is_recollect
    )
    if all_differences:
        raise TrialRunFatal(
            f"{display_name}: the run differs from the pre-registration: {DIFFERENCE_SEPARATOR.join(all_differences)}"
        )
    return f"{display_name} matches"


def require_preregistration(
    eval_root: Path, all_arms: list[Arm], terms: PreregistrationTerms, is_required: bool
) -> list[str]:
    """Refuse a run whose frozen inputs differ from its comparison's pre-registration.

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
