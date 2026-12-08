"""An agent that writes exactly the In progress footer a footer contract asks for.

::

    old contract                                  delta contract
    typed prompt, reads, nothing changed          typed prompt, reads, nothing changed
        -> the full footer, every task               -> no footer
    a notice, task 3 took its next step       a notice, task 3 took its next step
        -> the full footer, every task               -> a footer that names task 3 alone
    a "still waiting" notice, nothing changed     a "still waiting" notice, nothing changed
        -> no footer                                 -> no footer
    a notice, task 3 finished                     a notice, task 3 finished
        -> the full footer, every task left          -> a footer that says task 3 finished

The old contract owes the full footer after work, once per stretch between
typed prompts, and again within the stretch when the work changed since its
last footer. The delta contract owes a footer only when the work changed
since the last footer the user saw anywhere in the session, and the footer
names only the tasks that started, changed, or finished. The first footer
has nothing to compare with and names every task. The agent tracks a task by its id, subject, and
description, so it reads a change the way the stop gate does.
"""

from __future__ import annotations

from repeated_footer_eval_support.config.constants import (
    IN_PROGRESS_STATUS,
    OLD_CONTRACT,
    TASK_DESCRIPTION_KEY,
    TASK_STATUS_KEY,
    TASK_SUBJECT_KEY,
)


def task_states(all_tasks_by_id: dict[str, dict[str, object]]) -> dict[str, tuple[str, str]]:
    """Return the subject and description of each task in progress, by id, the parts the stop gate keys a task by.

    ::

        {"1": {"subject": "Fix", "description": "tests", "status": "in_progress"}}
            -> {"1": ("Fix", "tests")}
        {"1": {"subject": "Fix", "description": "tests", "status": "deleted"}}
            -> {}

    Args:
        all_tasks_by_id: Each task's fields, by id.

    Returns:
        Each task in progress's subject and description, by id.
    """
    return {
        each_id: (str(each_task[TASK_SUBJECT_KEY]), str(each_task[TASK_DESCRIPTION_KEY]))
        for each_id, each_task in all_tasks_by_id.items()
        if each_task[TASK_STATUS_KEY] == IN_PROGRESS_STATUS
    }


class CompliantAgent:
    """Decides which tasks each reply's footer names, and remembers what the user saw.

    ::

        agent = CompliantAgent("delta")
        agent.begin_stop(is_typed_prompt=True, has_work=True)
        agent.footer_task_ids({"1": ("Fix", "tests")})     -> ["1"], the first footer
        agent.sent_footer({"1": ("Fix", "tests")}, ["1"])
        agent.begin_stop(is_typed_prompt=True, has_work=True)
        agent.footer_task_ids({"1": ("Fix", "tests")})     -> [], nothing changed
        agent.footer_task_ids({"1": ("Fix", "review")})    -> ["1"]
        agent.footer_task_ids({"1": ("Ship", "tests")})    -> ["1"]
        agent.footer_task_ids({"2": ("Watch", "tests")})   -> ["2", "1"], 1 finished
    """

    def __init__(self, contract: str) -> None:
        self.contract = contract
        self.shown_states: dict[str, tuple[str, str]] | None = None
        self.stretch_states: dict[str, tuple[str, str]] | None = None
        self.is_work_since_footer = False

    def begin_stop(self, is_typed_prompt: bool, has_work: bool) -> None:
        """Note the turn that leads to this stop.

        Args:
            is_typed_prompt: Whether a typed prompt started the turn, which starts a new stretch.
            has_work: Whether the turn called a tool before it replied.
        """
        if is_typed_prompt:
            self.stretch_states = None
            self.is_work_since_footer = False
        if has_work:
            self.is_work_since_footer = True

    def footer_task_ids(self, all_states: dict[str, tuple[str, str]]) -> list[str]:
        """Return the ids of the tasks the reply's footer names, none when no footer is owed.

        Under the delta contract, the ids of the tasks in progress that
        started or changed come first, in task order, then the id of each
        task the user last saw in progress that has left the tasks in
        progress, which the footer says finished.

        Args:
            all_states: The subject and description of each task in progress, by id.

        Returns:
            The task ids, or an empty list for a reply with no footer.
        """
        if not all_states:
            return []
        if self.contract == OLD_CONTRACT:
            is_changed = self.stretch_states != all_states
            is_owed = is_changed and (
                self.is_work_since_footer or self.stretch_states is not None
            )
            return list(all_states) if is_owed else []
        if self.shown_states is None:
            return list(all_states) if self.is_work_since_footer else []
        all_changed_ids = [
            each_id
            for each_id, each_state in all_states.items()
            if self.shown_states.get(each_id) != each_state
        ]
        all_finished_ids = [each_id for each_id in self.shown_states if each_id not in all_states]
        return [*all_changed_ids, *all_finished_ids]

    def sent_footer(
        self, all_states: dict[str, tuple[str, str]], all_named_ids: list[str]
    ) -> None:
        """Remember a footer the user saw.

        Args:
            all_states: The subject and description of each task in progress, by id.
            all_named_ids: The ids of the tasks the footer named, finished ones included.
        """
        all_still_shown = {
            each_id: each_state
            for each_id, each_state in (self.shown_states or {}).items()
            if all_states.get(each_id) == each_state
        }
        self.shown_states = {
            **all_still_shown,
            **{each_id: all_states[each_id] for each_id in all_named_ids if each_id in all_states},
        }
        if set(all_named_ids) >= set(all_states):
            self.stretch_states = dict(all_states)
        self.is_work_since_footer = False
