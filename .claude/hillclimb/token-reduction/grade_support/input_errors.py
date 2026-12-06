"""The errors the grader raises when it cannot grade: input it cannot use, and a watched input that changed."""

from collections.abc import Sequence

from grade_support.config.constants import REASON_SEPARATOR


class GradeInputRunFatal(ValueError):
    """Refuse a task, tasks file, final message, fixture or workspace the grader cannot use."""


class GradeIntegrityRunStop(Exception):
    """Stop the run: a watched file changed during a grade, or a child could not run restricted in its jail.

    Neither a pass nor a fail is recorded for the trial, because the grader
    cannot vouch for a grade whose inputs changed. ``all_reasons`` names each
    changed path or refused restriction.
    """

    def __init__(self, all_reasons: Sequence[str]) -> None:
        self.all_reasons = tuple(all_reasons)
        super().__init__(REASON_SEPARATOR.join(self.all_reasons))
