"""Price an order for the command line and the reports."""

from ledgerflow.billing.invoice import Invoice, build_invoice


def invoice_for(all_order_lines: list[tuple[int, int]], rounding_mode: str = "down") -> Invoice:
    """Price an order.

    Args:
        all_order_lines: ``(quantity, unit_price_tenths)`` pairs.
        rounding_mode: How to round the total to cents.

    Returns:
        The invoice with its rounded total.
    """
    return build_invoice(all_order_lines, rounding_mode=rounding_mode)
