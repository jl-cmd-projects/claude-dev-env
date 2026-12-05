"""Work out where each merchant's journal lives."""

from pathlib import Path

from ledgerflow.config.constants import JOURNAL_SUFFIX
from ledgerflow.config.resolve import resolve_settings


def journal_path(merchant_id: str) -> Path:
    """Locate one merchant's journal.

    Args:
        merchant_id: The merchant whose journal to locate.

    Returns:
        The journal location under the configured journal folder.
    """
    journal_directory = Path(str(resolve_settings()["journal_directory"]))
    return journal_directory / f"{merchant_id}{JOURNAL_SUFFIX}"
