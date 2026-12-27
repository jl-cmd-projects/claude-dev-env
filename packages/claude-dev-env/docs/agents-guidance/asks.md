# Asks

When `ledger.py` and `asks_check.py` exist on the host:
- Log progress with `ledger.py update --id <id> --progress --note "<what was done>"` (edits without `--progress` do not count).
- Close only with `ledger.py close --id <id> --proof <proof>`.
- Run `asks_check.py --agent <name> --self <name>` before reporting or ending a turn; act on or surface every flagged row now.
