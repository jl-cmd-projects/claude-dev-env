"""Run the installed prompt hook on a question that names a fault."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from hooks_constants.open_tasks_stop_gate_constants import FAULT_NOTE

PACKAGE_ROOT = Path(__file__).resolve().parents[2]


def test_installed_hook_gives_a_question_the_fault_note() -> None:
    settings = json.loads((PACKAGE_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8-sig"))
    [hook_command] = [
        each_hook["command"]
        for each_group in settings["hooks"]["UserPromptSubmit"]
        for each_hook in each_group["hooks"]
        if each_hook["command"].endswith("tracking_nudge.py")
    ]
    script_path = hook_command.removeprefix("python3 ").replace(
        "${CLAUDE_PLUGIN_ROOT}", str(PACKAGE_ROOT)
    )
    completed = subprocess.run(
        [sys.executable, script_path],
        input=json.dumps({"prompt": "why are the badge numbers black?"}),
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(completed.stdout)["hookSpecificOutput"] == {
        "hookEventName": "UserPromptSubmit",
        "additionalContext": FAULT_NOTE,
    }
