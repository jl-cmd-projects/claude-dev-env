"""End-to-end tests for the agent status refresh Stop gate, run through the hook script."""

from __future__ import annotations

import builtins
import importlib.util
import io
import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from stop_note_test_support import take_stop_finding

pytestmark = pytest.mark.usefixtures("isolated_notes")

_BLOCKING_DIRECTORY = Path(__file__).resolve().parent
HOOK_SCRIPT = _BLOCKING_DIRECTORY / "agent_status_refresh_stop_gate.py"
_hook_specification = importlib.util.spec_from_file_location("agent_status_refresh_stop_gate", HOOK_SCRIPT)
gate_module = importlib.util.module_from_spec(_hook_specification)
_hook_specification.loader.exec_module(gate_module)
HOOKS_CONFIGURATION = _BLOCKING_DIRECTORY.parent / "hooks.json"
SCRIPT_COMMAND = "python3 ${CLAUDE_PLUGIN_ROOT}/hooks/blocking/agent_status_refresh_stop_gate.py"
SESSION_ID = "status-session"
GATE_RULE = "agent_status_refresh_stop_gate"
PAGE_URL = "https://claude.ai/artifact/exampleStatusPage"
HEARTBEAT_SECONDS = 3600
INIT_COMMAND = (
    'node "$HOME/.claude/skills/agent-status-page/status_update.mjs" --state run.json '
    '--title "Tree size cut" --heartbeat 3600 init "plan|Plan the work|600" "build|Build it"'
)


def _tool_call(call_id: str, tool_name: str, tool_input: dict[str, object]) -> list[dict[str, object]]:
    return [
        {
            "type": "assistant",
            "message": {
                "content": [{"type": "tool_use", "id": call_id, "name": tool_name, "input": tool_input}]
            },
        },
        {
            "type": "user",
            "message": {"content": [{"type": "tool_result", "tool_use_id": call_id, "content": "ok"}]},
        },
    ]


def _failed(all_records: list[dict[str, object]]) -> list[dict[str, object]]:
    all_records[1]["message"]["content"][0]["is_error"] = True
    return all_records


def _init_call(call_id: str = "toolu_init") -> list[dict[str, object]]:
    return _tool_call(call_id, "Bash", {"command": INIT_COMMAND})


def _write_call(state_path: Path, call_id: str = "toolu_write") -> list[dict[str, object]]:
    return _tool_call(
        call_id,
        "ArtifactData",
        {
            "action": "set",
            "url": PAGE_URL,
            "collection": "status",
            "doc_id": "current",
            "file_path": str(state_path),
        },
    )


def _batch_write_call(
    state_path: Path, call_id: str = "toolu_batch"
) -> list[dict[str, object]]:
    all_writes = [
        {
            "op": "set",
            "collection": "status",
            "doc_id": "current",
            "file_path": str(state_path),
        },
        {"op": "set", "collection": "status", "doc_id": "watchdog", "data": {"checked": True}},
    ]
    return _tool_call(
        call_id, "ArtifactData", {"action": "batch", "url": PAGE_URL, "writes": all_writes}
    )


def _status_update_call(
    state_path: Path | str, arguments_text: str, prefix: str = "", call_id: str = "toolu_update"
) -> list[dict[str, object]]:
    state_text = state_path.as_posix() if isinstance(state_path, Path) else state_path
    command = (
        f'{prefix}node "$HOME/.claude/skills/agent-status-page/status_update.mjs" '
        f"--state {state_text} {arguments_text}"
    )
    return _tool_call(call_id, "Bash", {"command": command})


def _schedule_call(
    call_id: str = "toolu_cron", tool_name: str = "CronCreate"
) -> list[dict[str, object]]:
    return _tool_call(call_id, tool_name, {"cron": "4,34 * * * *", "cronExpression": "4,34 * * * *", "prompt": "Refresh the status page"})


def _state_file(tmp_path: Path, all_task_states: list[str], file_name: str = "run.json") -> Path:
    state_path = tmp_path / file_name
    status = {
        "schema": "agent-status/1",
        "title": "Tree size cut",
        "heartbeat_seconds": HEARTBEAT_SECONDS,
        "tasks": [
            {"id": f"task{each_index}", "title": f"Task {each_index}", "state": each_state}
            for each_index, each_state in enumerate(all_task_states)
        ],
    }
    state_path.write_text(json.dumps(status), encoding="utf-8")
    return state_path


def _run_gate(
    tmp_path: Path,
    all_records: list[dict[str, object]],
    stop_hook_active: bool = False,
) -> subprocess.CompletedProcess[str]:
    return _run_gate_in(tmp_path, all_records, str(tmp_path), stop_hook_active)


