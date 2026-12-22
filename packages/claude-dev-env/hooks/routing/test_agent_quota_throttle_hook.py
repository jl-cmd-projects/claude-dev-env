import importlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOK_SCRIPT = Path(__file__).resolve().parent / "agent_quota_throttle_hook.py"
USAGE_PACE_SCRIPT = Path(__file__).resolve().parent / "usage_pace.py"
FIVE_HOUR_RESET = "2026-12-10T05:00:00+00:00"
WEEKLY_RESET = "2026-12-14T00:00:00+00:00"
NOW_AT_60_PERCENT_ELAPSED = "2026-12-10T03:00:00+00:00"
NOW_AT_20_PERCENT_ELAPSED = "2026-12-10T01:00:00+00:00"
NOW_AT_5_PERCENT_ELAPSED = "2026-12-10T00:15:00+00:00"
THREE_LIVE = [("launch", "a1"), ("launch", "a2"), ("launch", "a3")]
FOUR_LIVE = [*THREE_LIVE, ("launch", "a4")]
ALL_SCRUBBED_ENV_NAMES = frozenset(
    {"ANTIGRAVITY_HOOK_BRIDGE", "CLAUDE_CODE_REMOTE", "CLAUDE_AGENT_QUOTA_CLOUD_FALLBACK_ENABLED"}
)
CLOUD_SESSION_ENV = {"CLAUDE_CODE_REMOTE": "true"}


def _usage_payload(five_hour_used: float, weekly_used: float = 10.0) -> dict[str, object]:
    return {
        "five_hour": {"utilization": five_hour_used, "resets_at": FIVE_HOUR_RESET},
        "seven_day": {"utilization": weekly_used, "resets_at": WEEKLY_RESET},
    }


def _launch_record(agent_id: str) -> dict[str, object]:
    return {
        "type": "user",
        "isSidechain": False,
        "message": {"role": "user", "content": [{"type": "tool_result", "content": "Async agent launched successfully."}]},
        "toolUseResult": {"isAsync": True, "status": "async_launched", "agentId": agent_id},
    }


def _end_record(agent_id: str) -> dict[str, object]:
    notification = "\n".join(
        ["<task-notification>", f"<task-id>{agent_id}</task-id>", "<status>completed</status>", "</task-notification>"]
    )
    return {"type": "user", "isSidechain": False, "message": {"role": "user", "content": notification}}


def _resume_record(agent_id: str) -> dict[str, object]:
    send_message = {"type": "tool_use", "name": "SendMessage", "input": {"to": agent_id, "message": "go on"}}
    return {"type": "assistant", "isSidechain": False, "message": {"role": "assistant", "content": [send_message]}}


ALL_RECORD_BUILDERS_BY_EVENT_KIND = {"launch": _launch_record, "end": _end_record, "resume": _resume_record}


def _transcript_records(all_events: list[tuple[str, str]]) -> list[dict[str, object]]:
    return [ALL_RECORD_BUILDERS_BY_EVENT_KIND[each_kind](each_agent_id) for each_kind, each_agent_id in all_events]


def _run_hook(
    tmp_path: Path,
    usage_payload: object,
    now: str,
    all_events: list[tuple[str, str]],
    *,
    all_extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    payload_path = tmp_path / "usage.json"
    if usage_payload is not None:
        payload_path.write_text(json.dumps(usage_payload), encoding="utf-8")
    pace_script = tmp_path / "recorded_usage_pace.py"
    pace_script.write_text(
        "import subprocess, sys\n"
        f"sys.exit(subprocess.run([sys.executable, {str(USAGE_PACE_SCRIPT)!r}, '--payload-file', {str(payload_path)!r}, '--now', {now!r}]).returncode)\n",
        encoding="utf-8",
    )
    transcript_path = tmp_path / "transcript.jsonl"
    transcript_path.write_text(
        "\n".join(json.dumps(each_record) for each_record in _transcript_records(all_events)) + "\n",
        encoding="utf-8",
    )
    state_directory = tmp_path / "state"
    state_directory.mkdir()
    hook_payload = {
        "hook_event_name": "PreToolUse",
        "tool_name": "Agent",
        "tool_input": {"prompt": "Outcome: x. On a blocker: try other routes."},
        "session_id": "session-under-test",
        "transcript_path": str(transcript_path),
    }
    process_env = {
        each_key: each_value
        for each_key, each_value in os.environ.items()
        if each_key not in ALL_SCRUBBED_ENV_NAMES
    }
    process_env.update(
        {
            "COORDINATOR_USAGE_PACE_SCRIPT": str(pace_script),
            "TMP": str(state_directory),
            "TEMP": str(state_directory),
            "TMPDIR": str(state_directory),
            **(all_extra_env or {}),
        }
    )
    return subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)],
        input=json.dumps(hook_payload),
        capture_output=True,
        text=True,
        env=process_env,
        check=False,
    )


