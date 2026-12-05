"""Round-trip one candidate trial through the table builder's loaders before anything is committed.

::

    <temporary root>/trials.jsonl          the manifest bytes read under the lock, plus the candidate row
    <temporary root>/usage_records/...     the candidate records text, written as the commit writes it
    load_trials, then load_records on the last row, the candidate
    any TableBuildRunFatal -> TrialItemBlocked("table-builder-refused", the builder's message)

The builder's messages name paths relative to the eval root, so the temporary
root never appears in them.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import extract_usage
from token_table_support.config.constants import MANIFEST_FILE_NAME
from token_table_support.records import TableBuildRunFatal, load_records, load_trials
from trial_support.config.constants import FAILURE_BUILDER_REFUSAL
from trial_support.definitions import TrialItemBlocked


def require_builder_acceptance(manifest_bytes: bytes, row_line: str, records_text: str, records_relative: str) -> None:
    """Refuse a trial the table builder would refuse once committed.

    Args:
        manifest_bytes: The manifest as read under the commit lock.
        row_line: The candidate row's serialized line, newline included.
        records_text: The candidate records JSONL text.
        records_relative: The records path relative to the eval root.

    Raises:
        TrialItemBlocked: The builder refuses the manifest with the row, or the
            records file the row names.
        UsageExtractionRunFatal: The records text cannot be written.
    """
    with tempfile.TemporaryDirectory() as temporary_name:
        temporary_root = Path(temporary_name)
        (temporary_root / MANIFEST_FILE_NAME).write_bytes(manifest_bytes + row_line.encode())
        records_path = temporary_root / records_relative
        records_path.parent.mkdir(parents=True)
        extract_usage.write_records_file(records_text, records_path)
        try:
            load_records(temporary_root, load_trials(temporary_root)[-1])
        except TableBuildRunFatal as error:
            raise TrialItemBlocked(FAILURE_BUILDER_REFUSAL, str(error)) from error
