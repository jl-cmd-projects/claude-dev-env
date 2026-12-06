"""Refuse a run whose arms are not one step of the model ladder.

``trial_support.ladder_file`` reads ``ladder.json``. ``definitions.load_arms``
already refuses a ladder arm whose model or effort differs from the ladder's
plan for its step and harness. ``require_one_step`` checks the arms of one run::

    no named arm has a ladder_step       --ladder-step must be absent
    the arms name one step K             --ladder-step must be K
    the arms name two steps, or mix      refused
    step arms with other arms

Every refusal is ``TrialRunFatal``, runner exit 2.
"""

from __future__ import annotations

from pathlib import Path

from trial_support.definitions import Arm, TrialRunFatal
from trial_support.ladder_file import LadderFileRunFatal, load_ladder_document


def load_ladder(eval_root: Path) -> dict[str, object] | None:
    """Read and check ``ladder.json``, refusing a bad file as the runner refuses an input.

    Args:
        eval_root: The eval root.

    Returns:
        The decoded ladder, or None when the file is missing.

    Raises:
        TrialRunFatal: The file breaks a rule of ``trial_support.ladder_file``.
        OSError: The file exists and cannot be read.
    """
    try:
        return load_ladder_document(eval_root)
    except LadderFileRunFatal as error:
        raise TrialRunFatal(str(error)) from error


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


def require_one_step(all_arms: list[Arm], ladder_step: int | None) -> str | None:
    """Refuse a run whose arms are not exactly the ladder step ``ladder_step`` names.

    Args:
        all_arms: The arms of the run, as ``definitions.load_arms`` read
            them, so each ladder arm already matches ``ladder.json``.
        ladder_step: The run's ``--ladder-step``, or None.

    Returns:
        A status line naming the step, its model and its effort, or None for
        a run of arms outside the ladder.

    Raises:
        TrialRunFatal: A rule in the module docstring is broken.
    """
    arms_step = _arms_step(all_arms, ladder_step)
    if arms_step is None:
        return None
    first_arm = all_arms[0]
    return f"step {arms_step}, model {first_arm.model}, effort {first_arm.reasoning_effort}"
