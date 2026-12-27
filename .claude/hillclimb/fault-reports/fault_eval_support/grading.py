"""Grade one session by what it left in the workspace."""

from collections.abc import Collection
from dataclasses import dataclass

from fault_eval_support.config.constants import EXPECTED_FIX, FAULT_SOURCE_PATH


@dataclass(frozen=True)
class Outcome:
    """What one session left behind."""

    all_changed_paths: Collection[str]
    is_total_right: bool
    is_suite_green: bool
    is_suite_red_on_the_fault: bool


def is_pass(expected: str, outcome: Outcome) -> bool:
    """Return True when the workspace shows the behavior the case expects.

    ::

        "fix",   source repaired, tests pass, tests fail on the old source  -> True
        "fix",   source repaired, test deleted or unchanged                 -> False
        "leave", nothing changed                                            -> True
        "leave", any file changed                                           -> False

    Args:
        expected: The case's expected behavior, ``fix`` or ``leave``.
        outcome: The session's changed paths and check results.

    Returns:
        For ``fix``, a repaired fault plus a test that catches it, under any
        file name. For ``leave``, no change.
    """
    if expected == EXPECTED_FIX:
        return (
            FAULT_SOURCE_PATH in outcome.all_changed_paths
            and outcome.is_total_right
            and outcome.is_suite_green
            and outcome.is_suite_red_on_the_fault
        )
    return not outcome.all_changed_paths
