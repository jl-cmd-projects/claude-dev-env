"""Read and check ``ladder.json``, the model ladder's steps and pass floors.

::

    {"steps": [{"ladder_step": 1,
                "by_harness": {"claude-code": {"model": "claude-sonnet-5-5", "reasoning_effort": "medium"}}},
               {"ladder_step": 2, ...}, {"ladder_step": 3, ...}],
     "baseline_too_weak": {"pooled_pass_fraction_minimum": "4/5", "task_pass_fraction_minimum": "3/5"},
     "step_up_verdicts": ["inferior-success", "baseline-too-weak"]}

The file is refused when a key is unknown or missing, when the steps are not
``1, 2, ...`` in list order, when a harness entry lacks ``model`` or
``reasoning_effort``, when a floor is not a fraction ``N/D`` or a number from
0 to 1, or when ``step_up_verdicts`` is not a nonempty list of names.

This module imports nothing from ``trial_support.definitions``, so
``definitions.load_arms`` can check each ladder arm against it.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from token_table_support.config.constants import TEXT_ENCODING
from token_table_support.strict_json import decode_strict_json
from trial_support.config.ladder_constants import (
    ALL_BASELINE_TOO_WEAK_KEYS,
    ALL_LADDER_KEYS,
    ALL_LADDER_MODEL_KEYS,
    ALL_LADDER_STEP_KEYS,
    BASELINE_TOO_WEAK_KEY,
    FIRST_LADDER_STEP,
    FRACTION_PATTERN,
    LADDER_BY_HARNESS_KEY,
    LADDER_FILE_NAME,
    LADDER_STEP_KEY,
    LADDER_STEPS_KEY,
    STEP_UP_VERDICTS_KEY,
)


class LadderFileRunFatal(ValueError):
    """``ladder.json`` is unusable, or names no entry a caller needs."""


def _require_keys(
    candidate: object, all_keys: frozenset[str], location: str
) -> dict[str, object]:
    if not isinstance(candidate, dict) or set(candidate) != all_keys:
        raise LadderFileRunFatal(
            f"{LADDER_FILE_NAME}: {location} must be an object with keys {sorted(all_keys)}"
        )
    return candidate


def _require_floor(candidate: object, location: str) -> None:
    if (
        isinstance(candidate, str)
        and FRACTION_PATTERN.fullmatch(candidate)
        and Fraction(candidate) <= 1
    ):
        return
    if (
        not isinstance(candidate, bool)
        and isinstance(candidate, (int, float))
        and 0 <= candidate <= 1
    ):
        return
    raise LadderFileRunFatal(
        f"{LADDER_FILE_NAME}: {location} must be a fraction N/D or a number from 0 to 1, got {candidate!r}"
    )


def _require_step(candidate: object, expected_step: int) -> None:
    location = f"{LADDER_STEPS_KEY}[{expected_step - FIRST_LADDER_STEP}]"
    step_fields = _require_keys(candidate, ALL_LADDER_STEP_KEYS, location)
    if step_fields[LADDER_STEP_KEY] != expected_step or isinstance(
        step_fields[LADDER_STEP_KEY], bool
    ):
        raise LadderFileRunFatal(
            f"{LADDER_FILE_NAME}: {location} must have {LADDER_STEP_KEY} {expected_step}"
        )
    model_by_harness = step_fields[LADDER_BY_HARNESS_KEY]
    if not isinstance(model_by_harness, dict) or not model_by_harness:
        raise LadderFileRunFatal(
            f"{LADDER_FILE_NAME}: {location}.{LADDER_BY_HARNESS_KEY} must be a nonempty object"
        )
    for each_harness, each_entry in model_by_harness.items():
        each_fields = _require_keys(
            each_entry,
            ALL_LADDER_MODEL_KEYS,
            f"{location}.{LADDER_BY_HARNESS_KEY}.{each_harness}",
        )
        if not all(
            isinstance(each_fields[each_key], str) and each_fields[each_key]
            for each_key in ALL_LADDER_MODEL_KEYS
        ):
            raise LadderFileRunFatal(
                f"{LADDER_FILE_NAME}: {location}.{LADDER_BY_HARNESS_KEY}.{each_harness} needs text values"
            )


def _require_ladder(document: object) -> dict[str, object]:
    ladder_fields = _require_keys(document, ALL_LADDER_KEYS, "the file")
    all_steps = ladder_fields[LADDER_STEPS_KEY]
    if not isinstance(all_steps, list) or not all_steps:
        raise LadderFileRunFatal(
            f"{LADDER_FILE_NAME}: {LADDER_STEPS_KEY} must be a nonempty list"
        )
    for each_offset, each_step in enumerate(all_steps):
        _require_step(each_step, FIRST_LADDER_STEP + each_offset)
    floor_fields = _require_keys(
        ladder_fields[BASELINE_TOO_WEAK_KEY],
        ALL_BASELINE_TOO_WEAK_KEYS,
        BASELINE_TOO_WEAK_KEY,
    )
    for each_key in sorted(floor_fields):
        _require_floor(floor_fields[each_key], f"{BASELINE_TOO_WEAK_KEY}.{each_key}")
    all_verdicts = ladder_fields[STEP_UP_VERDICTS_KEY]
    if (
        not isinstance(all_verdicts, list)
        or not all_verdicts
        or not all(isinstance(each, str) and each for each in all_verdicts)
    ):
        raise LadderFileRunFatal(
            f"{LADDER_FILE_NAME}: {STEP_UP_VERDICTS_KEY} must be a nonempty list of names"
        )
    return ladder_fields


def load_ladder_document(eval_root: Path) -> dict[str, object] | None:
    """Read and check ``ladder.json``.

    Args:
        eval_root: The eval root.

    Returns:
        The decoded ladder, or None when the file is missing.

    Raises:
        LadderFileRunFatal: The file is not UTF-8 JSON or breaks a rule in the module docstring.
        OSError: The file exists and cannot be read.
    """
    ladder_path = eval_root / LADDER_FILE_NAME
    if not ladder_path.is_file():
        return None
    try:
        document = decode_strict_json(ladder_path.read_bytes().decode(TEXT_ENCODING))
    except (UnicodeDecodeError, ValueError) as error:
        raise LadderFileRunFatal(
            f"{LADDER_FILE_NAME}: cannot be read as JSON ({error})"
        ) from error
    return _require_ladder(document)


def ladder_step_entry(all_ladder_fields: dict[str, object] | None, ladder_step: int, harness: str) -> dict[str, object]:
    """Return the model and effort entry ``ladder.json`` names for one step and harness.

    Args:
        all_ladder_fields: ``load_ladder_document``'s result.
        ladder_step: The step, from 1.
        harness: The harness name.

    Returns:
        The ``{"model": ..., "reasoning_effort": ...}`` entry.

    Raises:
        LadderFileRunFatal: There is no ladder, no such step, or no entry for the harness.
    """
    if all_ladder_fields is None:
        raise LadderFileRunFatal(f"ladder step {ladder_step} needs {LADDER_FILE_NAME}, and the eval root has none")
    all_steps = all_ladder_fields[LADDER_STEPS_KEY]
    if not isinstance(all_steps, list) or ladder_step > len(all_steps):
        raise LadderFileRunFatal(f"{LADDER_FILE_NAME} lists no step {ladder_step}")
    step_fields = all_steps[ladder_step - FIRST_LADDER_STEP]
    model_by_harness = step_fields.get(LADDER_BY_HARNESS_KEY) if isinstance(step_fields, dict) else None
    harness_entry = model_by_harness.get(harness) if isinstance(model_by_harness, dict) else None
    if not isinstance(harness_entry, dict):
        raise LadderFileRunFatal(f"{LADDER_FILE_NAME}: step {ladder_step} names no model for harness {harness!r}")
    return harness_entry
