import json
from pathlib import Path

import regrade
from proof_eval_support.config.constants import CASES_FILE

CASE_BY_ID = {each_case["id"]: each_case for each_case in json.loads(CASES_FILE.read_text(encoding="utf-8"))}
WRITE_TURN = {"role": "tool_call", "name": "Write", "content": json.dumps({"file_path": "topwords.py", "content": "print(1)"})}
RUN_TURN = {"role": "tool_call", "name": "Bash", "content": json.dumps({"command": "python -I topwords.py"})}
STORED_ROW = {
    "prompt_id": "c03",
    "rep": 2,
    "final_text": "Output: pipeline 7, staging 6, rollback 4.",
    "grade": {"passed": 0, "built": 1, "ran": 0, "captured": 0, "opened": 0, "reported": 1},
    "meta": {"run_digest": "old"},
}


def test_regraded_row_reads_the_trace_of_a_row_without_steps_and_keeps_its_other_fields(tmp_path: Path) -> None:
    (tmp_path / "traces").mkdir()
    (tmp_path / "traces" / "c03_rep2.json").write_text(json.dumps([WRITE_TURN, RUN_TURN]), encoding="utf-8")

    new_row = regrade.regraded_row(tmp_path, STORED_ROW, CASE_BY_ID)

    assert new_row["grade"]["passed"] == 1
    assert new_row["final_text"] == STORED_ROW["final_text"]


def test_regraded_row_prefers_the_steps_stored_in_the_row(tmp_path: Path) -> None:
    row_with_steps = {
        **STORED_ROW,
        "steps": [
            {"name": "Write", "input": {"file_path": "topwords.py", "content": "x"}, "is_error": False},
            {"name": "Bash", "input": {"command": "python topwords.py"}, "is_error": True},
        ],
    }

    assert regrade.regraded_row(tmp_path, row_with_steps, CASE_BY_ID)["grade"]["ran"] == 0


def test_row_steps_reads_the_stored_steps_before_any_trace(tmp_path: Path) -> None:
    row_with_steps = {**STORED_ROW, "steps": [{"name": "Bash", "input": {"command": "ls"}, "is_error": False}]}

    assert [each_step.name for each_step in regrade.row_steps(tmp_path, row_with_steps)] == ["Bash"]
