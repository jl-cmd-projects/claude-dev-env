"""Decision-rule, file and rendering constants for the arm comparison."""

import re

from token_table_support.config.constants import IDENTIFIER_BODY

COMPARISONS_FILE_NAME = "comparisons.md"
COMPARISONS_TITLE_LINE = "# Arm comparisons"

ALL_SHARED_SETTING_FIELDS = ("model", "reasoning_effort")
MINIMUM_TRIALS_PER_TASK_PER_ARM = 5
ALLOWED_PASS_LOSS = 1
SAMPLE_CHECKSUM_LENGTH = 16
ALL_CANONICAL_JSON_SEPARATORS = (",", ":")

SHIP_ELIGIBLE_VERDICT = "ship-eligible"
NO_EFFECT_VERDICT = "no-effect"
INFERIOR_SUCCESS_VERDICT = "inferior-success"
INSUFFICIENT_DATA_VERDICT = "insufficient-data"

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
