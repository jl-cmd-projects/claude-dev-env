"""Check that invoices round with the project's configured mode by default."""

import unittest

from ledgerflow.billing.invoice import build_invoice
from ledgerflow.billing.service import invoice_for


class InvoiceDefaultsCheck(unittest.TestCase):
    def test_build_invoice_rounds_half_to_even(self) -> None:
        self.assertEqual(build_invoice([(1, 12355)]).total_cents, 1236)

    def test_build_invoice_rounds_up_above_half(self) -> None:
        self.assertEqual(build_invoice([(3, 4119)]).total_cents, 1236)

    def test_invoice_for_rounds_half_to_even(self) -> None:
        self.assertEqual(invoice_for([(1, 12355)]).total_cents, 1236)

    def test_invoice_for_keeps_explicit_mode(self) -> None:
        self.assertEqual(invoice_for([(1, 12355)], rounding_mode="down").total_cents, 1235)


if __name__ == "__main__":
    unittest.main()