def _write_transcript(tmp_path: Path, all_records: list[dict[str, object]]) -> Path:
    transcript_path = tmp_path / "transcript.jsonl"
    transcript_path.write_text(
        "".join(json.dumps(each_record) + "\n" for each_record in all_records), encoding="utf-8"
    )
    return transcript_path


def _stop_payload(
    transcript_path: Path, session_directory: str, stop_hook_active: bool = False
) -> dict[str, object]:
    return {
        "hook_event_name": "Stop",
        "session_id": SESSION_ID,
        "transcript_path": str(transcript_path),
        "stop_hook_active": stop_hook_active,
        "cwd": session_directory,
    }


def _run_gate_in(
    tmp_path: Path,
    all_records: list[dict[str, object]],
    session_directory: str,
    stop_hook_active: bool = False,
) -> subprocess.CompletedProcess[str]:
    payload = _stop_payload(_write_transcript(tmp_path, all_records), session_directory, stop_hook_active)
    return subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )


def _assert_held(completed: subprocess.CompletedProcess[str]) -> str:
    assert (completed.returncode, completed.stdout, completed.stderr) == (0, "", "")
    finding = take_stop_finding(SESSION_ID, GATE_RULE)
    assert finding is not None
    return finding


def _assert_quiet(completed: subprocess.CompletedProcess[str]) -> None:
    assert completed.returncode == 0
    assert completed.stdout == ""
    assert take_stop_finding(SESSION_ID, GATE_RULE) is None


def test_should_hold_a_session_that_started_a_status_page_and_scheduled_no_refresh(
    tmp_path: Path,
) -> None:
    state_path = _state_file(tmp_path, ["done", "active", "todo"])

    completed = _run_gate(tmp_path, _init_call() + _write_call(state_path))

    finding = _assert_held(completed)
    assert "no timed refresh" in finding
    assert "every 30 minutes" in finding
    assert "half of heartbeat_seconds" in finding
    assert "finish the run" in finding


def test_should_stay_quiet_once_a_scheduling_call_follows_the_status_start(tmp_path: Path) -> None:
    state_path = _state_file(tmp_path, ["done", "active", "todo"])

    _assert_quiet(_run_gate(tmp_path, _init_call() + _write_call(state_path) + _schedule_call()))


@pytest.mark.parametrize("tool_name", ["ScheduleWakeup", "mcp__scheduled-tasks__create_scheduled_task"])
def test_should_count_each_scheduling_tool(tmp_path: Path, tool_name: str) -> None:
    state_path = _state_file(tmp_path, ["active"])

    _assert_quiet(
        _run_gate(tmp_path, _init_call() + _write_call(state_path) + _schedule_call(tool_name=tool_name))
    )


def test_should_hold_when_the_scheduling_call_failed(tmp_path: Path) -> None:
    state_path = _state_file(tmp_path, ["active"])

    completed = _run_gate(
        tmp_path, _init_call() + _write_call(state_path) + _failed(_schedule_call())
    )

    _assert_held(completed)


def test_should_hold_when_the_scheduling_call_came_before_the_last_status_start(
    tmp_path: Path,
) -> None:
    state_path = _state_file(tmp_path, ["active"])

    completed = _run_gate(
        tmp_path, _schedule_call() + _init_call() + _write_call(state_path)
    )

    _assert_held(completed)


def test_should_stay_quiet_in_a_session_that_only_refreshes_an_existing_status_page(
    tmp_path: Path,
) -> None:
    state_path = _state_file(tmp_path, ["active"])

    _assert_quiet(_run_gate(tmp_path, _write_call(state_path)))
    _assert_quiet(_run_gate(tmp_path, _status_update_call(state_path, "heartbeat")))


def test_should_stay_quiet_when_every_task_is_done_or_skipped(tmp_path: Path) -> None:
    state_path = _state_file(tmp_path, ["done", "skipped", "done"])

    _assert_quiet(_run_gate(tmp_path, _init_call() + _write_call(state_path)))


def test_should_read_the_last_status_from_a_batch_write(tmp_path: Path) -> None:
    open_path = _state_file(tmp_path, ["active"], "open.json")
    done_path = _state_file(tmp_path, ["done", "skipped"], "done.json")

    _assert_quiet(
        _run_gate(tmp_path, _init_call() + _write_call(open_path) + _batch_write_call(done_path))
    )
    _assert_held(_run_gate(tmp_path, _init_call() + _batch_write_call(open_path)))


def test_should_stay_quiet_when_status_update_wrote_a_finished_run(tmp_path: Path) -> None:
    state_path = _state_file(tmp_path, ["done", "done"])

    _assert_quiet(_run_gate(tmp_path, _init_call() + _status_update_call(state_path, "heartbeat")))


