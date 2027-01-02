"""The standing-rules plugin checks every project message tool and carries the shared principles word for word."""

import json
import os
import subprocess
from pathlib import Path

from hooks_constants.stop_judge_constants import NEEDED_ASK_CRITERIA
from hooks_constants.tool_names import ALL_CHAT_MESSAGE_TOOL_NAMES, ALL_DECISION_CARD_TOOL_NAMES

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
PLUGIN_ROOT = PACKAGE_ROOT.parent / "standing-rules"
ALL_PLUGIN_HOOKS = json.loads((PLUGIN_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8-sig"))["hooks"]


def test_the_check_runs_on_project_messages_and_on_no_terminal_tool() -> None:
    [group] = ALL_PLUGIN_HOOKS["PreToolUse"]
    [hook] = group["hooks"]
    all_tool_names = set(group["matcher"].split("|"))
    assert all_tool_names >= ALL_CHAT_MESSAGE_TOOL_NAMES | ALL_DECISION_CARD_TOOL_NAMES
    assert all(each_name.startswith("mcp__hearthbot__") for each_name in all_tool_names)
    assert (hook["type"], hook["continueOnBlock"]) == ("prompt", True)
    assert "$ARGUMENTS" in hook["prompt"]
    assert NEEDED_ASK_CRITERIA in hook["prompt"]


def test_a_session_gets_the_principles_unless_its_installed_guidance_holds_them(tmp_path: Path) -> None:
    principles = (PLUGIN_ROOT / "principles.md").read_text(encoding="utf-8")
    guidance = (PACKAGE_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    correction_rule = (PACKAGE_ROOT / "rules" / "correction-lens.md").read_text(encoding="utf-8")
    shared = guidance.partition("## Working rules")[0] + correction_rule.partition("**Full text:**")[0]
    assert principles.strip() == shared.strip()

    environment = {**os.environ, "CLAUDE_CONFIG_DIR": str(tmp_path), "CLAUDE_PLUGIN_ROOT": str(PLUGIN_ROOT)}
    command = ["sh", "-c", ALL_PLUGIN_HOOKS["SessionStart"][0]["hooks"][0]["command"]]
    assert subprocess.check_output(command, encoding="utf-8", env=environment) == principles
    (tmp_path / "rules").mkdir()
    (tmp_path / "rules" / "correction-lens.md").write_text(correction_rule, encoding="utf-8")
    stale_guidance = guidance.replace("**Cut first.**", "**Cut.**")
    for each_guidance, expected_output in ((guidance, ""), (stale_guidance, principles)):
        (tmp_path / "CLAUDE.md").write_text(each_guidance, encoding="utf-8")
        assert subprocess.check_output(command, encoding="utf-8", env=environment) == expected_output
