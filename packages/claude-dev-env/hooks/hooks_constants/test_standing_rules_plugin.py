"""The standing-rules plugin checks every project message tool and carries the shared principles word for word."""

import json
import os
import re
import subprocess
from pathlib import Path

from hooks_constants.stop_judge_constants import NEEDED_ASK_CRITERIA
from hooks_constants.tool_names import ALL_CHAT_MESSAGE_TOOL_NAMES, ALL_DECISION_CARD_TOOL_NAMES

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
PLUGIN_ROOT = PACKAGE_ROOT.parent / "standing-rules"
LOCAL_LINK_PATTERN = re.compile(r"\[([^\]]+)\]\((?!http)[^)]+\)")


def _plugin_hook(event_name: str) -> tuple[str, dict[str, object]]:
    hooks_config = json.loads((PLUGIN_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    [group] = hooks_config["hooks"][event_name]
    [hook] = group["hooks"]
    return group.get("matcher", ""), hook


def _session_start_output(home_directory: Path) -> str:
    _, hook = _plugin_hook("SessionStart")
    return subprocess.run(
        ["sh", "-c", str(hook["command"])],
        capture_output=True,
        encoding="utf-8",
        check=True,
        env={**os.environ, "HOME": str(home_directory), "CLAUDE_PLUGIN_ROOT": str(PLUGIN_ROOT)},
    ).stdout


def test_the_check_runs_on_project_messages_and_on_no_terminal_tool() -> None:
    matcher, hook = _plugin_hook("PreToolUse")
    all_tool_names = set(matcher.split("|"))
    assert all_tool_names >= ALL_CHAT_MESSAGE_TOOL_NAMES | ALL_DECISION_CARD_TOOL_NAMES
    assert all(each_name.startswith("mcp__hearthbot__") for each_name in all_tool_names)
    assert hook["type"] == "prompt"
    assert hook["continueOnBlock"] is True
    assert "$ARGUMENTS" in str(hook["prompt"])
    assert NEEDED_ASK_CRITERIA in str(hook["prompt"])


def test_the_principles_match_the_shared_instructions_and_the_correction_rule() -> None:
    principles = (PLUGIN_ROOT / "principles.md").read_text(encoding="utf-8")
    shared = (PACKAGE_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    correction_rule = (PACKAGE_ROOT / "rules" / "correction-lens.md").read_text(encoding="utf-8")
    shared_principles = shared[shared.index("## Operating principles") : shared.index("## Working rules")]
    _, when_line, rule_line, _ = correction_rule.split("\n\n")
    assert principles == (
        LOCAL_LINK_PATTERN.sub(r"\1", shared_principles) + f"## Corrections\n\n{when_line}\n\n{rule_line}\n"
    )


def test_only_a_session_with_no_shared_instructions_gets_the_principles(tmp_path: Path) -> None:
    assert _session_start_output(tmp_path) == (PLUGIN_ROOT / "principles.md").read_text(encoding="utf-8")
    (tmp_path / ".agents").mkdir()
    (tmp_path / ".agents" / "AGENTS.md").touch()
    assert _session_start_output(tmp_path) == ""
