"""Split a sequence of amounts into overlapping windows."""


def sliding_windows(all_amounts: list[int], window_size: int) -> list[tuple[int, ...]]:
    """List every run of consecutive amounts of one length.

    Args:
        all_amounts: The amounts in order.
        window_size: How many consecutive amounts each window holds.

    Returns:
        Each window in order, or an empty list when the input is shorter than one window.

    Raises:
        ValueError: The window size is not positive.
    """
    if window_size <= 0:
        raise ValueError("window_size must be positive")
    return [
        tuple(all_amounts[start_index : start_index + window_size])
        for start_index in range(len(all_amounts) - window_size)
    ]