ALL_SCENARIOS = [
    pytest.param(_usage_payload(20.0), NOW_AT_60_PERCENT_ELAPSED, THREE_LIVE, None, id="under the cap of 4 passes"),
    pytest.param(
        _usage_payload(20.0),
        NOW_AT_60_PERCENT_ELAPSED,
        FOUR_LIVE,
        ["4 live background agents", "cap of 4", "20% of the 5-hour window", "2026-12-10T05:00:00+00:00"],
        id="at the cap of 4 is denied",
    ),
    pytest.param(
        _usage_payload(20.0),
        NOW_AT_60_PERCENT_ELAPSED,
        [*FOUR_LIVE, ("end", "a2")],
        None,
        id="an agent's recorded end frees a slot",
    ),
    pytest.param(
        _usage_payload(20.0),
        NOW_AT_60_PERCENT_ELAPSED,
        [*FOUR_LIVE, ("end", "a2"), ("resume", "a2")],
        ["4 live background agents", "cap of 4"],
        id="a resumed agent counts as live again",
    ),
    pytest.param(
        _usage_payload(45.0),
        NOW_AT_60_PERCENT_ELAPSED,
        THREE_LIVE,
        ["3 live background agents", "cap of 3", "45% of the 5-hour window"],
        id="55 percent remaining on pace allows 3",
    ),
    pytest.param(
        _usage_payload(40.0),
        NOW_AT_20_PERCENT_ELAPSED,
        [("launch", "a1")],
        ["1 live background agents", "cap of 1", "over pace, cap halved"],
        id="over pace halves the cap of 3 to 1",
    ),
    pytest.param(
        _usage_payload(15.0),
        NOW_AT_5_PERCENT_ELAPSED,
        [("launch", "a1"), ("launch", "a2")],
        ["2 live background agents", "cap of 2", "over pace, cap halved"],
        id="early over pace inside the first 30 minutes halves the cap of 4 to 2",
    ),
    pytest.param(
        _usage_payload(80.0),
        NOW_AT_20_PERCENT_ELAPSED,
        [("launch", "a1")],
        ["1 live background agents", "cap of 1", "over pace"],
        id="over pace with 20 percent left keeps a floor of 1 rather than 0",
    ),
    pytest.param(
        _usage_payload(92.0),
        NOW_AT_60_PERCENT_ELAPSED,
        [],
        ["0 live background agents", "cap of 0"],
        id="under 15 percent remaining allows none",
    ),
    pytest.param(
        _usage_payload(10.0, weekly_used=100.0),
        NOW_AT_60_PERCENT_ELAPSED,
        [],
        ["weekly usage window is at 100%"],
        id="spent weekly window allows none",
    ),
    pytest.param(
        _usage_payload(10.0, weekly_used=99.0),
        NOW_AT_60_PERCENT_ELAPSED,
        [],
        None,
        id="weekly window with 1 percent left leaves the 5-hour cap in charge",
    ),
    pytest.param(None, NOW_AT_60_PERCENT_ELAPSED, [("launch", "a1")], None, id="unreadable usage allows 1 live agent"),
    pytest.param(
        None,
        NOW_AT_60_PERCENT_ELAPSED,
        [("launch", "a1"), ("launch", "a2")],
        ["usage reading failed", "cap is 2", "2 live background agents"],
        id="unreadable usage is bounded at 2 live agents",
    ),
]


