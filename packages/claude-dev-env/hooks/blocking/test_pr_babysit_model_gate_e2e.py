"""End to end: an agent starts to babysit, and the hooks the package registers answer."""

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

PACKAGE_ROOT = Path(__file__).resolve().parents[2]


def _registered_hook_output(tool_name: str, tool_input: dict[str, object], model: str) -> str:
    """Run each PreToolUse command hooks.json registers for the tool, as the host does."""
    registration_path = PACKAGE_ROOT / "hooks" / "hooks.json"
    registration = json.loads(registration_path.read_text(encoding="utf-8-sig"))
    payload = {
        "hook_event_name": "PreToolUse",
        "tool_name": tool_name,
        "tool_input": tool_input,
        "model": model,
        "effort": {"level": "low"},
    }
    return "".join(
        subprocess.run(
            each_hook["command"],
            shell=True,
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, "CLAUDE_PLUGIN_ROOT": str(PACKAGE_ROOT)},
        ).stdout
        for each_group in registration["hooks"]["PreToolUse"]
        if re.fullmatch(each_group.get("matcher") or ".*", tool_name)
        for each_hook in each_group["hooks"]
    )


@pytest.mark.skipif(os.name == "nt", reason="the registered commands use POSIX shell expansion")
@pytest.mark.parametrize(
    ("tool_name", "tool_input"),
    [
        ("Bash", {"command": "/x/watch-pr 12"}),
        ("Skill", {"skill": "pstack:babysit"}),
        ("mcp__claude-code-remote__subscribe_pr_activity", {"pullNumber": 12}),
    ],
)
def test_should_refuse_opus_and_let_the_sonnet_helper_babysit(
    tool_name: str, tool_input: dict[str, object]
) -> None:
    refusal = "babysits a pull request here"
    assert refusal in _registered_hook_output(tool_name, tool_input, "claude-opus-5-6")
    assert refusal not in _registered_hook_output(tool_name, tool_input, "claude-sonnet-5-6")
