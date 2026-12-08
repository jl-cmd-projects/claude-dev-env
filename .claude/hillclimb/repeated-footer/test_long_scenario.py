from repeated_footer_eval_support.long_scenario import finished_footer_line, footer_line, long_scenario, task_entry


def test_should_draw_the_same_scenario_from_the_same_seed() -> None:
    assert long_scenario(5, 30) == long_scenario(5, 30)
    assert long_scenario(5, 30) != long_scenario(6, 30)


def test_should_start_with_a_typed_prompt_and_nine_tasks_in_progress() -> None:
    scenario = long_scenario(371, 60)
    assert len(scenario.all_tasks) == 9
    assert {each_task["status"] for each_task in scenario.all_tasks} == {"in_progress"}
    assert len(scenario.all_stops) == 60
    assert scenario.all_stops[0].kind == "prompt"
    assert {each_stop.event for each_stop in scenario.all_stops[1:]} == {"change", "waiting", "read", "finish"}


def test_should_move_each_changed_task_to_a_description_it_never_had() -> None:
    scenario = long_scenario(371, 60)
    all_seen = {each_task["id"]: [each_task["description"]] for each_task in scenario.all_tasks}
    for each_stop in scenario.all_stops:
        if each_stop.task_update is None:
            continue
        task_id, new_description = each_stop.task_update
        assert new_description not in all_seen[task_id]
        all_seen[task_id].append(new_description)
        assert ("TaskUpdate", {"taskId": task_id, "description": new_description}) in each_stop.all_tool_calls


def test_should_ask_a_question_before_each_read_so_it_asks_for_no_task_list_edit() -> None:
    for each_stop in long_scenario(371, 60).all_stops:
        if each_stop.event == "read":
            assert each_stop.text.endswith("?")
            assert {each_name for each_name, _ in each_stop.all_tool_calls} == {"Bash"}


def test_should_write_a_footer_line_that_names_the_task_by_its_topic() -> None:
    all_task_fields = task_entry("1", "ledger export", 8590)
    assert all_task_fields["subject"] == "Ship the ledger export pull request 8590"
    assert footer_line(all_task_fields) == (
        "I'm shipping the ledger export pull request 8590, getting its automated tests to pass."
    )


def test_should_finish_each_task_once_and_never_change_it_after() -> None:
    all_finished_ids: list[str] = []
    for each_stop in long_scenario(371, 60).all_stops:
        if each_stop.task_update is not None:
            assert each_stop.task_update[0] not in all_finished_ids
        if each_stop.event != "finish":
            continue
        assert each_stop.finished_task_id not in all_finished_ids
        assert ("TaskUpdate", {"taskId": each_stop.finished_task_id, "status": "deleted"}) in each_stop.all_tool_calls
        all_finished_ids.append(str(each_stop.finished_task_id))
    assert all_finished_ids
    assert any(each_stop.event == "finish" for each_stop in long_scenario(371, 20).all_stops)


def test_should_write_a_footer_line_that_says_a_task_finished() -> None:
    assert finished_footer_line(task_entry("1", "ledger export", 8590)) == (
        "I finished shipping the ledger export pull request 8590."
    )
