"""Decision-rule, file and rendering constants for the arm comparison."""

import re

from token_table_support.config.constants import IDENTIFIER_BODY

COMPARISONS_FILE_NAME = "comparisons.md"
COMPARISONS_TITLE_LINE = "# Arm comparisons"
BASELINE_ARM_NAME = "baseline"

ALL_SHARED_SETTING_FIELDS = ("model", "reasoning_effort")
MINIMUM_TRIALS_PER_TASK_PER_ARM = 5
ALLOWED_PASS_LOSS = 1

SHIP_ELIGIBLE_VERDICT = "ship-eligible"
NO_EFFECT_VERDICT = "no-effect"
INFERIOR_SUCCESS_VERDICT = "inferior-success"
INSUFFICIENT_DATA_VERDICT = "insufficient-data"
BASELINE_TOO_WEAK_VERDICT = "baseline-too-weak"
ALL_LADDER_FAILURE_VERDICTS = frozenset({INFERIOR_SUCCESS_VERDICT, BASELINE_TOO_WEAK_VERDICT})

ARMS_FILE_NAME = "arms.json"
ARMS_LIST_KEY = "arms"
ALL_ARM_NAME_KEYS = ("harness", "arm")
UNCOMPARED_ARM_SEPARATOR = ", "
LADDER_FILE_NAME = "ladder.json"
LADDER_STEP_KEY = "ladder_step"
REFERENCE_ARM_KEY = "reference_arm"
REFERENCE_CYCLE_SEPARATOR = " -> "
NOT_A_LADDER_PAIR_CELL = "-"
LADDER_ARM_NAME_PATTERN = re.compile(r"(?P<base_arm>.+)-s(?P<ladder_step>[1-9][0-9]*)")
BASELINE_TOO_WEAK_KEY = "baseline_too_weak"
POOLED_PASS_FRACTION_MINIMUM_KEY = "pooled_pass_fraction_minimum"
TASK_PASS_FRACTION_MINIMUM_KEY = "task_pass_fraction_minimum"
LEGACY_STEP_LABEL = "legacy"

LADDER_SUMMARY_HEADING = "## Ladder summary"
VERDICT_LINE_PATTERN = re.compile(r"^Verdict: \*\*(?P<verdict>[a-z-]+)\*\*$", re.MULTILINE)
SETTINGS_LINE_PATTERN = re.compile(r"Model `(?P<model>[^`]+)`, reasoning effort `(?P<reasoning_effort>[^`]+)`\.")
ALL_LADDER_SUMMARY_COLUMN_TITLES = (
    "harness",
    "ladder step",
    "model",
    "reasoning effort",
    "baseline",
    "treatment",
    "verdict",
    "ladder failure",
)
LADDER_SUMMARY_NUMERIC_COLUMN_INDEX = 1
STEP_FAILED_STATUS = "failed"
STEP_UNDECIDED_STATUS = "undecided"
STEP_PASSED_STATUS = "passed"

SECTION_HEADING_PREFIX = "## "
SECTION_HEADING_TEMPLATE = "## {harness}: {baseline} versus {treatment}"
SECTION_HEADING_PATTERN = re.compile(
    rf"## ({IDENTIFIER_BODY}): ({IDENTIFIER_BODY}) versus ({IDENTIFIER_BODY})"
)

ALL_TASK_COLUMN_TITLES = (
    "task",
    "baseline trials",
    "treatment trials",
    "baseline mean",
    "treatment mean",
    "baseline min",
    "baseline max",
    "baseline range",
    "difference",
    "reduction factor",
    "exceeds baseline range",
    "complete separation",
    "Mann-Whitney p (treatment lower)",
    "baseline passes",
    "treatment passes",
)
TASK_TEXT_COLUMN_COUNT = 1
POOLED_ROW_LABEL = "all tasks"
EMPTY_CELL = "-"
YES_CELL = "yes"
NO_CELL = "no"
FACTOR_STEP = "0.01"
FACTOR_SUFFIX = "x"
UNDEFINED_FACTOR_CELL = "undefined"
PROBABILITY_STEP = "0.0001"
DIFF_FROM_LABEL = COMPARISONS_FILE_NAME
DIFF_TO_LABEL = "regenerated"
