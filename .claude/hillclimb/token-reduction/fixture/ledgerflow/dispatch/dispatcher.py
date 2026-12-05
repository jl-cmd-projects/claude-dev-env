"""Try one settlement and retry it within the configured budget."""

from collections.abc import Callable

from ledgerflow.config.resolve import resolve_settings
from ledgerflow.dispatch.backoff import backoff_delays


def retry_budget() -> int:
    """Return how many retries follow a failed first attempt."""
    return int(resolve_settings()["retry_budget"])


def dispatch_with_retries(send_attempt: Callable[[int], bool]) -> int:
    """Call ``send_attempt`` until it succeeds or the retry budget runs out.

    Args:
        send_attempt: Sends one attempt, given its number, and reports success.

    Returns:
        The number of the attempt that succeeded, or 0 when none did.
    """
    attempt_limit = len(backoff_delays(retry_budget())) + 1
    for each_attempt_number in range(1, attempt_limit + 1):
        if send_attempt(each_attempt_number):
            return each_attempt_number
    return 0
