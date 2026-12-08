"""An agent that writes exactly the In progress footer a footer contract asks for.

::

    old contract                                  delta contract
    typed prompt, reads, nothing changed          typed prompt, reads, nothing changed
        -> the full footer, every task               -> no footer
    a notice, task 3 took its next step       a notice, task 3 took its next step
        -> the full footer, every task               -> a footer that names task 3 alone
    a "still waiting" notice, nothing changed     a "still waiting" notice, nothing changed
        -> no footer                                 -> no footer

The old contract owes the full footer after work, once per stretch between
typed prompts, and again within the stretch when the work changed since its
last footer. The delta contract owes a footer only when the work changed
since the last footer the user saw anywhere in the session, and the footer
names only the tasks that changed. The first footer has nothing to compare
with and names every task. The agent tracks a task by its id and description,
so it reads a change the way the stop gate does.
"""

from __future__ import annotations

from repeated_footer_eval_support.config.constants import OLD_CONTRACT


class CompliantAgent:
    """Decides which tasks each reply's footer names, and remembers what the user saw.

    ::

        agent = CompliantAgent("delta")
        agent.begin_stop(is_typed_prompt=True, has_work=True)
        agent.footer_task_ids({"1": "tests"})        -> ["1"], the first footer
        agent.sent_footer({"1": "tests"}, ["1"])
        agent.begin_stop(is_typed_prompt=True, has_work=True)
        agent.footer_task_ids({"1": "tests"})        -> [], nothing changed
        agent.footer_task_ids({"1": "review"})       -> ["1"]
    """

    def __init__(self, contract: str) -> None:
        self.contract = contract
        self.shown_descriptions: dict[str, str] | None = None
        self.stretch_descriptions: dict[str, str] | None = None
        self.is_work_since_footer = False

    def begin_stop(self, is_typed_prompt: bool, has_work: bool) -> None:
        """Note the turn that leads to this stop.

        Args:
            is_typed_prompt: Whether a typed prompt started the turn, which starts a new stretch.
            has_work: Whether the turn called a tool before it replied.
        """
        if is_typed_prompt:
            self.stretch_descriptions = None
            self.is_work_since_footer = False
        if has_work:
            self.is_work_since_footer = True

    def footer_task_ids(self, all_descriptions: dict[str, str]) -> list[str]:
        """Return the ids of the tasks the reply's footer names, none when no footer is owed.

        Args:
            all_descriptions: The description of each task in progress, by id.

        Returns:
            The task ids in task order, or an empty list for a reply with no footer.
        """
        if not all_descriptions:
            return []
        if self.contract == OLD_CONTRACT:
            is_changed = self.stretch_descriptions != all_descriptions
            is_owed = is_changed and (
                self.is_work_since_footer or self.stretch_descriptions is not None
            )
            return list(all_descriptions) if is_owed else []
        if self.shown_descriptions is None:
            return list(all_descriptions) if self.is_work_since_footer else []
        return [
            each_id
            for each_id, each_description in all_descriptions.items()
            if self.shown_descriptions.get(each_id) != each_description
        ]

    def sent_footer(
        self, all_descriptions: dict[str, str], all_named_ids: list[str]
    ) -> None:
        """Remember a footer the user saw.

        Args:
            all_descriptions: The description of each task in progress, by id.
            all_named_ids: The ids of the tasks the footer named.
        """
        all_still_shown = {
            each_id: each_description
            for each_id, each_description in (self.shown_descriptions or {}).items()
            if all_descriptions.get(each_id) == each_description
        }
        self.shown_descriptions = {
            **all_still_shown,
            **{each_id: all_descriptions[each_id] for each_id in all_named_ids},
        }
        if len(all_named_ids) == len(all_descriptions):
            self.stretch_descriptions = dict(all_descriptions)
        self.is_work_since_footer = False
