"""Read the committed provenance log of one arm and count the accounts and graders its trials ran on.

One line per committed trial in ``run_logs/<harness>/<arm>.jsonl``, written by
the runner. This reader needs three keys and reads two more when present::

    task_id, trial_id, account_digest    identifiers, required on every line
    arm_digest                           identifier, absent on lines written before the key existed
    grader_digest                        identifier, absent on lines written before the key existed

A log that is missing leaves every trial of the arm ``unrecorded``, and a
line without ``grader_digest`` counts its trial's grader as ``unrecorded``.

A line without ``arm_digest`` is a legacy line when its keys are exactly the
fourteen keys the runner wrote before ``arm_digest`` existed
(``ALL_LEGACY_PROVENANCE_KEYS``), as every committed baseline line is. An arm
whose lines carry ``arm_digest`` and also hold a line without it that is not
legacy, or a trial with no line, has a partly unrecorded definition
(``ArmProvenance.has_partial_arm_digests``). A log that
is a symbolic link, holds a carriage return or malformed JSON, lacks a
required key, or repeats a ``(task_id, trial_id)`` pair is refused with
``TableBuildRunFatal``. A line whose trial has no manifest row is read and
never counted.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from token_table_support.config.constants import (
    ACCOUNT_COUNT_SEPARATOR,
    ALL_LEGACY_PROVENANCE_KEYS,
    ALL_PROVENANCE_IDENTIFIER_KEYS,
    ARM_DIGEST_KEY,
    GRADER_DIGEST_KEY,
    IDENTIFIER_PATTERN,
    IDENTIFIER_RULE,
    PROVENANCE_DIRECTORY_NAME,
    PROVENANCE_SUFFIX,
    UNRECORDED_ACCOUNT,
)
from token_table_support.records import TableBuildRunFatal, TrialRow, read_json_lines


@dataclass(frozen=True)
class ProvenanceEntry:
    account_digest: str
    arm_digest: str | None
    grader_digest: str | None = None
    is_legacy: bool = False


@dataclass(frozen=True)
class ArmProvenance:
    account_counts: tuple[tuple[str, int], ...]
    all_arm_digests: frozenset[str]
    grader_counts: tuple[tuple[str, int], ...] = ()
    has_partial_arm_digests: bool = False

    @property
    def all_accounts(self) -> frozenset[str]:
        return frozenset(each_account for each_account, _ in self.account_counts)


def provenance_log_path(harness: str, arm: str) -> str:
    """Return one arm's provenance log path relative to the eval root.

    Args:
        harness: The harness name.
        arm: The arm name.

    Returns:
        ``run_logs/<harness>/<arm>.jsonl``.
    """
    return PurePosixPath(
        PROVENANCE_DIRECTORY_NAME, harness, arm + PROVENANCE_SUFFIX
    ).as_posix()


def _identifier(all_fields: dict[str, object], field_name: str, location: str) -> str:
    field_entry = all_fields.get(field_name)
    if not isinstance(field_entry, str) or not IDENTIFIER_PATTERN.fullmatch(
        field_entry
    ):
        raise TableBuildRunFatal(
            f"{location}: {field_name} must match {IDENTIFIER_RULE}, got {field_entry!r}"
        )
    return field_entry


def load_provenance(
    root: Path, harness: str, arm: str
) -> dict[tuple[str, str], ProvenanceEntry]:
    """Read one arm's provenance log keyed by ``(task_id, trial_id)``.

    Args:
        root: Eval root holding ``run_logs/``.
        harness: The harness name.
        arm: The arm name.

    Returns:
        Each line's account and arm digests, or an empty mapping when the log is missing.

    Raises:
        TableBuildRunFatal: The log is a symbolic link or not a regular file,
            a line is unreadable or lacks a required identifier, or a trial
            key repeats.
    """
    display_name = provenance_log_path(harness, arm)
    log_path = root / display_name
    if log_path.is_symlink():
        raise TableBuildRunFatal(f"{display_name}: is a symbolic link")
    if not log_path.exists():
        return {}
    if not log_path.is_file():
        raise TableBuildRunFatal(f"{display_name}: is not a regular file")
    entry_by_trial: dict[tuple[str, str], ProvenanceEntry] = {}
    for each_line_number, _, each_candidate in read_json_lines(log_path, display_name):
        location = f"{display_name}:{each_line_number}"
        trial_key, entry = _parse_line(each_candidate, location)
        if trial_key in entry_by_trial:
            raise TableBuildRunFatal(f"{location}: repeats task {trial_key[0]!r} trial {trial_key[1]!r}")
        entry_by_trial[trial_key] = entry
    return entry_by_trial


def _parse_line(candidate: object, location: str) -> tuple[tuple[str, str], ProvenanceEntry]:
    if not isinstance(candidate, dict):
        raise TableBuildRunFatal(f"{location}: line must be a JSON object")
    task_id, trial_id, account = (
        _identifier(candidate, each_key, location) for each_key in ALL_PROVENANCE_IDENTIFIER_KEYS
    )
    arm_digest = _identifier(candidate, ARM_DIGEST_KEY, location) if ARM_DIGEST_KEY in candidate else None
    grader_digest = _identifier(candidate, GRADER_DIGEST_KEY, location) if GRADER_DIGEST_KEY in candidate else None
    is_legacy = arm_digest is None and set(candidate) == ALL_LEGACY_PROVENANCE_KEYS
    return (task_id, trial_id), ProvenanceEntry(account, arm_digest, grader_digest, is_legacy)


def arm_provenance(root: Path, all_arm_trials: Sequence[TrialRow]) -> ArmProvenance:
    """Count the accounts one arm's trials ran on and collect its arm digests.

    Args:
        root: Eval root holding ``run_logs/``.
        all_arm_trials: The manifest rows of one ``(harness, arm)``.

    Returns:
        Account digests with their trial counts, sorted by digest, with
        ``unrecorded`` for a trial whose log line is missing, the set of
        ``arm_digest`` values the arm's lines carry, and grader digests with
        their trial counts, ``unrecorded`` for a trial whose line is missing
        or lacks ``grader_digest``, and whether a line carries ``arm_digest``
        while another trial has no line or a line without it that is not legacy.

    Raises:
        TableBuildRunFatal: ``load_provenance`` refuses the arm's log.
    """
    first_trial = all_arm_trials[0]
    entry_by_trial = load_provenance(root, first_trial.harness, first_trial.arm)
    all_entries = [
        entry_by_trial.get((each.task_id, each.trial_id)) for each in all_arm_trials
    ]
    count_by_account = Counter(
        each_entry.account_digest if each_entry is not None else UNRECORDED_ACCOUNT
        for each_entry in all_entries
    )
    count_by_grader = Counter(
        each_entry.grader_digest if each_entry is not None and each_entry.grader_digest else UNRECORDED_ACCOUNT
        for each_entry in all_entries
    )
    has_any_arm_digest = any(each_entry is not None and each_entry.arm_digest for each_entry in all_entries)
    has_unexplained_gap = any(
        each_entry is None or (not each_entry.arm_digest and not each_entry.is_legacy) for each_entry in all_entries
    )
    return ArmProvenance(
        account_counts=tuple(sorted(count_by_account.items())),
        grader_counts=tuple(sorted(count_by_grader.items())),
        has_partial_arm_digests=has_any_arm_digest and has_unexplained_gap,
        all_arm_digests=frozenset(
            each_entry.arm_digest
            for each_entry in all_entries
            if each_entry is not None and each_entry.arm_digest
        ),
    )


def account_counts_text(all_account_counts: Sequence[tuple[str, int]]) -> str:
    """Render digest counts as ``digest (count)`` items joined by a comma.

    Args:
        all_account_counts: Pairs from ``ArmProvenance.account_counts`` or ``ArmProvenance.grader_counts``.

    Returns:
        Text such as ``0d6e4079e367 (34), dc814dd1fe68 (1)``.
    """
    return ACCOUNT_COUNT_SEPARATOR.join(
        f"{each_account} ({each_count})" for each_account, each_count in all_account_counts
    )
