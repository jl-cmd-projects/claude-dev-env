from repeated_footer_eval_support.compliant_agent import CompliantAgent, task_states

FIRST = {"1": ("Fix the reader", "tests"), "2": ("Watch the ledger", "tests")}
MOVED = {"1": ("Fix the reader", "review"), "2": ("Watch the ledger", "tests")}
RENAMED = {"1": ("Fix the list reader", "tests"), "2": ("Watch the ledger", "tests")}


def test_should_name_every_task_in_the_first_footer_under_either_contract() -> None:
    for each_contract in ("old", "delta"):
        agent = CompliantAgent(each_contract)
        agent.begin_stop(is_typed_prompt=True, has_work=True)
        assert agent.footer_task_ids(FIRST) == ["1", "2"]


def test_should_owe_no_footer_for_a_chat_only_first_turn() -> None:
    agent = CompliantAgent("delta")
    agent.begin_stop(is_typed_prompt=True, has_work=False)
    assert agent.footer_task_ids(FIRST) == []


def test_should_send_the_full_footer_again_after_a_typed_prompt_and_work_under_the_old_contract() -> None:
    agent = CompliantAgent("old")
    agent.begin_stop(is_typed_prompt=True, has_work=True)
    agent.sent_footer(FIRST, ["1", "2"])
    agent.begin_stop(is_typed_prompt=False, has_work=False)
    assert agent.footer_task_ids(FIRST) == []
    agent.begin_stop(is_typed_prompt=True, has_work=True)
    assert agent.footer_task_ids(FIRST) == ["1", "2"]


def test_should_send_the_full_footer_on_a_change_under_the_old_contract() -> None:
    agent = CompliantAgent("old")
    agent.begin_stop(is_typed_prompt=True, has_work=True)
    agent.sent_footer(FIRST, ["1", "2"])
    agent.begin_stop(is_typed_prompt=False, has_work=False)
    assert agent.footer_task_ids(MOVED) == ["1", "2"]


def test_should_name_only_the_changed_task_under_the_delta_contract() -> None:
    agent = CompliantAgent("delta")
    agent.begin_stop(is_typed_prompt=True, has_work=True)
    agent.sent_footer(FIRST, ["1", "2"])
    agent.begin_stop(is_typed_prompt=True, has_work=True)
    assert agent.footer_task_ids(FIRST) == []
    assert agent.footer_task_ids(MOVED) == ["1"]
    agent.sent_footer(MOVED, ["1"])
    assert agent.shown_states == MOVED
    assert agent.footer_task_ids(MOVED) == []


def test_should_name_a_task_whose_subject_changed_under_the_delta_contract() -> None:
    all_tasks_by_id = {
        each_id: {"id": each_id, "subject": each_subject, "description": each_description, "status": "in_progress"}
        for each_id, (each_subject, each_description) in RENAMED.items()
    }
    assert task_states(all_tasks_by_id) == RENAMED
    agent = CompliantAgent("delta")
    agent.begin_stop(is_typed_prompt=True, has_work=True)
    agent.sent_footer(FIRST, ["1", "2"])
    agent.begin_stop(is_typed_prompt=True, has_work=True)
    assert agent.footer_task_ids(RENAMED) == ["1"]


FINISHED = {"2": ("Watch the ledger", "tests")}


def test_should_owe_a_footer_that_says_a_shown_task_finished_under_the_delta_contract() -> None:
    agent = CompliantAgent("delta")
    agent.begin_stop(is_typed_prompt=True, has_work=True)
    agent.sent_footer(FIRST, ["1", "2"])
    agent.begin_stop(is_typed_prompt=False, has_work=True)
    assert agent.footer_task_ids(FINISHED) == ["1"]
    agent.sent_footer(FINISHED, ["1"])
    assert agent.shown_states == FINISHED
    assert agent.footer_task_ids(FINISHED) == []


def test_should_read_only_the_tasks_in_progress_as_task_states() -> None:
    all_tasks_by_id = {
        "1": {"id": "1", "subject": "Fix the reader", "description": "tests", "status": "deleted"},
        "2": {"id": "2", "subject": "Watch the ledger", "description": "tests", "status": "in_progress"},
    }
    assert task_states(all_tasks_by_id) == FINISHED
