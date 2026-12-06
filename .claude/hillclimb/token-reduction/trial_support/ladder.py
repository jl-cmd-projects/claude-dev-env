"""Read ``ladder.json`` and refuse a run whose arms are not one step of the model ladder.

``ladder.json`` lists the model steps in climbing order. Each step names a
model and an effort per harness. ``baseline_too_weak`` holds the two
pass-fraction floors that ``compare_arms.py`` reads::

    {"steps": [{"ladder_step": 1,
                "by_harness": {"claude-code": {"model": "claude-sonnet-5-5", "reasoning_effort": "medium"}}},
               {"ladder_step": 2, ...}, {"ladder_step": 3, ...}],
     "baseline_too_weak": {"pooled_pass_fraction_minimum": "4/5", "task_pass_fraction_minimum": "3/5"},
     "step_up_verdicts": ["inferior-success", "baseline-too-weak"]}

The file is refused when a key is unknown or missing, when the steps are not
``1, 2, ...`` in list order, when a harness entry lacks ``model`` or
``reasoning_effort``, when a floor is not a fraction ``N/D`` or a number from
0 to 1, or when ``step_up_verdicts`` is not a nonempty list of names.

``require_one_step`` checks the arms of one run::

    no named arm has a ladder_step       --ladder-step must be absent
    the arms name one step K             --ladder-step must be K, ladder.json must list K for the
                                         arms' harness, and each arm's model and reasoning_effort
                                         must equal that entry
    the arms name two steps, or mix      refused
    step arms with other arms

Every refusal is ``TrialRunFatal``, runner exit 2.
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
    LADDER_EFFORT_KEY,
    LADDER_FILE_NAME,
    LADDER_MODEL_KEY,
    LADDER_STEP_KEY,
    LADDER_STEPS_KEY,
    STEP_UP_VERDICTS_KEY,
)
from trial_support.definitions import Arm, TrialRunFatal


def _require_keys(
    candidate: object, all_keys: frozenset[str], location: str
) -> dict[str, object]:
    if not isinstance(candidate, dict) or set(candidate) != all_keys:
        raise TrialRunFatal(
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
    raise TrialRunFatal(
        f"{LADDER_FILE_NAME}: {location} must be a fraction N/D or a number from 0 to 1, got {candidate!r}"
    )


def _require_step(candidate: object, expected_step: int) -> None:
    location = f"{LADDER_STEPS_KEY}[{expected_step - FIRST_LADDER_STEP}]"
    step_fields = _require_keys(candidate, ALL_LADDER_STEP_KEYS, location)
    if step_fields[LADDER_STEP_KEY] != expected_step or isinstance(
        step_fields[LADDER_STEP_KEY], bool
    ):
        raise TrialRunFatal(
            f"{LADDER_FILE_NAME}: {location} must have {LADDER_STEP_KEY} {expected_step}"
        )
    model_by_harness = step_fields[LADDER_BY_HARNESS_KEY]
    if not isinstance(model_by_harness, dict) or not model_by_harness:
        raise TrialRunFatal(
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
            raise TrialRunFatal(
                f"{LADDER_FILE_NAME}: {location}.{LADDER_BY_HARNESS_KEY}.{each_harness} needs text values"
            )


def _require_ladder(document: object) -> dict[str, object]:
    ladder_fields = _require_keys(document, ALL_LADDER_KEYS, "the file")
    all_steps = ladder_fields[LADDER_STEPS_KEY]
    if not isinstance(all_steps, list) or not all_steps:
        raise TrialRunFatal(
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
        raise TrialRunFatal(
            f"{LADDER_FILE_NAME}: {STEP_UP_VERDICTS_KEY} must be a nonempty list of names"
        )
    return ladder_fields


def load_ladder(eval_root: Path) -> dict[str, object] | None:
    """Read and check ``ladder.json``.

    Args:
        eval_root: The eval root.

    Returns:
        The decoded ladder, or None when the file is missing.

    Raises:
        TrialRunFatal: The file is not UTF-8 JSON or breaks a rule in the module docstring.
        OSError: The file exists and cannot be read.
    """
    ladder_path = eval_root / LADDER_FILE_NAME
    if not ladder_path.is_file():
        return None
    try:
        document = decode_strict_json(ladder_path.read_bytes().decode(TEXT_ENCODING))
    except (UnicodeDecodeError, ValueError) as error:
        raise TrialRunFatal(
            f"{LADDER_FILE_NAME}: cannot be read as JSON ({error})"
        ) from error
    return _require_ladder(document)


def _step_entry(all_ladder_fields: dict[str, object] | None, ladder_step: int, harness: str) -> dict[str, object]:
    if all_ladder_fields is None:
        raise TrialRunFatal(f"ladder step {ladder_step} needs {LADDER_FILE_NAME}, and the eval root has none")
    all_steps = all_ladder_fields[LADDER_STEPS_KEY]
    if not isinstance(all_steps, list) or ladder_step > len(all_steps):
        raise TrialRunFatal(f"{LADDER_FILE_NAME} lists no step {ladder_step}")
    step_fields = all_steps[ladder_step - FIRST_LADDER_STEP]
    model_by_harness = step_fields.get(LADDER_BY_HARNESS_KEY) if isinstance(step_fields, dict) else None
    harness_entry = model_by_harness.get(harness) if isinstance(model_by_harness, dict) else None
    if not isinstance(harness_entry, dict):
        raise TrialRunFatal(f"{LADDER_FILE_NAME}: step {ladder_step} names no model for harness {harness!r}")
    return harness_entry


def _arms_step(all_arms: list[Arm], ladder_step: int | None) -> int | None:
    all_steps = {each_arm.ladder_step for each_arm in all_arms}
    if len(all_steps) > 1:
        raise TrialRunFatal(
            f"the arms mix ladder steps {sorted(str(each) for each in all_steps)}; run one step's arms at a time"
        )
    (arms_step,) = all_steps
    if arms_step != ladder_step:
        raise TrialRunFatal(
            f"--ladder-step is {ladder_step!r}, and the named arms are ladder step {arms_step!r}"
        )
    return arms_step


def require_one_step(
    eval_root: Path, all_arms: list[Arm], ladder_step: int | None
) -> str | None:
    """Refuse a run whose arms are not exactly the ladder step ``ladder_step`` names.

    Args:
        eval_root: The eval root holding ``ladder.json``.
        all_arms: The arms of the run.
        ladder_step: The run's ``--ladder-step``, or None.

    Returns:
        A status line naming the step, its model and its effort, or None for
        a run of arms outside the ladder.

    Raises:
        TrialRunFatal: A rule in the module docstring is broken.
        OSError: ``ladder.json`` exists and cannot be read.
    """
    arms_step = _arms_step(all_arms, ladder_step)
    if arms_step is None:
        return None
    all_ladder_fields = load_ladder(eval_root)
    for each_arm in all_arms:
        entry = _step_entry(all_ladder_fields, arms_step, each_arm.harness)
        if (each_arm.model, each_arm.reasoning_effort) != (
            entry[LADDER_MODEL_KEY],
            entry[LADDER_EFFORT_KEY],
        ):
            raise TrialRunFatal(
                f"arm {each_arm.arm} runs {each_arm.model} at {each_arm.reasoning_effort}; {LADDER_FILE_NAME} step"
                f" {arms_step} names {entry[LADDER_MODEL_KEY]} at {entry[LADDER_EFFORT_KEY]}"
            )
    first_arm = all_arms[0]
    return f"step {arms_step}, model {first_arm.model}, effort {first_arm.reasoning_effort}"
