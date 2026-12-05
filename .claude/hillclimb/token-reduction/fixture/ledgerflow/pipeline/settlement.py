"""Settle each record through the dispatcher and journal the outcome."""

from ledgerflow.dispatch.dispatcher import dispatch_with_retries
from ledgerflow.ingest.records import Record
from ledgerflow.pipeline.ledger import record_settlement


def settle_batch(all_records: list[Record]) -> int:
    """Settle every record and journal each outcome.

    Args:
        all_records: The records of one batch.

    Returns:
        How many records could not be settled.
    """
    unsettled_count = 0
    for each_record in all_records:
        attempts_used = dispatch_with_retries(lambda _attempt: each_record.amount_cents != 0)
        record_settlement(each_record, attempts_used)
        if attempts_used == 0:
            unsettled_count += 1
    return unsettled_count
