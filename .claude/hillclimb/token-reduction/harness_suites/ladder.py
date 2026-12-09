"""Read a suite's model ladder: the models and efforts it climbs, cheapest first.

::

    "ladder": [{"ladder_step": 1, "model": "gpt-6.2-sol", "reasoning_effort": "medium"},
               {"ladder_step": 2, "model": "gpt-6.2-sol", "reasoning_effort": "high"}]

A run names one step, and every arm of that run uses the step's model and
effort, so a compared pair always shares one model and one effort. A harness
steps up only when a step fails: the treatment is inferior, or the step's
baseline passes too few trials to test that. The steps are numbered 1, 2, ...
in order, and no two steps name the same model and effort.
"""

from __future__ import annotations

from dataclasses import dataclass

from harness_suites.config.constants import (
    ALL_LADDER_STEP_KEYS,
    FIRST_LADDER_STEP,
    MODEL_EFFORT_SEPARATOR,
)
from harness_suites.fields import (
    SuiteRunFatal,
    identifier,
    positive_count,
    require_keys,
)


@dataclass(frozen=True)
class LadderStep:
    ladder_step: int
    model: str
    reasoning_effort: str


def _parse_step(
    all_fields: object,
    location: str,
    all_offered_efforts: frozenset[str],
    is_effort_in_model_name: bool,
) -> LadderStep:
    all_step_fields = require_keys(all_fields, ALL_LADDER_STEP_KEYS, location)
    step_number = positive_count(all_step_fields["ladder_step"], f"{location}.ladder_step", FIRST_LADDER_STEP)
    model = identifier(all_step_fields["model"], f"{location}.model")
    reasoning_effort = identifier(all_step_fields["reasoning_effort"], f"{location}.reasoning_effort")
    if reasoning_effort not in all_offered_efforts:
        raise SuiteRunFatal(
            f"{location}.reasoning_effort: the harness offers {sorted(all_offered_efforts)}, got {reasoning_effort!r}"
        )
    if is_effort_in_model_name and not model.endswith(MODEL_EFFORT_SEPARATOR + reasoning_effort):
        raise SuiteRunFatal(
            f"{location}.model: this harness's model name carries its effort, so it must end with -{reasoning_effort}"
        )
    return LadderStep(step_number, model, reasoning_effort)


def parse_ladder(
    all_entries: object,
    location: str,
    all_offered_efforts: frozenset[str],
    is_effort_in_model_name: bool,
) -> tuple[LadderStep, ...]:
    """Validate a suite's ladder.

    Args:
        all_entries: The decoded ``ladder`` list.
        location: Where it sits, for failure messages.
        all_offered_efforts: The efforts the harness offers.
        is_effort_in_model_name: The harness names a model with its effort as a
            suffix, as Antigravity's ``claude-opus-5-5-high`` does.

    Returns:
        The steps in order.

    Raises:
        SuiteRunFatal: The ladder is empty, a step breaks its schema, the steps
            are not numbered 1, 2, ... in order, or two steps repeat a model and effort.
    """
    if not isinstance(all_entries, list) or not all_entries:
        raise SuiteRunFatal(f"{location}: must be a nonempty list of steps")
    all_steps = tuple(
        _parse_step(each_entry, f"{location}[{each_index}]", all_offered_efforts, is_effort_in_model_name)
        for each_index, each_entry in enumerate(all_entries)
    )
    all_step_numbers = [each_step.ladder_step for each_step in all_steps]
    if all_step_numbers != list(range(FIRST_LADDER_STEP, FIRST_LADDER_STEP + len(all_steps))):
        raise SuiteRunFatal(f"{location}: steps must be numbered {FIRST_LADDER_STEP}, 2, ... in order")
    all_settings = {(each_step.model, each_step.reasoning_effort) for each_step in all_steps}
    if len(all_settings) != len(all_steps):
        raise SuiteRunFatal(f"{location}: two steps name the same model and effort")
    return all_steps


def select_step(all_steps: tuple[LadderStep, ...], ladder_step: int, location: str) -> LadderStep:
    """Return the step a run names.

    Args:
        all_steps: The suite's ladder.
        ladder_step: The step number the run names.
        location: Where the ladder sits, for the failure message.

    Returns:
        The step.

    Raises:
        SuiteRunFatal: The ladder has no step with that number.
    """
    for each_step in all_steps:
        if each_step.ladder_step == ladder_step:
            return each_step
    raise SuiteRunFatal(f"{location}: the ladder has no step {ladder_step!r}")
