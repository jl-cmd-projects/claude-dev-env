"""The trusted reference fix of each edit task, as ``(path, old text, new text)`` replacements on the pristine fixture.

The oracle builds the reference workspace from these at grade time and runs it
for the fresh cases; ``oracle_preregister`` runs it for the committed cases.
``test_tasks.ALL_REFERENCE_PATCHES`` holds the same replacements, and a test
keeps the two equal.
"""

ALL_REFERENCE_PATCHES: dict[str, list[tuple[str, str, str]]] = {
    "fix-window-off-by-one": [
        (
            "ledgerflow/analytics/windows.py",
            "range(len(all_amounts) - window_size)",
            "range(len(all_amounts) - window_size + 1)",
        ),
    ],
    "fix-rounding-default": [
        (
            "ledgerflow/billing/invoice.py",
            'rounding_mode: str = "down"',
            'rounding_mode: str = "half_even"',
        ),
        (
            "ledgerflow/billing/service.py",
            'rounding_mode: str = "down"',
            'rounding_mode: str = "half_even"',
        ),
    ],
    "fix-chargeback-parsing": [
        (
            "ledgerflow/ingest/parser.py",
            '    raise ValueError(f"unknown record kind',
            (
                '    if kind_text == "CHARGEBACK":\n'
                '        return Record("chargeback", merchant_id, -amount_cents, is_disputed=True)\n'
                '    raise ValueError(f"unknown record kind'
            ),
        ),
    ],
}
