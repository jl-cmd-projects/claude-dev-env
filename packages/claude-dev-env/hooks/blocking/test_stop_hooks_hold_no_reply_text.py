"""No Stop hook holds a turn on the closing reply's text alone, beyond the holds the pending list names.

The user reads the closing reply before any Stop hook runs. A hold makes the
agent send a second reply, so the user reads two. A wording fault goes to the
next prompt through ``reply_findings.py`` instead.

The check runs every Stop and SubagentStop hook in ``hooks.json`` as the host
runs it, twice per case with the same transcript and state: once with a plain
reply and once with a reply that trips a wording check. A hold that comes only
with the second reply is a hold on reply text::

    open_tasks_stop_gate.py, "Local worker: ..." vs "Both builds passed."  -> allow both: pass
    a new hook that holds "Local worker: ..." and allows the plain reply   -> fail

``PENDING_REPLY_TEXT_HOLDS`` names each (hook, case, host) hold that still
waits for its move to a note. An entry whose hold has gone fails too, so the
list only shrinks.
"""

from __future__ import annotations

import itertools
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent.parent
HOOKS_FILE = PLUGIN_ROOT / "hooks" / "hooks.json"
ALL_STOP_EVENTS = ("Stop", "SubagentStop")
HOLD_EXIT_CODE = 2
PLAIN_REPLY = "Both builds passed."
ALL_HELD_REPLIES = {
    "operator route": "Local worker: it uploads those 10 originals as assets on a private fixtures release.",
    "inability claim": "I couldn't fire that account's own routine yet.",
    "user step": "Three items need you. The list is below.",
    "promised report": "The benchmark table will be posted when you get back.",
    "open item list": "What I deferred:\n\n- the cache rework\n- the retry budget\n- the log rotation\n- the docs pass",
    "closing question": "Both branches are rebuilt. Keep it merged, or revert it?",
    "garbled path": "The report is in D:\\Reports\\.claude now.",
    "deferred pull request": "Once #12639 merges, I'll open two more small PRs.",
    "long closing reply": " ".join(["Both builds passed on the second runner after the cache reset."] * 10),
}
ALL_HOSTS = {"claude": {}, "codex": {"turn_id": "turn-1"}}
PENDING_REPLY_TEXT_HOLDS = frozenset(
    {
        ("blocking/deferred_pull_request_gate.py", "deferred pull request", "claude"),
        ("blocking/deferred_pull_request_gate.py", "deferred pull request", "codex"),
        ("blocking/final_reply_gate.py", "closing question", "claude"),
        ("blocking/final_reply_gate.py", "closing question", "codex"),
        ("blocking/final_reply_gate.py", "garbled path", "claude"),
        ("blocking/final_reply_gate.py", "garbled path", "codex"),
        ("blocking/open_tasks_stop_gate.py", "open item list", "codex"),
        ("blocking/open_tasks_stop_gate.py", "promised report", "claude"),
        ("blocking/open_tasks_stop_gate.py", "promised report", "codex"),
    }
)


def _stop_hook_commands() -> dict[str, list[str]]:
    all_hook_events = json.loads(HOOKS_FILE.read_text(encoding="utf-8-sig"))["hooks"]
    all_command_parts = [
        shlex.split(each_hook["command"].replace("${CLAUDE_PLUGIN_ROOT}", str(PLUGIN_ROOT)))
        for each_event in ALL_STOP_EVENTS
        for each_matcher in all_hook_events.get(each_event, [])
        for each_hook in each_matcher["hooks"]
    ]
    return {
        Path(all_parts[1]).relative_to(PLUGIN_ROOT / "hooks").as_posix(): [sys.executable, *all_parts[1:]]
        for all_parts in all_command_parts
    }


def _environment_without_claude(home_directory: Path) -> dict[str, str]:
    all_path_entries = [
        each_entry
        for each_entry in os.environ.get("PATH", "").split(os.pathsep)
        if each_entry and not (Path(each_entry) / "claude").exists()
    ]
    all_variables = {
        each_name: each_value
        for each_name, each_value in os.environ.items()
        if not each_name.startswith(("CLAUDE", "CODEX", "CURSOR"))
    }
    return {
        **all_variables,
        "PATH": os.pathsep.join(all_path_entries),
        "HOME": str(home_directory),
        "USERPROFILE": str(home_directory),
        "TMPDIR": str(home_directory),
        "CLAUDE_CODE_SESSION_ATTENDED": "1",
    }


def _is_hold(
    command: list[str], home_directory: Path, reply_text: str, all_host_fields: dict[str, str]
) -> bool:
    transcript_path = home_directory / "s.jsonl"
    all_records = [
        {
            "type": "user",
            "uuid": "prompt-1",
            "message": {"role": "user", "content": "how did the builds go?"},
        },
        {
            "type": "assistant",
            "message": {"role": "assistant", "content": [{"type": "text", "text": reply_text}]},
        },
    ]
    transcript_path.write_text(
        "\n".join(json.dumps(each_record) for each_record in all_records), encoding="utf-8"
    )
    stop_input = {
        "hook_event_name": "Stop",
        "session_id": "s-guard",
        "stop_hook_active": False,
        "last_assistant_message": reply_text,
        "transcript_path": str(transcript_path),
        "cwd": str(home_directory),
        **all_host_fields,
    }
    completed = subprocess.run(
        command,
        input=json.dumps(stop_input),
        capture_output=True,
        text=True,
        env=_environment_without_claude(home_directory),
        cwd=home_directory,
        timeout=60,
        check=False,
    )
    try:
        stop_output = json.loads(completed.stdout) if completed.stdout.strip() else {}
    except ValueError:
        stop_output = {}
    return completed.returncode == HOLD_EXIT_CODE or (
        isinstance(stop_output, dict) and stop_output.get("decision") == "block"
    )


def _reply_text_holds(script_name: str, command: list[str], home_directory: Path, host: str) -> set[tuple[str, str, str]]:
    all_host_fields = ALL_HOSTS[host]
    if _is_hold(command, home_directory, PLAIN_REPLY, all_host_fields):
        return set()
    return {
        (script_name, each_case, host)
        for each_case, each_reply in ALL_HELD_REPLIES.items()
        if _is_hold(command, home_directory, each_reply, all_host_fields)
    }


def test_should_hold_no_turn_on_the_closing_reply_text_alone(tmp_path: Path) -> None:
    all_reply_text_holds: set[tuple[str, str, str]] = set()
    for (each_script, each_command), each_host in itertools.product(_stop_hook_commands().items(), ALL_HOSTS):
        home_directory = tmp_path / each_script.replace("/", "_") / each_host
        home_directory.mkdir(parents=True)
        all_reply_text_holds.update(_reply_text_holds(each_script, each_command, home_directory, each_host))
    assert sorted(all_reply_text_holds - PENDING_REPLY_TEXT_HOLDS) == []
    assert sorted(PENDING_REPLY_TEXT_HOLDS - all_reply_text_holds) == []
