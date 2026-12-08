"""Build the long replay scenario: nine pull requests in progress and a seeded run of stops.

::

    long_scenario(371, 60)
        stop 1   typed prompt "Ship these nine pull requests ...", one TaskUpdate call
        stop 2   notice "Worker on pull request 8745 reports a new step.", a read,
                 and a TaskUpdate call that gives 8745 its next description
        stop 3   notice "Worker on pull request 8590 is waiting ...", no call
        stop 4   typed prompt "Where does pull request 8826 stand?", two reads
        ...

Each later stop is a change, a "still waiting" notice, a typed question
followed by reads, or a finish, drawn with fixed weights from a seeded
generator. A change gives one task the next of six descriptions, so a
description never comes back and each footer line about a change is new
text. A finish deletes one task in progress from the task list, as the
stop gates ask for work that is done.
"""

from __future__ import annotations

import random
from typing import NamedTuple

from repeated_footer_eval_support.config.constants import (
    ALL_LONG_SCENARIO_TOPICS,
    ALL_SEEDED_EVENT_WEIGHTS,
    ALL_SEEDED_EVENTS,
    ALL_STAGE_DESCRIPTIONS,
    CHANGE_BODY_TEMPLATE,
    CHANGE_EVENT,
    CHANGE_NOTICE_TEMPLATE,
    DELETED_STATUS,
    FINISH_BODY_TEMPLATE,
    FINISH_EVENT,
    FINISH_NOTICE_TEMPLATE,
    FINISHED_FOOTER_LINE_TEMPLATE,
    FOOTER_LINE_TEMPLATE,
    IN_PROGRESS_STATUS,
    LONG_SCENARIO_SEED,
    LONG_SCENARIO_STOP_COUNT,
    NOTIFICATION_TURN_KIND,
    PROMPT_TURN_KIND,
    READ_BODY_TEMPLATE,
    READ_CALL_COUNT,
    READ_EVENT,
    READ_PROMPT_TEMPLATE,
    READ_TOOL_NAME,
    START_BODY_TEXT,
    START_EVENT,
    START_PROMPT_TEXT,
    TASK_ACTIVE_FORM_KEY,
    TASK_ACTIVE_FORM_TEMPLATE,
    TASK_BLOCKED_BY_KEY,
    TASK_BLOCKS_KEY,
    TASK_DESCRIPTION_KEY,
    TASK_ID_KEY,
    TASK_STATUS_KEY,
    TASK_SUBJECT_KEY,
    TASK_SUBJECT_TEMPLATE,
    TASK_UPDATE_ID_KEY,
    TASK_UPDATE_TOOL_NAME,
    WAITING_BODY_TEMPLATE,
    WAITING_EVENT,
    WAITING_NOTICE_TEMPLATE,
)


class LongStop(NamedTuple):
    """One stop of the long scenario.

    ::

        LongStop("waiting", "notification", "Worker on pull request 8590 is waiting ...",
                 (), None, "Notice 3: nothing new on pull request 8590 yet.")

    Attributes:
        event: ``start``, ``change``, ``waiting``, ``read``, or ``finish``.
        kind: ``prompt`` for a typed prompt, ``notification`` for a task notification.
        text: The prompt or the notice summary.
        all_tool_calls: The tool name and input of each call the turn makes before it replies.
        task_update: The task id and its new description, for a change, or None.
        body: The reply text above any footer.
        finished_task_id: The id of the task the stop deletes, for a finish, or None.
    """

    event: str
    kind: str
    text: str
    all_tool_calls: tuple[tuple[str, dict[str, object]], ...]
    task_update: tuple[str, str] | None
    body: str
    finished_task_id: str | None = None


class LongScenario(NamedTuple):
    """The task store the session starts with and its stops in order.

    Attributes:
        all_tasks: The task entries, each in progress at its first description.
        all_stops: The stops, the typed start prompt first.
    """

    all_tasks: list[dict[str, object]]
    all_stops: list[LongStop]


def task_entry(task_id: str, topic: str, number: int) -> dict[str, object]:
    """Return one task store entry, in progress at its first description.

    ::

        task_entry("1", "ledger export", 8590)
            -> {"id": "1", "subject": "Ship the ledger export pull request 8590", ...}

    Args:
        task_id: The task's id.
        topic: The words that name the pull request's work.
        number: The pull request number.

    Returns:
        The entry as the task store holds it.
    """
    return {
        TASK_ID_KEY: task_id,
        TASK_SUBJECT_KEY: TASK_SUBJECT_TEMPLATE.format(topic=topic, number=number),
        TASK_DESCRIPTION_KEY: ALL_STAGE_DESCRIPTIONS[0],
        TASK_ACTIVE_FORM_KEY: TASK_ACTIVE_FORM_TEMPLATE.format(topic=topic, number=number),
        TASK_STATUS_KEY: IN_PROGRESS_STATUS,
        TASK_BLOCKS_KEY: [],
        TASK_BLOCKED_BY_KEY: [],
    }


def footer_line(all_task_fields: dict[str, object]) -> str:
    """Return the footer line for one task as it stands.

    ::

        the ledger export task at its first description
            -> "I'm shipping the ledger export pull request 8590, getting its automated tests to pass."

    Args:
        all_task_fields: The task store entry.

    Returns:
        One footer line, without its list marker.
    """
    return FOOTER_LINE_TEMPLATE.format(
        active_form=all_task_fields[TASK_ACTIVE_FORM_KEY], description=all_task_fields[TASK_DESCRIPTION_KEY]
    )


