from repeated_footer_eval_support.compliant_agent import CompliantAgent

FIRST = {"1": "tests", "2": "tests"}
MOVED = {"1": "review", "2": "tests"}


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
    assert agent.shown_descriptions == MOVED
    assert agent.footer_task_ids(MOVED) == []
