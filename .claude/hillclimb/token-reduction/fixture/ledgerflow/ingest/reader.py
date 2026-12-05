"""Read the non-blank lines of a batch file."""

from pathlib import Path


def read_lines(batch_path: Path) -> list[str]:
    """Read the non-blank lines of a batch file.

    Args:
        batch_path: The batch file to read.

    Returns:
        Each non-blank line, stripped of surrounding whitespace.
    """
    with open(batch_path, encoding="utf-8") as batch_handle:
        return [each_line.strip() for each_line in batch_handle if each_line.strip()]
