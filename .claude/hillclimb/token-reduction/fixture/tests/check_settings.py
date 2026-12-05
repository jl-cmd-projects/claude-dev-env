"""Check the layering order of the settings."""

import unittest

from ledgerflow.config.resolve import resolve_settings


class ResolveSettingsCheck(unittest.TestCase):
    def test_profile_replaces_baseline(self) -> None:
        self.assertEqual(resolve_settings("interactive")["window_size"], 3)

    def test_installation_value_replaces_profile(self) -> None:
        self.assertEqual(resolve_settings("audit")["retry_budget"], 1)

    def test_untouched_baseline_value_survives(self) -> None:
        self.assertEqual(resolve_settings("audit")["rounding_mode"], "half_even")


if __name__ == "__main__":
    unittest.main()
