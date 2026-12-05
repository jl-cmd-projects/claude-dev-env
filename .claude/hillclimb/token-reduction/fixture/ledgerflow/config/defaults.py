"""Baseline values every profile starts from."""

ACTIVE_PROFILE_NAME = "interactive"

ALL_BASELINE_SETTINGS: dict[str, int | str] = {
    "retry_budget": 3,
    "backoff_base_seconds": 2,
    "window_size": 5,
    "rounding_mode": "half_even",
    "journal_directory": "var/journal",
}