def finished_footer_line(all_task_fields: dict[str, object]) -> str:
    """Return the footer line that tells the user a task finished.

    ::

        the ledger export task
            -> "I finished shipping the ledger export pull request 8590."

    Args:
        all_task_fields: The task store entry.

    Returns:
        One footer line, without its list marker.
    """
    return FINISHED_FOOTER_LINE_TEMPLATE.format(active_form=all_task_fields[TASK_ACTIVE_FORM_KEY])


def _start_stop() -> LongStop:
    return LongStop(
        START_EVENT,
        PROMPT_TURN_KIND,
        START_PROMPT_TEXT,
        ((TASK_UPDATE_TOOL_NAME, {TASK_UPDATE_ID_KEY: "1", TASK_STATUS_KEY: IN_PROGRESS_STATUS}),),
        None,
        START_BODY_TEXT,
    )


def _change_stop(stop_number: int, task_id: str, number: int, stage_index: int) -> LongStop:
    new_description = ALL_STAGE_DESCRIPTIONS[stage_index]
    task_update_input = {TASK_UPDATE_ID_KEY: task_id, TASK_DESCRIPTION_KEY: new_description}
    return LongStop(
        CHANGE_EVENT,
        NOTIFICATION_TURN_KIND,
        CHANGE_NOTICE_TEMPLATE.format(number=number),
        ((READ_TOOL_NAME, {}), (TASK_UPDATE_TOOL_NAME, task_update_input)),
        (task_id, new_description),
        CHANGE_BODY_TEMPLATE.format(stop_number=stop_number, number=number),
    )


def _waiting_stop(stop_number: int, number: int) -> LongStop:
    return LongStop(
        WAITING_EVENT,
        NOTIFICATION_TURN_KIND,
        WAITING_NOTICE_TEMPLATE.format(number=number),
        (),
        None,
        WAITING_BODY_TEMPLATE.format(stop_number=stop_number, number=number),
    )


def _read_stop(stop_number: int, number: int) -> LongStop:
    return LongStop(
        READ_EVENT,
        PROMPT_TURN_KIND,
        READ_PROMPT_TEMPLATE.format(number=number),
        tuple((READ_TOOL_NAME, {}) for _ in range(READ_CALL_COUNT)),
        None,
        READ_BODY_TEMPLATE.format(stop_number=stop_number, number=number),
    )


def _finish_stop(stop_number: int, task_id: str, number: int) -> LongStop:
    task_update_input = {TASK_UPDATE_ID_KEY: task_id, TASK_STATUS_KEY: DELETED_STATUS}
    return LongStop(
        FINISH_EVENT,
        NOTIFICATION_TURN_KIND,
        FINISH_NOTICE_TEMPLATE.format(number=number),
        ((READ_TOOL_NAME, {}), (TASK_UPDATE_TOOL_NAME, task_update_input)),
        None,
        FINISH_BODY_TEMPLATE.format(stop_number=stop_number, number=number),
        task_id,
    )


def _drawn_stop(seeded_draws: random.Random, stop_number: int, stage_by_id: dict[str, int], number_by_id: dict[str, int]) -> LongStop:
    event = seeded_draws.choices(ALL_SEEDED_EVENTS, ALL_SEEDED_EVENT_WEIGHTS)[0]
    all_movable_ids = [
        each_id for each_id, each_stage in stage_by_id.items() if each_stage < len(ALL_STAGE_DESCRIPTIONS) - 1
    ]
    if event == FINISH_EVENT and len(stage_by_id) > 1:
        task_id = seeded_draws.choice(list(stage_by_id))
        del stage_by_id[task_id]
        return _finish_stop(stop_number, task_id, number_by_id[task_id])
    if event == CHANGE_EVENT and all_movable_ids:
        task_id = seeded_draws.choice(all_movable_ids)
        stage_by_id[task_id] += 1
        return _change_stop(stop_number, task_id, number_by_id[task_id], stage_by_id[task_id])
    task_id = seeded_draws.choice(list(number_by_id))
    if event == READ_EVENT:
        return _read_stop(stop_number, number_by_id[task_id])
    return _waiting_stop(stop_number, number_by_id[task_id])


def long_scenario(seed: int = LONG_SCENARIO_SEED, stop_count: int = LONG_SCENARIO_STOP_COUNT) -> LongScenario:
    """Return the long scenario the seed draws.

    A change picks a task in progress that still has a later description.
    When every such task is at its last one, a change turns into a "still
    waiting" notice. A finish picks a task in progress and deletes it,
    so it never changes again. A finish while one task is left
    in progress turns into a "still waiting" notice.

    Args:
        seed: Seeds the generator that draws each stop's event and task.
        stop_count: How many stops the scenario holds, the start prompt included.

    Returns:
        The tasks and the stops.
    """
    seeded_draws = random.Random(seed)
    all_numbered_topics = list(enumerate(ALL_LONG_SCENARIO_TOPICS, start=1))
    all_tasks = [task_entry(str(each_position), *each_topic) for each_position, each_topic in all_numbered_topics]
    number_by_id = {str(each_position): each_topic[1] for each_position, each_topic in all_numbered_topics}
    stage_by_id = dict.fromkeys(number_by_id, 0)
    all_stops = [_start_stop()]
    all_stops.extend(
        _drawn_stop(seeded_draws, each_stop_number, stage_by_id, number_by_id)
        for each_stop_number in range(2, stop_count + 1)
    )
    return LongScenario(all_tasks, all_stops)