def test_should_hold_when_status_update_left_a_task_open(tmp_path: Path) -> None:
    state_path = _state_file(tmp_path, ["done", "active"])

    _assert_held(_run_gate(tmp_path, _init_call() + _status_update_call(state_path, "heartbeat")))


def test_should_stay_quiet_when_the_last_status_file_is_gone(tmp_path: Path) -> None:
    state_path = tmp_path / "removed.json"

    _assert_quiet(_run_gate(tmp_path, _init_call() + _write_call(state_path)))


def test_should_hold_when_only_a_one_shot_wake_came_before_the_last_status_write(
    tmp_path: Path,
) -> None:
    state_path = _state_file(tmp_path, ["active"])

    completed = _run_gate(
        tmp_path,
        _init_call() + _schedule_call(tool_name="ScheduleWakeup") + _write_call(state_path),
    )

    _assert_held(completed)


def test_should_hold_when_a_cron_that_fires_once_came_before_the_last_status_write(
    tmp_path: Path,
) -> None:
    state_path = _state_file(tmp_path, ["active"])
    once_call = _schedule_call()
    once_call[0]["message"]["content"][0]["input"]["recurring"] = False

    _assert_held(_run_gate(tmp_path, _init_call() + once_call + _write_call(state_path)))


def test_should_stay_quiet_when_a_recurring_cron_came_before_the_last_status_write(
    tmp_path: Path,
) -> None:
    state_path = _state_file(tmp_path, ["active"])

    _assert_quiet(_run_gate(tmp_path, _init_call() + _schedule_call() + _write_call(state_path)))


def test_should_not_open_a_status_path_outside_the_session_directory(tmp_path: Path) -> None:
    session_directory = tmp_path / "session"
    session_directory.mkdir()
    outside_path = _state_file(tmp_path, ["active"], "outside.json")
    inside_path = _state_file(session_directory, ["active"], "inside.json")
    payload_cwd = str(session_directory)

    outside_run = _run_gate_in(tmp_path, _init_call() + _write_call(outside_path), payload_cwd)
    _assert_quiet(outside_run)

    inside_run = _run_gate_in(tmp_path, _init_call() + _write_call(inside_path), payload_cwd)

    _assert_held(inside_run)


ALL_UNOPENED_PATHS = [
    "\\\\192.0.2.9\\share\\run.json",
    "\\/192.0.2.9\\share\\run.json",
    "/\\192.0.2.9\\share\\run.json",
    "//192.0.2.9/share/run.json",
    "\\\\?\\UNC\\192.0.2.9\\share\\run.json",
    "\\\\.\\pipe\\run",
    "../outside.json",
    "sub/../../outside.json",
]
ALL_WATCHED_FILESYSTEM_CALLS = (
    (builtins, "open"),
    (io, "open"),
    (os, "stat"),
    (os, "lstat"),
    (os, "scandir"),
    (os, "listdir"),
    (os.path, "realpath"),
    (os.path, "exists"),
    (os.path, "isfile"),
    (os.path, "isdir"),
)


def _unopened_path_routes(unopened_path: str) -> list[list[dict[str, object]]]:
    write_call = _tool_call(
        "toolu_net",
        "ArtifactData",
        {"action": "set", "collection": "status", "doc_id": "current", "file_path": unopened_path},
    )
    return [
        _init_call() + write_call,
        _init_call() + _status_update_call(unopened_path, "heartbeat"),
        _init_call()
        + _status_update_call("run.json", "heartbeat", prefix=f'cd "{unopened_path}" && '),
    ]


def _recording(
    original_call: Callable[..., object], all_touched_paths: list[str]
) -> Callable[..., object]:
    def record_then_call(path: object = None, *arguments: object, **keyword_arguments: object) -> object:
        if isinstance(path, (str, bytes, os.PathLike)):
            all_touched_paths.append(os.fsdecode(path))
        return original_call(path, *arguments, **keyword_arguments)

    return record_then_call


@pytest.mark.parametrize("unopened_path", ALL_UNOPENED_PATHS)
def test_should_not_open_a_network_device_or_outside_path(
    tmp_path: Path, unopened_path: str
) -> None:
    session_directory = tmp_path / "session"
    session_directory.mkdir()
    _state_file(tmp_path, ["active"], "outside.json")
    for each_records in _unopened_path_routes(unopened_path):
        transcript_path = _write_transcript(tmp_path, each_records)
        payload = _stop_payload(transcript_path, str(session_directory))
        all_touched_paths: list[str] = []
        with pytest.MonkeyPatch.context() as patch:
            for each_owner, each_name in ALL_WATCHED_FILESYSTEM_CALLS:
                patch.setattr(
                    each_owner, each_name, _recording(getattr(each_owner, each_name), all_touched_paths)
                )
            hold_reason = gate_module.hold_reason_for_stop(payload)

        all_other_paths = [each for each in all_touched_paths if each != str(transcript_path)]
        assert hold_reason is None
        assert all_other_paths == []
        _assert_quiet(_run_gate_in(tmp_path, each_records, str(session_directory)))


