"""End-to-end: the hook as hooks.json registers it answers a typed prompt."""

import json
import shlex
import subprocess
import sys
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
TRANSCRIPT_PATH = (
    PACKAGE_ROOT / "hooks" / "test_files" / "context_budget" / "child_session_transcript.jsonl"
)


def _registered_commands() -> list[list[str]]:
    registry = json.loads((PACKAGE_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8-sig"))
    return [
        [
            each_part.replace("${CLAUDE_PLUGIN_ROOT}", PACKAGE_ROOT.as_posix())
            for each_part in shlex.split(each_hook["command"])
        ]
        for each_group in registry["hooks"]["UserPromptSubmit"]
        for each_hook in each_group["hooks"]
        if "child_session_logs_prompt.py" in each_hook.get("command", "")
    ]


def test_registered_hook_names_the_started_session_on_a_typed_prompt() -> None:
    all_registered_commands = _registered_commands()
    assert len(all_registered_commands) == 1
    _interpreter, *all_script_arguments = all_registered_commands[0]
    completed = subprocess.run(
        [sys.executable, *all_script_arguments],
        input=json.dumps(
            {
                "hook_event_name": "UserPromptSubmit",
                "prompt": "Where are we?",
                "transcript_path": str(TRANSCRIPT_PATH),
            }
        ),
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    note = json.loads(completed.stdout)["hookSpecificOutput"]["additionalContext"]

    assert "session_013Y7N5FLYFVV5QKdNJi6qii" in note
    assert "list_events" in note
