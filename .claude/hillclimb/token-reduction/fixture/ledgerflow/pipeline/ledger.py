"""Turn a settlement outcome into one journal entry."""

from ledgerflow.ingest.records import Record
from ledgerflow.storage.journal import append_entry
from ledgerflow.storage.paths import journal_path


def format_entry(record: Record, attempts_used: int) -> str:
    """Describe one settled or unsettled record as a journal line.

    Args:
        record: The record that was dispatched.
        attempts_used: The successful attempt number, or 0 when it never settled.

    Returns:
        The journal line without its line ending.
    """
    outcome_text = "settled" if attempts_used else "unsettled"
    return f"{record.merchant_id} {record.kind} {record.amount_cents} {outcome_text}"


def record_settlement(record: Record, attempts_used: int) -> None:
    """Add the outcome of one record to the merchant's journal.

    Args:
        record: The record that was dispatched.
        attempts_used: The successful attempt number, or 0 when it never settled.
    """
    append_entry(journal_path(record.merchant_id), format_entry(record, attempts_used))
