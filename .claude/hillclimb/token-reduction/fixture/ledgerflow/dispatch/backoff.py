"""Plan the wait before each retry."""

from ledgerflow.config.resolve import resolve_settings


def backoff_delays(retry_count: int) -> list[int]:
    """Plan a doubling wait before each retry.

    Args:
        retry_count: How many retries to plan for.

    Returns:
        The wait in seconds before each retry, in order.
    """
    base_seconds = int(resolve_settings()["backoff_base_seconds"])
    return [base_seconds * 2**each_retry for each_retry in range(retry_count)]
