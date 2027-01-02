"""The standing-rules plugin checks every project message tool and carries the shared principles word for word."""

import json
import os
import shutil
import subprocess
from pathlib import Path

from hooks_constants.stop_judge_constants import NEEDED_ASK_CRITERIA
from hooks_constants.tool_names import ALL_CHAT_MESSAGE_TOOL_NAMES, ALL_DECISION_CARD_TOOL_NAMES

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
PLUGIN_ROOT = PACKAGE_ROOT.parent / "standing-rules"
ALL_PLUGIN_HOOKS = json.loads((PLUGIN_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8-sig"))["hooks"]
PRINCIPLES = (PLUGIN_ROOT / "principles.md").read_text(encoding="utf-8")


def _session_start_output(home_directory: Path) -> str:
    return subprocess.run(
        ["sh", "-c", ALL_PLUGIN_HOOKS["SessionStart"][0]["hooks"][0]["command"]],
        capture_output=True,
        encoding="utf-8",
        check=True,
        env={
            **os.environ,
            "HOME": str(home_directory),
            "CLAUDE_CONFIG_DIR": str(home_directory / ".claude"),
            "CLAUDE_PLUGIN_ROOT": str(PLUGIN_ROOT),
        },
    ).stdout


def test_the_check_runs_on_project_messages_and_on_no_terminal_tool() -> None:
    [group] = ALL_PLUGIN_HOOKS["PreToolUse"]
    [hook] = group["hooks"]
    all_tool_names = set(group["matcher"].split("|"))
    assert all_tool_names >= ALL_CHAT_MESSAGE_TOOL_NAMES | ALL_DECISION_CARD_TOOL_NAMES
    assert all(each_name.startswith("mcp__hearthbot__") for each_name in all_tool_names)
    assert hook["type"] == "prompt"
    assert hook["continueOnBlock"] is True
    assert "$ARGUMENTS" in hook["prompt"]
    assert NEEDED_ASK_CRITERIA in hook["prompt"]


def _install_guidance(home_directory: Path) -> Path:
    claude_home = home_directory / ".claude"
    (claude_home / "rules").mkdir(parents=True)
    shutil.copy(PACKAGE_ROOT / "rules" / "correction-lens.md", claude_home / "rules")
    return Path(shutil.copy(PACKAGE_ROOT / "AGENTS.md", claude_home / "CLAUDE.md"))


def test_the_principles_match_the_shared_instructions_and_the_correction_rule() -> None:
    shared = (PACKAGE_ROOT / "AGENTS.md").read_text(encoding="utf-8").partition("## Working rules")[0]
    correction_rule = (PACKAGE_ROOT / "rules" / "correction-lens.md").read_text(encoding="utf-8")
    assert PRINCIPLES.strip() == (shared + correction_rule.partition("**Full text:**")[0]).strip()


def test_a_session_gets_the_principles_unless_its_installed_guidance_holds_them(tmp_path: Path) -> None:
    assert _session_start_output(tmp_path) == PRINCIPLES
    installed_guidance = _install_guidance(tmp_path)
    assert _session_start_output(tmp_path) == ""
    current_guidance = installed_guidance.read_text(encoding="utf-8")
    installed_guidance.write_text(current_guidance.replace("**Cut first.**", "**Cut.**"), encoding="utf-8")
    assert _session_start_output(tmp_path) == PRINCIPLES
