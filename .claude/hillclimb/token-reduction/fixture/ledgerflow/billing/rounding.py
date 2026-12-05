"""Round amounts held in tenths of a cent to whole cents."""

from ledgerflow.config.constants import EVEN_DIVISOR, HALF_CENT_IN_TENTHS, TENTHS_PER_CENT


def round_to_cents(amount_tenths: int, rounding_mode: str) -> int:
    """Round an amount in tenths of a cent to whole cents.

    Args:
        amount_tenths: The amount to round.
        rounding_mode: ``down`` drops the tenths, ``half_even`` rounds a half to the even cent.

    Returns:
        The rounded amount in cents.

    Raises:
        ValueError: The rounding mode is unknown.
    """
    whole_cents, leftover_tenths = divmod(amount_tenths, TENTHS_PER_CENT)
    if rounding_mode == "down":
        return whole_cents
    if rounding_mode != "half_even":
        raise ValueError(f"unknown rounding mode: {rounding_mode!r}")
    if leftover_tenths > HALF_CENT_IN_TENTHS:
        return whole_cents + 1
    if leftover_tenths == HALF_CENT_IN_TENTHS and whole_cents % EVEN_DIVISOR == 1:
        return whole_cents + 1
    return whole_cents
