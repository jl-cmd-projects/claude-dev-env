"""Export every merchant journal in the format the previous system read."""

from pathlib import Path

from ledgerflow.storage.journal import read_entries
from ledgerflow.storage.snapshot import dump_snapshot


def export_all(all_journal_files: list[Path], snapshot_file: Path) -> int:
    """Copy every journal line into one snapshot file.

    Args:
        all_journal_files: The journals to copy.
        snapshot_file: The file that receives every line.

    Returns:
        How many lines were written.
    """
    all_entries = [
        each_entry
        for each_journal_file in all_journal_files
        for each_entry in read_entries(each_journal_file)
    ]
    dump_snapshot(snapshot_file, all_entries)
    return len(all_entries)
