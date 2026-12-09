"""Name each arm's model-ladder step and read the pre-registered baseline-too-weak thresholds.

The ladder runs every claude-code arm on one model and effort per step (step 1
Sonnet 5.5 medium, step 2 Opus 5.5 medium, step 3 Fable 5.2 high) and steps
up only on a ladder failure. A comparison pairs arms of one step only::

    arms.json {"harness": "h", "arm": "x", "ladder_step": 2}    -> step 2, base arm "x"
    arm name "no-mcp-servers-s1", no ladder_step in arms.json   -> step 1, base arm "no-mcp-servers"
    arm name "baseline", no ladder_step in arms.json            -> legacy, base arm "baseline"
    arms.json step 2 and arm name "x-s1"                        refused

``arms.json`` is the arm definition file; an arm absent from it, or listed
without ``ladder_step``, falls back to the ``-s<k>`` name suffix. A legacy
arm, such as the committed Fable ``baseline``, pairs only with legacy arms.

``ladder.json`` holds the thresholds under ``baseline_too_weak``, each a JSON
number or a fraction string read exactly, so ``0.8`` and ``"4/5"`` are the
same threshold::

    {"baseline_too_weak": {"pooled_pass_fraction_minimum": "4/5",
                           "task_pass_fraction_minimum": "3/5"}}

Every other key of either file is ignored here. A file that is unreadable or
malformed is refused with ``TableBuildRunFatal`` naming the file.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from comparison_support.config.constants import (
    ALL_ARM_NAME_KEYS,
    ARMS_FILE_NAME,
    ARMS_LIST_KEY,
    BASELINE_ARM_NAME,
    BASELINE_TOO_WEAK_KEY,
    LADDER_ARM_NAME_PATTERN,
    LADDER_FILE_NAME,
    LADDER_STEP_KEY,
    LEGACY_STEP_LABEL,
    POOLED_PASS_FRACTION_MINIMUM_KEY,
    REFERENCE_ARM_KEY,
    REFERENCE_CYCLE_SEPARATOR,
    TASK_PASS_FRACTION_MINIMUM_KEY,
)
from token_table_support.config.constants import IDENTIFIER_PATTERN, IDENTIFIER_RULE
from token_table_support.records import TableBuildRunFatal, read_utf8_text
from token_table_support.strict_json import decode_strict_json


@dataclass(frozen=True)
class ArmStep:
    base_arm: str
    ladder_step: int | None

    @property
    def is_baseline(self) -> bool:
        return self.base_arm == BASELINE_ARM_NAME


@dataclass(frozen=True)
class BaselineTooWeakThresholds:
    pooled_pass_fraction_minimum: Fraction
    task_pass_fraction_minimum: Fraction


def step_label(ladder_step: int | None) -> str:
    """Return ``step <k>`` for a ladder step, or ``legacy`` for an arm outside the ladder."""
    return LEGACY_STEP_LABEL if ladder_step is None else f"step {ladder_step}"


def _read_json_file(root: Path, file_name: str) -> object:
    file_text = read_utf8_text(root / file_name, file_name)
    try:
        return decode_strict_json(file_text)
    except ValueError as error:
        raise TableBuildRunFatal(f"{file_name}: malformed JSON ({error})") from error


def _arm_key(all_entry_fields: Mapping[str, object], location: str) -> tuple[str, str]:
    all_names = []
    for each_key in ALL_ARM_NAME_KEYS:
        name = all_entry_fields.get(each_key)
        if not isinstance(name, str) or not IDENTIFIER_PATTERN.fullmatch(name):
            raise TableBuildRunFatal(
                f"{location}: {each_key} must match {IDENTIFIER_RULE}, got {name!r}"
            )
        all_names.append(name)
    return all_names[0], all_names[1]


def _ladder_step(all_entry_fields: Mapping[str, object], location: str) -> int:
    ladder_step = all_entry_fields[LADDER_STEP_KEY]
    if (
        isinstance(ladder_step, bool)
        or not isinstance(ladder_step, int)
        or ladder_step < 1
    ):
        raise TableBuildRunFatal(
            f"{location}: {LADDER_STEP_KEY} must be a positive integer, got {ladder_step!r}"
        )
    return ladder_step


def _arm_entries(root: Path) -> list[tuple[str, dict[str, object]]]:
    if not (root / ARMS_FILE_NAME).is_file():
        return []
    arms_document = _read_json_file(root, ARMS_FILE_NAME)
    all_entries = (
        arms_document.get(ARMS_LIST_KEY) if isinstance(arms_document, dict) else None
    )
    if not isinstance(all_entries, list):
        raise TableBuildRunFatal(
            f"{ARMS_FILE_NAME}: must be an object whose {ARMS_LIST_KEY!r} is a list"
        )
    all_located: list[tuple[str, dict[str, object]]] = []
    for each_index, each_entry in enumerate(all_entries):
        location = f"{ARMS_FILE_NAME}: {ARMS_LIST_KEY}[{each_index}]"
        if not isinstance(each_entry, dict):
            raise TableBuildRunFatal(f"{location}: must be an object")
        all_located.append((location, each_entry))
    return all_located


def load_defined_arms(root: Path) -> set[tuple[str, str]]:
    """Read the ``(harness, arm)`` of every entry of ``arms.json``.

    Args:
        root: Eval root that may hold ``arms.json``.

    Returns:
        Every defined arm, with or without ``ladder_step``; empty when the file is missing.

    Raises:
        TableBuildRunFatal: The file is unreadable or malformed, or an entry's
            harness or arm is not an identifier.
    """
    return {_arm_key(each_entry, each_location) for each_location, each_entry in _arm_entries(root)}


def load_ladder_steps(root: Path) -> dict[tuple[str, str], int]:
    """Read the ladder step of every arm ``arms.json`` gives one.

    Args:
        root: Eval root that may hold ``arms.json``.

    Returns:
        ``(harness, arm)`` to ladder step, for each entry carrying
        ``ladder_step``; empty when the file is missing.

    Raises:
        TableBuildRunFatal: The file is unreadable or malformed, an entry's
            step is not a positive integer, or one arm is listed twice with a step.
    """
    step_by_arm: dict[tuple[str, str], int] = {}
    for each_location, each_entry in _arm_entries(root):
        if LADDER_STEP_KEY not in each_entry:
            continue
        arm_key = _arm_key(each_entry, each_location)
        ladder_step = _ladder_step(each_entry, each_location)
        if arm_key in step_by_arm:
            raise TableBuildRunFatal(
                f"{each_location}: harness {arm_key[0]!r} arm {arm_key[1]!r} is listed twice"
            )
        step_by_arm[arm_key] = ladder_step
    return step_by_arm


def load_reference_arms(root: Path) -> dict[tuple[str, str], str]:
    """Read the pre-registered reference arm each ``arms.json`` entry names.

    An arm that stacks a change on another treatment names that treatment as
    ``reference_arm``, so its increment over the treatment gets its own
    comparison with the reference in the baseline role.

    Args:
        root: Eval root that may hold ``arms.json``.

    Returns:
        ``(harness, arm)`` to its reference arm name, for each entry carrying
        ``reference_arm``; empty when the file is missing or no entry carries it.

    Raises:
        TableBuildRunFatal: The file is unreadable or malformed, a reference is
            not an identifier, an entry names its own arm or a baseline arm, or
            a baseline arm declares a reference, an arm declares two references,
            or the references form a cycle.
    """
    step_by_arm = load_ladder_steps(root)
    reference_by_arm: dict[tuple[str, str], str] = {}
    for each_location, each_entry in _arm_entries(root):
        if REFERENCE_ARM_KEY not in each_entry:
            continue
        arm_key = _arm_key(each_entry, each_location)
        reference_arm = each_entry[REFERENCE_ARM_KEY]
        if not isinstance(reference_arm, str) or not IDENTIFIER_PATTERN.fullmatch(reference_arm):
            raise TableBuildRunFatal(
                f"{each_location}: {REFERENCE_ARM_KEY} must match {IDENTIFIER_RULE}, got {reference_arm!r}"
            )
        if reference_arm == arm_key[1]:
            raise TableBuildRunFatal(f"{each_location}: {REFERENCE_ARM_KEY} {reference_arm!r} names its own arm")
        if arm_step(arm_key[0], arm_key[1], step_by_arm).is_baseline:
            raise TableBuildRunFatal(
                f"{each_location}: baseline arm {arm_key[1]!r} declares a {REFERENCE_ARM_KEY};"
                f" only a treatment arm names a reference"
            )
        if arm_step(arm_key[0], reference_arm, step_by_arm).is_baseline:
            raise TableBuildRunFatal(
                f"{each_location}: {REFERENCE_ARM_KEY} {reference_arm!r} names a baseline arm;"
                f" the pair against the step's baseline already compares it"
            )
        if arm_key in reference_by_arm:
            raise TableBuildRunFatal(
                f"{each_location}: harness {arm_key[0]!r} arm {arm_key[1]!r} declares a {REFERENCE_ARM_KEY} twice"
            )
        reference_by_arm[arm_key] = reference_arm
    _require_no_reference_cycle(reference_by_arm)
    return reference_by_arm


def _require_no_reference_cycle(reference_by_arm: Mapping[tuple[str, str], str]) -> None:
    for each_harness, each_arm in sorted(reference_by_arm):
        all_visited = [each_arm]
        reference_arm = reference_by_arm.get((each_harness, each_arm))
        while reference_arm is not None:
            if reference_arm in all_visited:
                raise TableBuildRunFatal(
                    f"{ARMS_FILE_NAME}: harness {each_harness!r} {REFERENCE_ARM_KEY} entries form a cycle:"
                    f" {REFERENCE_CYCLE_SEPARATOR.join([*all_visited, reference_arm])}"
                )
            all_visited.append(reference_arm)
            reference_arm = reference_by_arm.get((each_harness, reference_arm))


def arm_step(
    harness: str, arm: str, step_by_arm: Mapping[tuple[str, str], int]
) -> ArmStep:
    """Return the arm's base name and ladder step.

    Args:
        harness: The harness name.
        arm: The arm name as ``trials.jsonl`` spells it.
        step_by_arm: Output of ``load_ladder_steps``.

    Returns:
        The step from ``arms.json`` when it lists one, else from the ``-s<k>``
        name suffix, else a legacy step of None; the base arm drops the suffix.

    Raises:
        TableBuildRunFatal: ``arms.json`` and the name suffix name two steps.
    """
    name_match = LADDER_ARM_NAME_PATTERN.fullmatch(arm)
    name_step = int(name_match["ladder_step"]) if name_match else None
    defined_step = step_by_arm.get((harness, arm))
    if defined_step is not None and name_step is not None and defined_step != name_step:
        raise TableBuildRunFatal(
            f"{ARMS_FILE_NAME}: harness {harness!r} arm {arm!r} has {LADDER_STEP_KEY} {defined_step}"
            f" while its name ends in step {name_step}"
        )
    ladder_step = defined_step if defined_step is not None else name_step
    base_arm = name_match["base_arm"] if name_match else arm
    return ArmStep(base_arm=base_arm, ladder_step=ladder_step)


def _fraction_threshold(all_thresholds: Mapping[str, object], key: str) -> Fraction:
    location = f"{LADDER_FILE_NAME}: {BASELINE_TOO_WEAK_KEY}.{key}"
    if key not in all_thresholds:
        raise TableBuildRunFatal(f"{location}: is missing")
    threshold = all_thresholds[key]
    refusal_text = f'{location}: must be a number or a fraction string such as "4/5", got {threshold!r}'
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float, str)):
        raise TableBuildRunFatal(refusal_text)
    try:
        exact = Fraction(str(threshold))
    except (ValueError, ZeroDivisionError) as error:
        raise TableBuildRunFatal(refusal_text) from error
    if not 0 <= exact <= 1:
        raise TableBuildRunFatal(f"{location}: must lie from 0 to 1, got {threshold!r}")
    return exact


def load_baseline_too_weak_thresholds(root: Path) -> BaselineTooWeakThresholds:
    """Read the pre-registered thresholds below which a step's baseline cannot test non-inferiority.

    Args:
        root: Eval root holding ``ladder.json``.

    Returns:
        The pooled and per-task minimum pass fractions, exact.

    Raises:
        TableBuildRunFatal: The file is missing, unreadable or malformed, or a
            threshold is absent, not a number or fraction, or outside 0 to 1.
    """
    if not (root / LADDER_FILE_NAME).is_file():
        raise TableBuildRunFatal(
            f"{LADDER_FILE_NAME}: is missing; a ladder-step comparison needs its pre-registered thresholds"
        )
    ladder_document = _read_json_file(root, LADDER_FILE_NAME)
    all_thresholds = (
        ladder_document.get(BASELINE_TOO_WEAK_KEY)
        if isinstance(ladder_document, dict)
        else None
    )
    if not isinstance(all_thresholds, dict):
        raise TableBuildRunFatal(
            f"{LADDER_FILE_NAME}: must be an object whose {BASELINE_TOO_WEAK_KEY!r} is an object"
        )
    return BaselineTooWeakThresholds(
        pooled_pass_fraction_minimum=_fraction_threshold(
            all_thresholds, POOLED_PASS_FRACTION_MINIMUM_KEY
        ),
        task_pass_fraction_minimum=_fraction_threshold(
            all_thresholds, TASK_PASS_FRACTION_MINIMUM_KEY
        ),
    )


def baseline_arm_of(
    harness: str,
    arm: str,
    all_arm_names: set[str],
    step_by_arm: Mapping[tuple[str, str], int],
) -> str | None:
    """Return the baseline arm a treatment arm pairs with: the baseline of its own ladder step.

    Args:
        harness: The harness both arms ran on.
        arm: The treatment arm name.
        all_arm_names: Every arm of the harness that has trials.
        step_by_arm: Output of ``load_ladder_steps``.

    Returns:
        The one arm of the same harness and step whose base name is
        ``baseline``, or None when the arm is itself a baseline or its step
        has no baseline with trials.

    Raises:
        TableBuildRunFatal: ``arm_step`` refuses an arm, or a step holds two baselines.
    """
    treatment_step = arm_step(harness, arm, step_by_arm)
    if treatment_step.is_baseline:
        return None
    all_baselines = sorted(
        each_name
        for each_name in all_arm_names
        if arm_step(harness, each_name, step_by_arm)
        == ArmStep(BASELINE_ARM_NAME, treatment_step.ladder_step)
    )
    if len(all_baselines) > 1:
        raise TableBuildRunFatal(
            f"harness {harness!r} {step_label(treatment_step.ladder_step)} has two baseline arms: {all_baselines}"
        )
    return all_baselines[0] if all_baselines else None
