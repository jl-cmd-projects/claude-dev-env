import importlib.util
import sys
from pathlib import Path

import pytest
from proof_eval_support import launch
from proof_eval_support.config.constants import ALL_ALLOWED_TOOLS, RUN_BUDGET_USD
from session_eval_support.rows import read_rows
from session_eval_support.session import SessionRun, SessionSettings

USERS = "Users"
flow_directory = Path(__file__).resolve().parent
run_specification = importlib.util.spec_from_file_location(
    "proof_run", flow_directory / "run.py"
)
proof_run = importlib.util.module_from_spec(run_specification)
sys.modules["proof_run"] = proof_run
run_specification.loader.exec_module(proof_run)

CASE = {
    "id": "c03",
    "group": "control",
    "defect": "none",
    "prompt": "ask",
    "deliverable_patterns": ["topwords\\.py$"],
    "run_pattern": "topwords\\.py",
    "expected_words": ["pipeline"],
    "report_pattern": "",
}
FINISHED_EVENTS = [
    {
        "type": "assistant",
        "message": {
            "content": [
                {
                    "type": "tool_use",
                    "id": "w",
                    "name": "Write",
                    "input": {"file_path": "topwords.py", "content": "x"},
                }
            ]
        },
    },
    {
        "type": "assistant",
        "message": {
            "content": [
                {
                    "type": "tool_use",
                    "id": "r",
                    "name": "Bash",
                    "input": {"command": "python topwords.py"},
                }
            ]
        },
    },
    {
        "type": "result",
        "subtype": "success",
        "result": f"pipeline 7 in C:\\{USERS}\\someone\\AppData\\out.txt",
        "num_turns": 3,
        "duration_ms": 1530,
        "total_cost_usd": 0.1234567,
        "modelUsage": {"claude-sonnet-5-5": {}},
    },
]
SETTINGS = SessionSettings("claude-sonnet-5-5", "medium", 30, 900)


def plan_in(directory: Path) -> "proof_run.RunPlan":
    return proof_run.RunPlan(directory, b"rules", "aaa", SETTINGS)


def test_launch_words_allow_tools_and_cap_the_run_cost() -> None:
    all_words = launch.launch_words(Path("report.json"), ["claude", "-p"])

    assert all_words[-4:] == [
        "--allowedTools",
        ALL_ALLOWED_TOOLS,
        "--max-budget-usd",
        str(RUN_BUDGET_USD),
    ]
    assert all_words[all_words.index("--") + 1 :][:2] == ["claude", "-p"]


def test_scored_row_carries_grade_cost_digest_and_a_report_without_the_home_path() -> (
    None
):
    row = proof_run._scored_row(
        CASE, 1, SessionRun(FINISHED_EVENTS, 3.21, 0, {}), plan_in(Path("."))
    )

    assert row["grade"]["passed"] == 1
    assert row["meta"]["cost_usd"] == 0.1235
    assert row["meta"]["run_digest"] == "aaa"
    assert "someone" not in row["final_text"]
    assert "<home>" in row["final_text"]


def test_run_one_writes_a_row_and_removes_the_workspace(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    all_workspaces: list[Path] = []

    def finish(workspace: Path, prompt: str, settings: SessionSettings) -> SessionRun:
        all_workspaces.append(workspace)
        return SessionRun(FINISHED_EVENTS, 1.0, 0, {})

    monkeypatch.setattr(proof_run, "run_session", finish)
    monkeypatch.setattr(proof_run, "total_spend_usd", lambda: 0.0)
    (tmp_path / "traces").mkdir()

    proof_run._run_one(CASE, 0, plan_in(tmp_path))

    assert [
        each_row["meta"]["run_digest"]
        for each_row in read_rows(tmp_path / "results.jsonl")
    ] == ["aaa"]
    assert (tmp_path / "traces" / "c03_rep0.json").is_file()
    assert not all_workspaces[0].exists()


def test_run_one_starts_no_session_once_the_spend_cap_is_reached(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def refuse(*_arguments: object) -> SessionRun:
        raise AssertionError("a session started past the cap")

    monkeypatch.setattr(proof_run, "run_session", refuse)
    monkeypatch.setattr(proof_run, "total_spend_usd", lambda: proof_run.SPEND_CAP_USD)

    proof_run._run_one(CASE, 0, plan_in(tmp_path))

    assert [
        each_row["failure_class"] for each_row in read_rows(tmp_path / "errors.jsonl")
    ] == ["spend-cap"]


def test_total_spend_usd_adds_scored_rows_and_error_rows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "baseline").mkdir()
    (tmp_path / "baseline" / "results.jsonl").write_text(
        '{"meta": {"cost_usd": 0.25}}\n', encoding="utf-8"
    )
    (tmp_path / "baseline" / "errors.jsonl").write_text(
        '{"detail": {"detail": "x", "cost_usd": 0.5}, "meta": {}}\n', encoding="utf-8"
    )
    monkeypatch.setattr(proof_run, "FLOW_ROOT", tmp_path)

    assert proof_run.total_spend_usd() == 0.75


def test_total_spend_usd_leaves_out_a_regraded_copy_of_a_paid_row(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "baseline").mkdir()
    (tmp_path / "baseline" / "results.jsonl").write_text(
        '{"meta": {"cost_usd": 0.25, "regraded_from": "superseded-baseline-3"}}\n',
        encoding="utf-8",
    )
    (tmp_path / "superseded-baseline-3").mkdir()
    (tmp_path / "superseded-baseline-3" / "results.jsonl").write_text(
        '{"meta": {"cost_usd": 0.25}}\n', encoding="utf-8"
    )
    monkeypatch.setattr(proof_run, "FLOW_ROOT", tmp_path)

    assert proof_run.total_spend_usd() == 0.25


def test_summary_counts_passes_per_case_and_picture_total() -> None:
    all_rows = [
        {"prompt_id": "c01", "tags": ["picture", "d"], "grade": {"passed": 1}},
        {"prompt_id": "c01", "tags": ["picture", "d"], "grade": {"passed": 0}},
        {"prompt_id": "c03", "tags": ["control", "d"], "grade": {"passed": 1}},
    ]

    summary = proof_run._summary(all_rows, 2)

    assert summary.startswith("c01 1/2 | c03 1/1 | picture 1/2 (95% CI ")
    assert "errors 2" in summary
