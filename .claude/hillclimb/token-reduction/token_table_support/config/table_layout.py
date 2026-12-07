"""Column layout of ``results.md``, kept apart from ``constants`` so a table change leaves the grader digest as it is.

``grade.py`` imports ``token_table_support.strict_json``, which loads
``token_table_support/config/constants.py``, so that file is in the grader's
import closure and every byte of it is in ``grader_digest``. Nothing the
grader loads imports this module.
"""

ALL_COLUMN_TITLES = (
    "harness",
    "arm",
    "ladder step",
    "model",
    "reasoning effort",
    "tasks",
    "trials",
    "requests per trial (mean)",
    "initial context length (mean)",
    "uncached input",
    "cache write",
    "cache read",
    "cumulative input",
    "cumulative input range",
    "output",
    "task success",
    "accounts",
    "graders",
)
TEXT_COLUMN_COUNT = 5
LEGACY_STEP_CELL = "-"
LEGACY_STEP_SORT_KEY = 0
