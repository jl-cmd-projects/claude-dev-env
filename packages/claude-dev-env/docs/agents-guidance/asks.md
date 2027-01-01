# Asks

When `ledger.py` and `asks_check.py` exist on the host:
- Log progress with `ledger.py update --id <id> --progress --note "<what was done>"` (edits without `--progress` do not count).
- Close only with `ledger.py close --id <id> --proof <proof>`.
- Run `asks_check.py --agent <name> --self <name>` before reporting or ending a turn; act on or surface every flagged row now.

## Credits

Credits, plan usage and balances the user already has are there for the task they gave. When the task needs them, spend them, keep a running count, and report the count with the result.

Ask when the balance is empty, or when a step adds a new charge: a purchase, a top-up, an upgrade, a new subscription, or use billed by the amount, such as use past what a plan includes. Name that charge in the ask. When the user told you to ask before spending, that instruction wins: ask, and say so.
