"""Tell a suite command line from a Claude Code one without importing any suite code.

``run_trials.py`` imports ``trial_support.suite_cli`` with ``importlib`` only
for a suite command line, so the Claude Code ``runner_digest`` leaves the suite
code out and a suite change never moves a Claude Code pre-registration.
"""

from __future__ import annotations

from collections.abc import Sequence

from trial_support.config.suite_constants import SUITE_FLAG, SUITE_FLAG_VALUE_SEPARATOR


def is_suite_command(all_arguments: Sequence[str]) -> bool:
    """Report whether a command line names a suite.

    Args:
        all_arguments: The command line words after the script name.

    Returns:
        Whether ``--suite`` appears, alone or as ``--suite=<harness>``.
    """
    return any(
        each_word == SUITE_FLAG
        or each_word.startswith(SUITE_FLAG + SUITE_FLAG_VALUE_SEPARATOR)
        for each_word in all_arguments
    )
