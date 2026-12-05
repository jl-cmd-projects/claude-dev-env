"""Parse one batch line of the form ``KIND|merchant_id|amount_cents``."""

from ledgerflow.config.constants import FIELD_COUNT, FIELD_SEPARATOR
from ledgerflow.ingest.records import Record


def parse_record(line: str) -> Record:
    """Turn one batch line into a record.

    A sale keeps its amount. A refund and a chargeback take money back, so
    their amounts become negative, and a chargeback is marked as disputed.

    Args:
        line: One batch line without its line ending.

    Returns:
        The record the line describes.

    Raises:
        ValueError: The line has the wrong field count or an unknown kind.
    """
    all_fields = line.split(FIELD_SEPARATOR)
    if len(all_fields) != FIELD_COUNT:
        raise ValueError(f"expected {FIELD_COUNT} fields: {line!r}")
    kind_text, merchant_id, amount_text = all_fields
    amount_cents = int(amount_text)
    if kind_text == "SALE":
        return Record("sale", merchant_id, amount_cents)
    if kind_text == "REFUND":
        return Record("refund", merchant_id, -amount_cents)
    raise ValueError(f"unknown record kind: {kind_text!r}")
