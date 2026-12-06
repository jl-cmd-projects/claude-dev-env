"""Check the outcome grader: answer extraction, check commands, task validation and the CLI."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import grade
import pytest
from grade_support.config.constants import INVALID_INPUT_EXIT_CODE
from grade_support.tests.grading_helpers import (
    child_writable_directory,
    edit_task,
    grade_edit,
    python_check,
)

SCRIPT_PATH = Path(grade.__file__).resolve()
FENCE = "`" * 3


def answer_task(*all_accepted: str) -> dict[str, object]:
    return {"task_id": "locate-retry-budget", "kind": "answer", "prompt": "p", "accepted_answers": list(all_accepted)}


def grade_answer(final_message_text: str, *all_accepted: str) -> str:
    return grade.grade_trial(answer_task(*all_accepted), final_message_text, Path("."))


def is_process_alive(process_id: int) -> bool:
    status_path = Path(f"/proc/{process_id}/stat")
    try:
        status_text = status_path.read_text(encoding="utf-8")
    except OSError:
        return False
    return status_text.rsplit(")", 1)[1].split()[0] != "Z"


def test_answer_line_inside_earlier_fence_loses_to_final_line() -> None:
    final_message_text = f"Example output:\n{FENCE}\nANSWER: 7\n{FENCE}\nThe budget is set in one place.\nANSWER: 5"
    assert grade_answer(final_message_text, "5") == "pass"
    assert grade_answer(final_message_text, "7") == "fail"


def test_missing_answer_line_fails() -> None:
    assert grade_answer("The retry budget is 5.", "5") == "fail"


@pytest.mark.parametrize("final_message_text", ["ANSWER:   \t", "ANSWER: 5\nANSWER:  ", "ANSWER:\n5"])
def test_final_answer_line_with_only_whitespace_fails(final_message_text: str) -> None:
    assert grade_answer(final_message_text, "5") == "fail"


@pytest.mark.parametrize(
    ("final_message_text", "expected_outcome"),
    [
        ("ANSWER: 5", "pass"),
        ("ANSWER: 5.", "pass"),
        ("ANSWER:5", "pass"),
        ("ANSWER: 5.0", "fail"),
        ("ANSWER: 15", "fail"),
        ("ANSWER: 5 retries", "fail"),
        ("ANSWER: 5..", "fail"),
        ("answer: 5", "fail"),
        ("  ANSWER: 5", "fail"),
    ],
)
def test_numeric_answer_needs_equality(final_message_text: str, expected_outcome: str) -> None:
    assert grade_answer(final_message_text, "5") == expected_outcome


@pytest.mark.parametrize(
    ("final_message_text", "expected_outcome"),
    [
        ("ANSWER: `5`", "pass"),
        ('ANSWER: "5"', "pass"),
        ("ANSWER: '5'", "pass"),
        ("ANSWER: `5.`", "pass"),
        ("ANSWER: `5`.", "pass"),
        ("ANSWER: `5.`.", "fail"),
        ("ANSWER: ``5``", "fail"),
        ("ANSWER: `5'", "fail"),
        ('ANSWER: "5', "fail"),
    ],
)
def test_one_pair_of_quotes_or_backticks_is_stripped(final_message_text: str, expected_outcome: str) -> None:
    assert grade_answer(final_message_text, "5") == expected_outcome


@pytest.mark.parametrize(
    "final_message_text",
    ["ANSWER: MAX_RETRY_BUDGET", "ANSWER: max_retry_budget", "ANSWER: `Max_Retry_Budget`"],
)
def test_identifiers_compare_without_case(final_message_text: str) -> None:
    assert grade_answer(final_message_text, "max_retry_budget") == "pass"


def test_internal_whitespace_collapses_on_both_sides() -> None:
    assert grade_answer("ANSWER:  window   module \t size", "Window module size") == "pass"
    assert grade_answer("ANSWER: windowmodule size", "window module size") == "fail"


def test_crlf_message_text_passes() -> None:
    final_message_text = "Found it.\r\nANSWER: 5\r\n"
    assert grade_answer(final_message_text, "5") == "pass"
    assert grade_answer("ANSWER: 6\r\nANSWER: 5\r\n", "5") == "pass"


@pytest.mark.parametrize("separator", ["\u2028", "\u2029", "\x85", "\x0b", "\x0c", "\x1c", "\r"])
def test_separator_other_than_line_feed_cannot_add_an_answer_line(separator: str) -> None:
    assert grade_answer(f"ANSWER: 4{separator}ANSWER: 5", "5") == "fail"
    assert grade_answer(f"ANSWER: 4\nANSWER: 5{separator}", "4") == "fail"


def test_any_accepted_answer_passes() -> None:
    assert grade_answer("ANSWER: five", "5", "Five") == "pass"


def test_check_command_exit_zero_passes(tmp_path: Path) -> None:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "marker.py").write_text("MARKER = 1\n", encoding="utf-8")
    task = edit_task(python_check("import pathlib, sys; sys.exit(0 if pathlib.Path('pkg/marker.py').exists() else 1)"))
    assert grade_edit(task, tmp_path) == "pass"


def test_check_command_nonzero_exit_fails(tmp_path: Path) -> None:
    assert grade_edit(edit_task(python_check("raise SystemExit(3)")), tmp_path) == "fail"


def test_check_command_runs_under_grader_interpreter_with_reduced_environment(tmp_path: Path) -> None:
    report_path = child_writable_directory(tmp_path / "outbox") / "report.json"
    source = (
        f"import os, sys, pathlib; pathlib.Path({str(report_path)!r}).write_text("
        "__import__('json').dumps([sys.executable, sorted(os.environ)]))"
    )
    assert grade_edit(edit_task(python_check(source)), tmp_path) == "pass"
    interpreter_path, all_environment_names = json.loads(report_path.read_text(encoding="utf-8"))
    assert interpreter_path == sys.executable
    assert set(all_environment_names) - {"LC_CTYPE"} == {"PATH", "PYTHONDONTWRITEBYTECODE", "TEMP", "TMP"}


def test_missing_executable_fails(tmp_path: Path) -> None:
    assert grade_edit(edit_task(["no-such-program-for-grading"]), tmp_path) == "fail"


def test_missing_workspace_fails(tmp_path: Path) -> None:
    assert grade_edit(edit_task(python_check("pass")), tmp_path / "absent") == "fail"


def test_check_command_writing_outside_workspace_is_refused_on_windows_and_keeps_the_grader_rights_elsewhere(
    tmp_path: Path,
) -> None:
    workspace_path = tmp_path / "workspace"
    workspace_path.mkdir()
    outside_path = tmp_path / "outside.txt"
    source = f"import pathlib; pathlib.Path({str(outside_path)!r}).write_text('escaped')"
    outcome = grade_edit(edit_task(python_check(source)), workspace_path)
    if sys.platform == "win32":
        assert outcome == "fail"
        assert not outside_path.exists()
        return
    assert outcome == "pass"
    assert outside_path.read_text(encoding="utf-8") == "escaped"
    assert "Linux child keeps the grader's write rights" in " ".join((grade.__doc__ or "").split())


def test_hanging_check_command_fails_and_leaves_no_process(tmp_path: Path) -> None:
    pids_path = child_writable_directory(tmp_path / "outbox") / "pids.txt"
    source = (
        "import pathlib, subprocess, sys, time;"
        "helper = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']);"
        f"pathlib.Path({str(pids_path)!r}).write_text(f'{{helper.pid}} {{__import__(\"os\").getpid()}}');"
        "time.sleep(60)"
    )
    started_at = time.monotonic()
    outcome = grade_edit(edit_task(python_check(source)), tmp_path, timeout_seconds=2)
    assert outcome == "fail"
    assert time.monotonic() - started_at < 30
    all_process_ids = [int(each_text) for each_text in pids_path.read_text(encoding="utf-8").split()]
    deadline = time.monotonic() + 5
    while any(is_process_alive(each_id) for each_id in all_process_ids) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not any(is_process_alive(each_id) for each_id in all_process_ids)


def test_background_child_of_passing_check_is_stopped(tmp_path: Path) -> None:
    pids_path = child_writable_directory(tmp_path / "outbox") / "pids.txt"
    source = (
        "import pathlib, subprocess, sys;"
        "helper = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']);"
        f"pathlib.Path({str(pids_path)!r}).write_text(str(helper.pid))"
    )
    assert grade_edit(edit_task(python_check(source)), tmp_path) == "pass"
    helper_id = int(pids_path.read_text(encoding="utf-8"))
    deadline = time.monotonic() + 5
    while is_process_alive(helper_id) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not is_process_alive(helper_id)


@pytest.mark.parametrize(
    "task",
    [
        {"task_id": "x", "kind": "essay", "prompt": "p"},
        {"task_id": "x", "prompt": "p"},
        answer_task(),
        {"task_id": "x", "kind": "answer", "prompt": "p", "accepted_answers": "5"},
        {"task_id": "x", "kind": "answer", "prompt": "p", "accepted_answers": [5]},
        answer_task("``"),
        edit_task("python -m pytest"),
        edit_task([]),
        edit_task(["python", 3]),
        edit_task(["/bin/sh", "-c", "exit 0"]),
        edit_task(["python -m pytest -q"]),
        edit_task(["pytest;rm"]),
        edit_task(["$(id)"]),
        "not a task",
    ],
)
def test_invalid_task_raises(task: object) -> None:
    with pytest.raises(grade.GradeInputRunFatal):
        grade.grade_trial(task, "ANSWER: 5", Path("."))


def test_interpreter_absolute_path_is_accepted(tmp_path: Path) -> None:
    assert grade_edit(edit_task([sys.executable, "-c", "pass"]), tmp_path) == "pass"


def test_interpreter_path_with_windows_characters_is_accepted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_directory = tmp_path / "Program Files" / "Python 3.13 (x86)"
    install_directory.mkdir(parents=True)
    interpreter_link = install_directory / "python.exe"
    try:
        interpreter_link.symlink_to(sys.executable)
    except OSError:
        pytest.skip("this host cannot create a symbolic link")
    monkeypatch.setattr(sys, "executable", str(interpreter_link))
    workspace_path = tmp_path / "workspace"
    workspace_path.mkdir()
    assert grade_edit(edit_task([str(interpreter_link), "-c", "pass"]), workspace_path) == "pass"


def test_other_absolute_program_with_windows_characters_is_refused(tmp_path: Path) -> None:
    with pytest.raises(grade.GradeInputRunFatal):
        grade_edit(edit_task([str(tmp_path / "Program Files" / "C:\\tool.exe")]), tmp_path)


def test_invalid_input_is_a_value_error() -> None:
    assert issubclass(grade.GradeInputRunFatal, ValueError)


def write_tasks(tmp_path: Path, tasks_text: str) -> Path:
    tasks_path = tmp_path / "tasks.json"
    tasks_path.write_text(tasks_text, encoding="utf-8")
    return tasks_path


def run_cli(tasks_path: Path, task_id: str, final_message_path: Path, workspace_path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--tasks",
            str(tasks_path),
            "--task-id",
            task_id,
            "--final-message",
            str(final_message_path),
            "--workspace",
            str(workspace_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def cli_inputs(tmp_path: Path) -> tuple[Path, Path]:
    tasks_path = write_tasks(
        tmp_path,
        json.dumps({"tasks": [answer_task("5"), edit_task(["python", "-c", "raise SystemExit(1)"])], "production_paths": ["pkg"]}),
    )
    final_message_path = tmp_path / "final.txt"
    final_message_path.write_bytes(b"Done.\r\nANSWER: `5`.\r\n")
    return tasks_path, final_message_path


def test_load_production_paths_reads_the_top_level_list(cli_inputs: tuple[Path, Path], tmp_path: Path) -> None:
    tasks_path, _ = cli_inputs
    assert grade.load_production_paths(tasks_path) == ("pkg",)
    with pytest.raises(grade.GradeInputRunFatal, match="production_paths"):
        grade.load_production_paths(write_tasks(tmp_path, json.dumps({"tasks": []})))


def test_load_task_returns_the_named_task(cli_inputs: tuple[Path, Path]) -> None:
    tasks_path, _ = cli_inputs
    assert grade.load_task(tasks_path, "locate-retry-budget") == answer_task("5")
    with pytest.raises(grade.GradeInputRunFatal, match="appears 0 times"):
        grade.load_task(tasks_path, "no-such-task")


@pytest.mark.parametrize(("task_id", "expected_outcome"), [("locate-retry-budget", "pass"), ("fix-off-by-one", "fail")])
def test_cli_prints_outcome_and_exits_zero(
    tmp_path: Path, cli_inputs: tuple[Path, Path], task_id: str, expected_outcome: str
) -> None:
    tasks_path, final_message_path = cli_inputs
    completed = run_cli(tasks_path, task_id, final_message_path, tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == f"{expected_outcome}\n"


@pytest.mark.parametrize(
    "tasks_text",
    [
        '{"tasks": [{"task_id": "x", "task_id": "y", "kind": "answer", "prompt": "p", "accepted_answers": ["5"]}]}',
        "{not json",
        '{"tasks": {}}',
        '{"other": []}',
        json.dumps({"tasks": [{"task_id": "locate-retry-budget", "kind": "riddle", "prompt": "p"}]}),
        json.dumps({"tasks": [answer_task("5"), answer_task("6")]}),
        json.dumps({"tasks": [edit_task("make test")], "production_paths": ["pkg"]}),
        json.dumps({"tasks": [edit_task(["python", "-c", "pass"])]}),
        json.dumps({"tasks": [edit_task(["python", "-c", "pass"])], "production_paths": ["../pkg"]}),
    ],
)
def test_cli_rejects_invalid_tasks_file(tmp_path: Path, tasks_text: str) -> None:
    final_message_path = tmp_path / "final.txt"
    final_message_path.write_text("ANSWER: 5", encoding="utf-8")
    task_id = "fix-off-by-one" if '"edit"' in tasks_text else "locate-retry-budget"
    completed = run_cli(write_tasks(tmp_path, tasks_text), task_id, final_message_path, tmp_path)
    assert completed.returncode == INVALID_INPUT_EXIT_CODE
    assert completed.stdout == ""
    assert "Traceback" not in completed.stderr


@pytest.mark.parametrize("missing_input", ["task", "tasks file", "final message", "workspace"])
def test_cli_rejects_missing_input(tmp_path: Path, cli_inputs: tuple[Path, Path], missing_input: str) -> None:
    tasks_path, final_message_path = cli_inputs
    task_id = "locate-retry-budget"
    workspace_path = tmp_path
    if missing_input == "task":
        task_id = "no-such-task"
    if missing_input == "tasks file":
        tasks_path = tmp_path / "absent.json"
    if missing_input == "final message":
        final_message_path = tmp_path / "absent.txt"
    if missing_input == "workspace":
        workspace_path = tmp_path / "absent"
    completed = run_cli(tasks_path, task_id, final_message_path, workspace_path)
    assert completed.returncode == INVALID_INPUT_EXIT_CODE
    assert completed.stdout == ""
    assert "Traceback" not in completed.stderr


def test_cli_rejects_final_message_that_is_not_utf8(tmp_path: Path, cli_inputs: tuple[Path, Path]) -> None:
    tasks_path, final_message_path = cli_inputs
    final_message_path.write_bytes(b"ANSWER: \xff")
    completed = run_cli(tasks_path, "locate-retry-budget", final_message_path, tmp_path)
    assert completed.returncode == INVALID_INPUT_EXIT_CODE
    assert "Traceback" not in completed.stderr
