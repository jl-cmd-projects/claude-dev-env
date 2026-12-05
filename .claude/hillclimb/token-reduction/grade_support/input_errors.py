"""The error the grader raises for input it cannot use."""


class GradeInputRunFatal(ValueError):
    """Refuse a task, tasks file, final message, fixture or workspace the grader cannot use."""
