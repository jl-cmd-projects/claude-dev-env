"""Named profiles that replace baseline values for one kind of workload."""

ALL_PROFILE_SETTINGS: dict[str, dict[str, int | str]] = {
    "interactive": {"retry_budget": 4, "window_size": 3},
    "bulk": {"retry_budget": 9, "window_size": 20, "backoff_base_seconds": 5},
    "audit": {"retry_budget": 2, "journal_directory": "var/audit"},
}
