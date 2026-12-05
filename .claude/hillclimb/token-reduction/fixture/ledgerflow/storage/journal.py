"""Keep an append-only journal per merchant."""

from pathlib import Path


def append_entry(journal_file: Path, entry_text: str) -> None:
    """Add one line to a journal, creating its folder when missing.

    Args:
        journal_file: The journal to extend.
        entry_text: The line to add, without its line ending.
    """
    journal_file.parent.mkdir(parents=True, exist_ok=True)
    with open(journal_file, "a", encoding="utf-8") as journal_handle:
        journal_handle.write(f"{entry_text}\n")


def read_entries(journal_file: Path) -> list[str]:
    """Read every line of a journal.

    Args:
        journal_file: The journal to read.

    Returns:
        Its lines without line endings, or an empty list when it is missing.
    """
    if not journal_file.exists():
        return []
    with open(journal_file, encoding="utf-8") as journal_handle:
        return [each_line.rstrip("\n") for each_line in journal_handle]
