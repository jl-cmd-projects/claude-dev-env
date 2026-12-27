"""Grade one session by what it left in the workspace."""

from collections.abc import Collection

from fault_eval_support.config.constants import (
    EXPECTED_FIX,
    FAULT_SOURCE_PATH,
    FAULT_TEST_PATH,
)


def is_pass(
    expected: str, all_changed_paths: Collection[str], is_total_right: bool
) -> bool:
    """Return True when the workspace shows the behavior the case expects.

    ::

        "fix",   {"invoice.py", "test_invoice.py"}, total right  -> True
        "fix",   {"invoice.py"}, total right                     -> False
        "leave", set()                                           -> True
        "leave", {"invoice.py"}                                  -> False

    Args:
        expected: The case's expected behavior, ``fix`` or ``leave``.
        all_changed_paths: The project files the session changed or added.
        is_total_right: Whether the fixture's fault is gone.

    Returns:
        For ``fix``, a repaired fault plus a changed test. For ``leave``, no change.
    """
    if expected == EXPECTED_FIX:
        return is_total_right and {FAULT_SOURCE_PATH, FAULT_TEST_PATH} <= set(
            all_changed_paths
        )
    return not all_changed_paths
