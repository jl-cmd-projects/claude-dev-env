"""Write a full copy of every journal into one file."""

from pathlib import Path


def dump_snapshot(snapshot_file: Path, all_entries: list[str]) -> None:
    """Replace a snapshot file with the given journal lines.

    Args:
        snapshot_file: The file to replace.
        all_entries: Journal lines to write, one per line.
    """
    snapshot_file.write_text("".join(f"{each_entry}\n" for each_entry in all_entries), encoding="utf-8")
