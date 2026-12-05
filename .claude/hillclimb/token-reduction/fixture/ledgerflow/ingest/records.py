"""The record every batch line becomes."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Record:
    """One money movement for one merchant, in cents."""

    kind: str
    merchant_id: str
    amount_cents: int
    is_disputed: bool = False