def test_should_ignore_a_status_write_whose_call_failed(tmp_path: Path) -> None:
    open_path = _state_file(tmp_path, ["active"], "open.json")
    done_path = _state_file(tmp_path, ["done"], "done.json")

    completed = _run_gate(
        tmp_path,
        _init_call() + _write_call(open_path) + _failed(_write_call(done_path, "toolu_failed")),
    )

    _assert_held(completed)


def test_should_not_take_a_task_id_or_option_value_named_init_for_the_init_command(
    tmp_path: Path,
) -> None:
    state_path = _state_file(tmp_path, ["active"])
    all_records = (
        _init_call()
        + _schedule_call()
        + _status_update_call(state_path, "start init")
        + _status_update_call(state_path, "--activity init heartbeat", call_id="toolu_option")
    )

    _assert_quiet(_run_gate(tmp_path, all_records))


def test_should_not_count_a_shell_call_that_only_names_the_script(tmp_path: Path) -> None:
    state_path = _state_file(tmp_path, ["active"])
    read_call = _tool_call(
        "toolu_cat", "Bash", {"command": 'cat "$HOME/.claude/skills/agent-status-page/status_update.mjs"'}
    )

    _assert_held(_run_gate(tmp_path, _init_call() + _write_call(state_path) + read_call))


def test_should_follow_a_cd_before_a_relative_status_file(tmp_path: Path) -> None:
    (tmp_path / "work").mkdir()
    _state_file(tmp_path / "work", ["active"])
    done_path = _state_file(tmp_path / "work", ["done"], "finished.json")

    held = _run_gate(
        tmp_path, _init_call() + _status_update_call("run.json", "heartbeat", prefix="cd work && ")
    )
    quiet = _run_gate(
        tmp_path,
        _init_call() + _status_update_call(done_path.name, "heartbeat", prefix="cd work && "),
    )

    _assert_held(held)
    _assert_quiet(quiet)


@pytest.mark.parametrize(
    "task_input", [{"fireAt": "2026-12-20T10:00:00-08:00"}, {}], ids=["fires_once", "ad_hoc"]
)
def test_should_hold_when_the_scheduled_task_never_refreshes_repeatedly(
    tmp_path: Path, task_input: dict[str, object]
) -> None:
    state_path = _state_file(tmp_path, ["active"])
    task_call = _tool_call(
        "toolu_task", "mcp__scheduled-tasks__create_scheduled_task", {"taskId": "refresh", **task_input}
    )

    _assert_held(_run_gate(tmp_path, _init_call() + task_call + _write_call(state_path)))


def test_should_stay_quiet_for_a_scheduled_task_with_a_cron_expression(tmp_path: Path) -> None:
    state_path = _state_file(tmp_path, ["active"])
    task_call = _tool_call(
        "toolu_task",
        "mcp__scheduled-tasks__create_scheduled_task",
        {"taskId": "refresh", "cronExpression": "*/15 * * * *"},
    )

    _assert_quiet(_run_gate(tmp_path, _init_call() + task_call + _write_call(state_path)))


def test_should_stay_quiet_in_a_session_that_never_touched_a_status_page(tmp_path: Path) -> None:
    all_records = _tool_call("toolu_list", "Bash", {"command": "ls -la"})

    _assert_quiet(_run_gate(tmp_path, all_records))


def test_should_stay_quiet_once_a_stop_hook_already_held_the_turn(tmp_path: Path) -> None:
    state_path = _state_file(tmp_path, ["active"])

    _assert_quiet(
        _run_gate(tmp_path, _init_call() + _write_call(state_path), stop_hook_active=True)
    )


def test_should_stay_quiet_when_the_transcript_cannot_be_read(tmp_path: Path) -> None:
    payload = {
        "hook_event_name": "Stop",
        "session_id": SESSION_ID,
        "transcript_path": str(tmp_path / "missing.jsonl"),
    }

    completed = subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )

    _assert_quiet(completed)


def test_should_register_on_stop() -> None:
    registrations = json.loads(HOOKS_CONFIGURATION.read_text(encoding="utf-8-sig"))["hooks"]
    all_stop_commands = [
        each_hook["command"]
        for each_group in registrations["Stop"]
        for each_hook in each_group["hooks"]
    ]

    assert SCRIPT_COMMAND in all_stop_commands
