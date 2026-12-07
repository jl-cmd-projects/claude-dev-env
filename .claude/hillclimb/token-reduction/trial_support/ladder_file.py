"""Read and check ``ladder.json``, the model ladder's steps and pass floors.

::

    {"baseline_too_weak": {"pooled_pass_fraction_minimum": "4/5", "task_pass_fraction_minimum": "3/5"},
     "steps": {"claude-code": [
         {"ladder_step": 1, "model": "claude-sonnet-5-5", "reasoning_effort": "medium"},
         {"ladder_step": 2, "model": "claude-opus-5-5", "reasoning_effort": "medium"},
         {"ladder_step": 3, "model": "claude-fable-5-2", "reasoning_effort": "high"}]}}

``steps`` lists each harness's steps in climbing order, so a harness whose
model names differ, such as a hosted picker, keeps its own list. The file is
refused when ``baseline_too_weak`` or ``steps`` is missing, when a key other
than those and an optional ``step_up_verdicts`` list of names appears, when a
harness's steps are not ``1, 2, ...`` in list order, when a step lacks
``model`` or ``reasoning_effort`` or holds another key, or when a floor is
not a fraction ``N/D`` or a number from 0 to 1.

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
    ALL_LADDER_MODEL_KEYS,
    ALL_LADDER_STEP_KEYS,
    ALL_OPTIONAL_LADDER_KEYS,
    ALL_REQUIRED_LADDER_KEYS,
    BASELINE_TOO_WEAK_KEY,
    FIRST_LADDER_STEP,
    FRACTION_PATTERN,
    LADDER_FILE_NAME,
    LADDER_STEP_KEY,
    LADDER_STEPS_KEY,
    STEP_UP_VERDICTS_KEY,
)


class LadderFileRunFatal(ValueError):
    """``ladder.json`` is unusable, or names no entry a caller needs, so the run stops."""


def _require_keys(candidate: object, all_keys: frozenset[str], location: str) -> dict[str, object]:
    if not isinstance(candidate, dict) or set(candidate) != all_keys:
        raise LadderFileRunFatal(f"{LADDER_FILE_NAME}: {location} must be an object with keys {sorted(all_keys)}")
    return candidate


def _require_floor(candidate: object, location: str) -> None:
    if isinstance(candidate, str) and FRACTION_PATTERN.fullmatch(candidate) and Fraction(candidate) <= 1:
        return
    if not isinstance(candidate, bool) and isinstance(candidate, (int, float)) and 0 <= candidate <= 1:
        return
    raise LadderFileRunFatal(
        f"{LADDER_FILE_NAME}: {location} must be a fraction N/D or a number from 0 to 1, got {candidate!r}"
    )


def _require_step(candidate: object, location: str, expected_step: int) -> None:
    step_fields = _require_keys(candidate, ALL_LADDER_STEP_KEYS, location)
    ladder_step = step_fields[LADDER_STEP_KEY]
    if isinstance(ladder_step, bool) or ladder_step != expected_step:
        raise LadderFileRunFatal(f"{LADDER_FILE_NAME}: {location} must have {LADDER_STEP_KEY} {expected_step}")
    if not all(isinstance(step_fields[each_key], str) and step_fields[each_key] for each_key in ALL_LADDER_MODEL_KEYS):
        raise LadderFileRunFatal(f"{LADDER_FILE_NAME}: {location} needs text model and reasoning_effort values")


def _require_harness_steps(harness: str, all_steps: object) -> None:
    location = f"{LADDER_STEPS_KEY}.{harness}"
    if not isinstance(all_steps, list) or not all_steps:
        raise LadderFileRunFatal(f"{LADDER_FILE_NAME}: {location} must be a nonempty list")
    for each_offset, each_step in enumerate(all_steps):
        _require_step(each_step, f"{location}[{each_offset}]", FIRST_LADDER_STEP + each_offset)


def _framing_refusal() -> LadderFileRunFatal:
    return LadderFileRunFatal(
        f"{LADDER_FILE_NAME}: must be an object with keys {sorted(ALL_REQUIRED_LADDER_KEYS)}"
        f" and optional {sorted(ALL_OPTIONAL_LADDER_KEYS)}"
    )


def _require_ladder(document: object) -> dict[str, object]:
    if not isinstance(document, dict):
        raise _framing_refusal()
    all_document_keys = set(document)
    if not ALL_REQUIRED_LADDER_KEYS <= all_document_keys <= ALL_REQUIRED_LADDER_KEYS | ALL_OPTIONAL_LADDER_KEYS:
        raise _framing_refusal()
    steps_by_harness = document[LADDER_STEPS_KEY]
    if not isinstance(steps_by_harness, dict) or not steps_by_harness:
        raise LadderFileRunFatal(f"{LADDER_FILE_NAME}: {LADDER_STEPS_KEY} must be a nonempty object keyed by harness")
    for each_harness, each_steps in steps_by_harness.items():
        _require_harness_steps(each_harness, each_steps)
    floor_fields = _require_keys(document[BASELINE_TOO_WEAK_KEY], ALL_BASELINE_TOO_WEAK_KEYS, BASELINE_TOO_WEAK_KEY)
    for each_key in sorted(floor_fields):
        _require_floor(floor_fields[each_key], f"{BASELINE_TOO_WEAK_KEY}.{each_key}")
    all_verdicts = document.get(STEP_UP_VERDICTS_KEY)
    is_verdict_list = isinstance(all_verdicts, list) and all_verdicts and all(isinstance(each, str) and each for each in all_verdicts)
    if STEP_UP_VERDICTS_KEY in document and not is_verdict_list:
        raise LadderFileRunFatal(f"{LADDER_FILE_NAME}: {STEP_UP_VERDICTS_KEY} must be a nonempty list of names")
    return document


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
        raise LadderFileRunFatal(f"{LADDER_FILE_NAME}: cannot be read as JSON ({error})") from error
    return _require_ladder(document)


def ladder_step_entry(all_ladder_fields: dict[str, object] | None, ladder_step: int, harness: str) -> dict[str, object]:
    """Return the step entry ``ladder.json`` lists for one harness and step.

    Args:
        all_ladder_fields: ``load_ladder_document``'s result.
        ladder_step: The step, from 1.
        harness: The harness name.

    Returns:
        The ``{"ladder_step": ..., "model": ..., "reasoning_effort": ...}`` entry.

    Raises:
        LadderFileRunFatal: There is no ladder, no list for the harness, or no such step.
    """
    if all_ladder_fields is None:
        raise LadderFileRunFatal(f"ladder step {ladder_step} needs {LADDER_FILE_NAME}, and the eval root has none")
    steps_by_harness = all_ladder_fields[LADDER_STEPS_KEY]
    all_steps = steps_by_harness.get(harness) if isinstance(steps_by_harness, dict) else None
    if not isinstance(all_steps, list) or not FIRST_LADDER_STEP <= ladder_step <= len(all_steps):
        raise LadderFileRunFatal(f"{LADDER_FILE_NAME} lists no step {ladder_step} for harness {harness!r}")
    step_entry = all_steps[ladder_step - FIRST_LADDER_STEP]
    if not isinstance(step_entry, dict):
        raise LadderFileRunFatal(f"{LADDER_FILE_NAME}: step {ladder_step} of {harness!r} is not an object")
    return step_entry
