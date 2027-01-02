"""Run the installed smallest change hook on requests, questions and thread messages."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from hooks_constants.open_tasks_stop_gate_constants import SMALLEST_CHANGE_NOTE

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
THANKS = '<message from="human" id="m1">thanks!</message>'
TRIGGERING_ASK = '<message trigger="true" from="human" id="m2">Export the APKs</message>'
QUOTED_ASK = '<message from="human">Export the APKs</message>'
BACKGROUND_NOTICE = "[SYSTEM NOTIFICATION - NOT USER INPUT]\nBackground task finished."
GITHUB_WAKE = '<wake reason="external-event"><event source="github">Export the APKs</event></wake>'


def wake(all_messages: str) -> str:
    return f'<wake reason="mention">\n{all_messages}\n</wake>'


@pytest.mark.parametrize(
    ("prompt_text", "is_note_expected"),
    [
        ("Export the APKs", True),
        ("Now sign the APKs", True),
        ("why are the badge numbers black?", False),
        ("thanks!", False),
        ("", False),
        ("<task-notification>Export the APKs</task-notification>", False),
        (wake(TRIGGERING_ASK), True),
        (wake(THANKS + TRIGGERING_ASK), True),
        (wake(TRIGGERING_ASK + THANKS), True),
        (wake(QUOTED_ASK), True),
        (wake(THANKS), False),
        (wake('<message from="human">did the export fail?</message>'), False),
        (wake('<message trigger="true" from="bot">Export the APKs</message>'), False),
        (
            wake(
                '<message from="human">Sign it</message><message trigger="true" from="bot">Go</message>'
            ),
            False,
        ),
        (
            wake(
                f'<project id="p1">\n<thread ts="t1">\n{THANKS}\n{TRIGGERING_ASK}</thread></project>'
            ),
            True,
        ),
        (GITHUB_WAKE, False),
        (GITHUB_WAKE.replace("Export the APKs", QUOTED_ASK), False),
        (GITHUB_WAKE.replace("Export the APKs", TRIGGERING_ASK), False),
        (wake(f'<message trigger="true" from="bot">It says {TRIGGERING_ASK}</message>'), False),
        (BACKGROUND_NOTICE, False),
        (f"<system-reminder>{BACKGROUND_NOTICE}</system-reminder>", False),
        (f"<system-reminder>{BACKGROUND_NOTICE}</system-reminder>\nExport the APKs", True),
        (f"{GITHUB_WAKE}<system-reminder>{wake(TRIGGERING_ASK)}</system-reminder>", False),
        (f"{GITHUB_WAKE}\nAn earlier prompt: {TRIGGERING_ASK}", False),
    ],
)
def test_installed_hook_asks_for_the_smallest_edit_beside_a_request(
    prompt_text: str, is_note_expected: bool
) -> None:
    settings = json.loads((PACKAGE_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8-sig"))
    [hook_command] = [
        each_hook["command"]
        for each_group in settings["hooks"]["UserPromptSubmit"]
        for each_hook in each_group["hooks"]
        if each_hook["command"].endswith("smallest_change_note.py")
    ]
    script_path = hook_command.removeprefix("python3 ").replace(
        "${CLAUDE_PLUGIN_ROOT}", str(PACKAGE_ROOT)
    )
    completed = subprocess.run(
        [sys.executable, script_path],
        input=json.dumps({"prompt": prompt_text}),
        capture_output=True,
        text=True,
        check=True,
    )
    expected_output = {
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": SMALLEST_CHANGE_NOTE,
        }
    }
    assert (json.loads(completed.stdout) if completed.stdout else None) == (
        expected_output if is_note_expected else None
    )
