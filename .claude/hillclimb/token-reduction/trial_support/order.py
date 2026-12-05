"""Order a run's trials trial-major, with the task order shuffled per trial index.

::

    seed 20261205, tasks [a, b, c], 2 trials
    t1: random.Random(20261205 + 1).shuffle([a, b, c])  ->  e.g. [c, a, b]
    t2: random.Random(20261205 + 2).shuffle([a, b, c])  ->  e.g. [b, c, a]

Every task's ``t1`` runs before any ``t2``, so a drift in the service or the
account over a run spreads across tasks.
"""

from __future__ import annotations

import random

from trial_support.config.constants import TRIAL_ID_PREFIX
from trial_support.definitions import Task


def trial_order(all_tasks: list[Task], trial_count: int, order_seed: int) -> list[tuple[Task, str]]:
    """Return every ``(task, trial_id)`` of a run in launch order.

    Args:
        all_tasks: The selected tasks in file order.
        trial_count: Trials ``t1`` to ``tN`` per task.
        order_seed: The run's seed; trial ``tK`` shuffles with ``order_seed + K``.

    Returns:
        The pairs, all ``t1`` first, then all ``t2``, and so on.
    """
    all_pairs: list[tuple[Task, str]] = []
    for each_number in range(1, trial_count + 1):
        all_shuffled = list(all_tasks)
        random.Random(order_seed + each_number).shuffle(all_shuffled)
        all_pairs.extend((each_task, f"{TRIAL_ID_PREFIX}{each_number}") for each_task in all_shuffled)
    return all_pairs