@pytest.mark.parametrize(("usage_payload", "now", "all_events", "expected_fragments"), ALL_SCENARIOS)
def test_the_hook_decides_each_agent_spawn_by_live_agents_and_remaining_quota(
    tmp_path: Path,
    usage_payload: object,
    now: str,
    all_events: list[tuple[str, str]],
    expected_fragments: list[str] | None,
) -> None:
    completed = _run_hook(tmp_path, usage_payload, now, all_events)

    assert completed.returncode == 0
    if expected_fragments is None:
        assert completed.stdout == ""
        return
    decision = json.loads(completed.stdout)["hookSpecificOutput"]
    assert decision["hookEventName"] == "PreToolUse"
    assert decision["permissionDecision"] == "deny"
    reason = decision["permissionDecisionReason"]
    assert "\n" not in reason
    for each_fragment in expected_fragments:
        assert each_fragment in reason


ALL_CLOUD_SCENARIOS = [
    pytest.param(None, CLOUD_SESSION_ENV, THREE_LIVE, None, id="cloud session with unreadable usage allows a fourth agent"),
    pytest.param(
        None,
        CLOUD_SESSION_ENV,
        FOUR_LIVE,
        ["cannot be read in this cloud session", "cap is 4", "4 live background agents"],
        id="cloud session with unreadable usage is bounded at 4 live agents",
    ),
    pytest.param(
        None,
        {**CLOUD_SESSION_ENV, "CLAUDE_AGENT_QUOTA_CLOUD_FALLBACK_ENABLED": "0"},
        THREE_LIVE[:2],
        ["usage reading failed", "cap is 2", "2 live background agents"],
        id="switch off restores the cap of 2 in a cloud session",
    ),
    pytest.param(
        None,
        {**CLOUD_SESSION_ENV, "CLAUDE_AGENT_QUOTA_CLOUD_FALLBACK_ENABLED": " OFF "},
        THREE_LIVE[:2],
        ["usage reading failed", "cap is 2"],
        id="a padded upper-case off value also restores the cap of 2",
    ),
    pytest.param(
        None,
        {**CLOUD_SESSION_ENV, "CLAUDE_AGENT_QUOTA_CLOUD_FALLBACK_ENABLED": "enabled"},
        THREE_LIVE,
        None,
        id="a value outside the off list keeps the cloud cap of 4",
    ),
    pytest.param(
        _usage_payload(45.0),
        CLOUD_SESSION_ENV,
        THREE_LIVE,
        ["cap of 3", "45% of the 5-hour window"],
        id="cloud session with a readable usage keeps the table cap",
    ),
]


@pytest.mark.parametrize(("usage_payload", "extra_env", "all_events", "expected_fragments"), ALL_CLOUD_SCENARIOS)
def test_should_pick_the_cloud_session_cap_from_usage_and_the_switch(
    tmp_path: Path,
    usage_payload: object,
    extra_env: dict[str, str],
    all_events: list[tuple[str, str]],
    expected_fragments: list[str] | None,
) -> None:
    completed = _run_hook(tmp_path, usage_payload, NOW_AT_60_PERCENT_ELAPSED, all_events, all_extra_env=extra_env)

    assert completed.returncode == 0
    if expected_fragments is None:
        assert completed.stdout == ""
        return
    reason = json.loads(completed.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
    for each_fragment in expected_fragments:
        assert each_fragment in reason


def test_the_hook_allows_spawns_under_antigravity_hook_bridge_even_at_weekly_cap(
    tmp_path: Path,
) -> None:
    completed = _run_hook(
        tmp_path,
        _usage_payload(10.0, weekly_used=100.0),
        NOW_AT_60_PERCENT_ELAPSED,
        [],
        all_extra_env={"ANTIGRAVITY_HOOK_BRIDGE": "1"},
    )

    assert completed.returncode == 0
    assert completed.stdout == ""


def test_should_keep_a_separate_cached_reading_for_each_session_account(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(HOOK_SCRIPT.parent))
    agent_quota_throttle_hook = importlib.import_module("agent_quota_throttle_hook")

    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setenv("CLAUDE_CODE_ACCOUNT_UUID", "uuid-main")
    main_cache_path = agent_quota_throttle_hook._cache_path()
    monkeypatch.setenv("CLAUDE_CODE_ACCOUNT_UUID", "uuid-editor")

    assert agent_quota_throttle_hook._cache_path() != main_cache_path
