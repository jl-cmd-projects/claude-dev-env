"""Check how batch lines become records."""

import unittest

from ledgerflow.ingest.parser import parse_record
from ledgerflow.ingest.records import Record


class ParseRecordCheck(unittest.TestCase):
    def test_sale_keeps_amount(self) -> None:
        self.assertEqual(parse_record("SALE|m-0412|1250"), Record("sale", "m-0412", 1250))

    def test_refund_is_negative(self) -> None:
        self.assertEqual(parse_record("REFUND|m-0412|300"), Record("refund", "m-0412", -300))

    def test_chargeback_is_negative_and_disputed(self) -> None:
        self.assertEqual(
            parse_record("CHARGEBACK|m-0811|990"),
            Record("chargeback", "m-0811", -990, is_disputed=True),
        )

    def test_unknown_kind_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            parse_record("TRANSFER|m-0412|10")

    def test_wrong_field_count_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            parse_record("SALE|m-0412")


if __name__ == "__main__":
    unittest.main()
