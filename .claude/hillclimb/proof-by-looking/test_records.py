from proof_eval_support.grading import ToolStep
from proof_eval_support.records import (
    step_records,
    steps_from_records,
    steps_from_trace,
    without_home_path,
)

USERS = "Users"


def test_step_records_round_trip_and_drop_the_home_folder_name() -> None:
    all_steps = [ToolStep("Read", {"file_path": f"C:/{USERS}/someone/w/page.png"}, True, "cut reply")]

    all_records = step_records(all_steps)

    assert "someone" not in str(all_records)
    assert steps_from_records(all_records) == [ToolStep("Read", {"file_path": "<home>/w/page.png"}, True, "")]


def test_steps_from_trace_keeps_each_call_and_marks_none_failed() -> None:
    all_turns = [
        {"role": "user", "content": "ask"},
        {"role": "tool_call", "name": "Bash", "content": '{"command": "python -I topwords.py"}'},
        {"role": "tool_result", "content": "pipeline 7"},
        {"role": "assistant", "content": "done"},
    ]

    assert steps_from_trace(all_turns) == [ToolStep("Bash", {"command": "python -I topwords.py"}, False, "")]


def test_without_home_path_cuts_each_drive_and_posix_form_of_the_home_folder() -> None:
    row = {
        "final_text": f"wrote C:/{USERS}/someone/w/a.html",
        "steps": [{"input": {"command": f"rm /c/{USERS}/someone/AppData/x /mnt/c/{USERS}/someone/y"}}],
    }

    assert "someone" not in str(without_home_path(row))
    assert "<home>/AppData/x" in str(without_home_path(row))
