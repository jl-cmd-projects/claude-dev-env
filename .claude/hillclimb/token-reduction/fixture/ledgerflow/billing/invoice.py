"""Build an invoice from priced order lines."""

from dataclasses import dataclass

from ledgerflow.billing.rounding import round_to_cents


@dataclass(frozen=True)
class Invoice:
    """An order's lines and its rounded total."""

    all_order_lines: tuple[tuple[int, int], ...]
    total_cents: int


def build_invoice(all_order_lines: list[tuple[int, int]], rounding_mode: str = "down") -> Invoice:
    """Price an order, rounding the sum once.

    Args:
        all_order_lines: ``(quantity, unit_price_tenths)`` pairs.
        rounding_mode: How to round the total to cents.

    Returns:
        The invoice with its rounded total.
    """
    total_tenths = sum(quantity * unit_price_tenths for quantity, unit_price_tenths in all_order_lines)
    return Invoice(tuple(all_order_lines), round_to_cents(total_tenths, rounding_mode))
