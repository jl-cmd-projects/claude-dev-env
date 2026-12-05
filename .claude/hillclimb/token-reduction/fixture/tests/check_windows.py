"""Check the overlapping windows and the rolling totals built on them."""

import unittest

from ledgerflow.analytics.summary import rolling_totals
from ledgerflow.analytics.windows import sliding_windows


class SlidingWindowsCheck(unittest.TestCase):
    def test_every_window_is_returned(self) -> None:
        self.assertEqual(sliding_windows([1, 2, 3, 4], 2), [(1, 2), (2, 3), (3, 4)])

    def test_window_as_long_as_input(self) -> None:
        self.assertEqual(sliding_windows([7, 8, 9], 3), [(7, 8, 9)])

    def test_window_longer_than_input(self) -> None:
        self.assertEqual(sliding_windows([7, 8], 3), [])

    def test_rolling_totals_cover_the_last_value(self) -> None:
        self.assertEqual(rolling_totals([5, 1, 4, 2], window_size=2), [6, 5, 6])


if __name__ == "__main__":
    unittest.main()
