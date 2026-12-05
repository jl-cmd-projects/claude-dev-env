"""Rolling totals over settled amounts."""

from ledgerflow.analytics.windows import sliding_windows
from ledgerflow.config.constants import SUMMARY_SEPARATOR
from ledgerflow.config.resolve import resolve_settings


def rolling_totals(all_amounts: list[int], window_size: int | None = None) -> list[int]:
    """Sum each window of amounts.

    Args:
        all_amounts: The amounts in order.
        window_size: Window length, or None for the configured length.

    Returns:
        The total of each window, in order.
    """
    chosen_size = window_size or int(resolve_settings()["window_size"])
    return [sum(each_window) for each_window in sliding_windows(all_amounts, chosen_size)]


def format_summary(all_totals: list[int]) -> str:
    """Join totals into one line.

    Args:
        all_totals: The totals to show.

    Returns:
        The totals separated by commas.
    """
    return SUMMARY_SEPARATOR.join(str(each_total) for each_total in all_totals)
