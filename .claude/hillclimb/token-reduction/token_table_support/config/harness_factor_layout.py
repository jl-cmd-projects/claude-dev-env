"""File, key and column layout of the reduction-factor-per-harness section of ``results.md``.

Nothing the grader or the decision rule loads imports this module, so a
change here leaves ``grader_digest`` and ``decision_digest`` as they are.
"""

SHIPPED_ARMS_FILE_NAME = "shipped_arms.json"
HARNESSES_KEY = "harnesses"
HEADLINE_ARM_KEY = "headline_arm"
COLD_ARMS_KEY = "cold_arms"

TARGET_FACTOR = 100

SECTION_INTRO_LINE = (
    "Reduction factor per harness against the 100x target: the summed per-task"
    " mean cumulative input of the baseline arm of the arm's model step, divided"
    " by the arm's. The verdict is the compare_arms.py verdict for that pair;"
    " insufficient-data covers a pair whose model or reasoning effort differs."
    " The headline is the zero-configuration"
    " arm `shipped_arms.json` names. The best measured arm is picked after the"
    " run, so its factor can overstate what a cold session gets."
)

ALL_SECTION_COLUMN_TITLES = (
    "harness",
    "line",
    "arm",
    "ladder step",
    "model",
    "reasoning effort",
    "input reduction vs step baseline",
    "verdict",
    "100x target met",
    "output per trial (mean)",
    "step baseline output per trial (mean)",
)
SECTION_TEXT_COLUMN_COUNT = 6

HEADLINE_LINE_LABEL = "headline (zero configuration)"
COLD_LINE_LABEL = "cold arm"
BEST_LINE_LABEL = "best measured arm (selected after the run)"

NOT_RUN_CELL = "not run"
NOT_DECLARED_CELL = "not declared"
NO_ARM_CELL = "none"
EMPTY_SECTION_CELL = "-"
TARGET_MET_CELL = "yes"
TARGET_MISSED_CELL = "no"
