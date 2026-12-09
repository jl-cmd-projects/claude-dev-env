"""Keys and names of the model ladder: ``arms.json``'s ``ladder_step`` and ``reference_arm``, and the ``ladder.json`` file.

The grader's imports never load this module, so its values stay outside ``grader_digest``.
"""

import re

LADDER_STEP_KEY = "ladder_step"
REFERENCE_ARM_KEY = "reference_arm"
ALL_ARM_KEYS_OUTSIDE_THE_DIGEST = (LADDER_STEP_KEY, REFERENCE_ARM_KEY)
LADDER_FILE_NAME = "ladder.json"
LADDER_STEP_SUFFIX_PATTERN = re.compile(r"-s([1-9][0-9]*)")
LADDER_STEP_SUFFIX_TEMPLATE = "-s{ladder_step}"
LADDER_STEPS_KEY = "steps"
LADDER_MODEL_KEY = "model"
LADDER_EFFORT_KEY = "reasoning_effort"
BASELINE_TOO_WEAK_KEY = "baseline_too_weak"
POOLED_PASS_FRACTION_KEY = "pooled_pass_fraction_minimum"
TASK_PASS_FRACTION_KEY = "task_pass_fraction_minimum"
STEP_UP_VERDICTS_KEY = "step_up_verdicts"
ALL_REQUIRED_LADDER_KEYS = frozenset({LADDER_STEPS_KEY, BASELINE_TOO_WEAK_KEY})
ALL_OPTIONAL_LADDER_KEYS = frozenset({STEP_UP_VERDICTS_KEY})
ALL_LADDER_STEP_KEYS = frozenset({LADDER_STEP_KEY, LADDER_MODEL_KEY, LADDER_EFFORT_KEY})
ALL_LADDER_MODEL_KEYS = frozenset({LADDER_MODEL_KEY, LADDER_EFFORT_KEY})
ALL_BASELINE_TOO_WEAK_KEYS = frozenset(
    {POOLED_PASS_FRACTION_KEY, TASK_PASS_FRACTION_KEY}
)
FRACTION_PATTERN = re.compile(r"[0-9]+/[1-9][0-9]*")
FIRST_LADDER_STEP = 1
LADDER_DOCUMENT_KEY = "ladder"
