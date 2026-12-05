"""Installation choices: the profile this installation runs and its local values."""

SELECTED_PROFILE_NAME = "bulk"

ALL_SITE_SETTINGS_BY_PROFILE: dict[str, dict[str, int | str]] = {
    "interactive": {"journal_directory": "/srv/ledgerflow/journal"},
    "bulk": {"retry_budget": 6, "backoff_base_seconds": 3},
    "audit": {"retry_budget": 1},
}
