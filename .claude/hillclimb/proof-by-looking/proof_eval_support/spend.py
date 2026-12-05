"""Count what the flow's stored rows spent, and hold budget for running sessions."""

import threading

from session_eval_support.config.constants import ERRORS_FILE_NAME, RESULTS_FILE_NAME
from session_eval_support.rows import read_rows

from proof_eval_support.config.constants import (
    FLOW_ROOT,
    REGRADED_FROM_FIELD,
    RUN_BUDGET_USD,
    SPEND_CAP_USD,
)


def total_spend_usd() -> float:
    """Return the dollars every stored row of every variant reports as spent.

    Returns:
        The sum of ``meta.cost_usd`` over each results and errors file under the flow.
    """
    return sum(
        float(each_row.get("meta", {}).get("cost_usd") or 0)
        + float((each_row.get("detail") or {}).get("cost_usd") or 0)
        for each_file_name in (RESULTS_FILE_NAME, ERRORS_FILE_NAME)
        for each_path in FLOW_ROOT.glob(f"*/{each_file_name}")
        for each_row in read_rows(each_path)
        if REGRADED_FROM_FIELD not in each_row.get("meta", {})
    )


class SpendLedger:
    """Hold RUN_BUDGET_USD for each running session so parallel starts stay under the cap."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._held_usd = 0.0

    def hold(self) -> bool:
        """Hold one session's budget when the cap leaves room for it.

        ::

            spent 8.0, one session held, budget 0.7, cap 9.0 -> False

        Returns:
            Whether the budget is now held for a session to start.
        """
        with self._lock:
            if total_spend_usd() + self._held_usd + RUN_BUDGET_USD > SPEND_CAP_USD:
                return False
            self._held_usd += RUN_BUDGET_USD
            return True

    def release(self) -> None:
        """Release one held budget after the session's row is written."""
        with self._lock:
            self._held_usd -= RUN_BUDGET_USD
