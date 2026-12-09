"""Run the checkout's account broker with a synthetic Codex roster and fixed meters, for launcher tests.

The spec path comes from the ``CHECKOUT_BROKER_SPEC`` environment variable::

    {"broker_directory": "<checkout>/packages/claude-dev-env/scripts",
     "accounts": [{"name": "alpha", "home": "<tmp>/alpha"}, ...]}

Only the Codex roster loader and the meter reader are replaced: every account
has 80 percent left in both windows on a team plan. Account choice, pinning,
the Codex home of each attempt, the child process, the held stdout, the report
and the exit code all come from the checkout's ``account_broker.main``.
"""

import dataclasses
import importlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

PERCENT_LEFT = 80.0
PLAN_TYPE = "team"


def main() -> int:
    """Install the synthetic roster and run the broker with this script's arguments.

    Returns:
        The broker's exit code.
    """
    spec = json.loads(Path(os.environ["CHECKOUT_BROKER_SPEC"]).read_text(encoding="utf-8"))
    sys.path.insert(0, spec["broker_directory"])
    account_broker = importlib.import_module("account_broker")
    broker_support = importlib.import_module("account_broker_support")
    codex_product = broker_support.Product.CODEX
    all_accounts = tuple(
        broker_support.Account(codex_product, each_entry["name"], Path(each_entry["home"]).resolve())
        for each_entry in spec["accounts"]
    )
    now = datetime.now(timezone.utc)
    meters = broker_support.Meters(PERCENT_LEFT, now + timedelta(hours=5), PERCENT_LEFT, now + timedelta(days=3), PLAN_TYPE)
    codex_adapter = account_broker.all_product_adapters[codex_product]
    account_broker.all_product_adapters[codex_product] = dataclasses.replace(
        codex_adapter, load_accounts=lambda: all_accounts, read_meters=lambda _account: meters
    )
    return int(account_broker.main(tuple(sys.argv[1:])))


if __name__ == "__main__":
    sys.exit(main())
