"""End-to-end: the hook as hooks.json registers it answers an artifacts guide call."""

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
GUIDE_TOOL_NAME = "mcp__claude-artifacts__guide"


def _registered_hooks_for(tool_name: str) -> list[list[str]]:
    registry = json.loads((PACKAGE_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    all_pointer_entries = [
        (each_group.get("matcher", ""), each_hook["command"])
        for each_group in registry["hooks"]["PreToolUse"]
        for each_hook in each_group["hooks"]
        if "artifact_template_pointer.py" in each_hook.get("command", "")
    ]
    return [
        [
            each_part.replace("${CLAUDE_PLUGIN_ROOT}", PACKAGE_ROOT.as_posix())
            for each_part in shlex.split(each_command)
        ]
        for each_matcher, each_command in all_pointer_entries
        if re.fullmatch(each_matcher, tool_name)
    ]


def test_registered_hook_points_a_guide_call_at_the_page_readme() -> None:
    all_registered_commands = _registered_hooks_for(GUIDE_TOOL_NAME)
    assert len(all_registered_commands) == 1
    _interpreter, *all_script_arguments = all_registered_commands[0]
    completed = subprocess.run(
        [sys.executable, *all_script_arguments],
        input=json.dumps(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": GUIDE_TOOL_NAME,
                "tool_input": {"intent": "other"},
            }
        ),
        capture_output=True,
        text=True,
        check=True,
    )
    pointer_text = json.loads(completed.stdout)["hookSpecificOutput"]["additionalContext"]
    assert str(PACKAGE_ROOT / "docs" / "templates" / "artifact-page" / "README.md") in pointer_text
    assert "Draw it fresh" in pointer_text
    assert "Let it update itself" in pointer_text
