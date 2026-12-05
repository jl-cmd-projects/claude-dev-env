"""Merge baseline values, the selected profile and installation values."""

from ledgerflow.config.defaults import ALL_BASELINE_SETTINGS
from ledgerflow.config.profiles import ALL_PROFILE_SETTINGS
from ledgerflow.config.site import ALL_SITE_SETTINGS_BY_PROFILE, SELECTED_PROFILE_NAME


def resolve_settings(profile_name: str | None = None) -> dict[str, int | str]:
    """Merge the settings layers, later layers replacing earlier ones.

    Args:
        profile_name: Profile to apply, or None for the installation's selected profile.

    Returns:
        The merged settings.
    """
    chosen_profile_name = profile_name or SELECTED_PROFILE_NAME
    merged_settings = dict(ALL_BASELINE_SETTINGS)
    merged_settings.update(ALL_PROFILE_SETTINGS[chosen_profile_name])
    merged_settings.update(ALL_SITE_SETTINGS_BY_PROFILE.get(chosen_profile_name, {}))
    return merged_settings
