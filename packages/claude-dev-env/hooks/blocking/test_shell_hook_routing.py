"""Each hook a shell call fires runs once per call.

A hook reaches a Bash or PowerShell call in one of two ways: its own hooks.json
registration, whose matcher names the tool, or an entry in a shell
dispatcher's hosted roster. A hook reached both ways runs twice on every
call, so these tests count both routes for every hosted hook.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import pytest

from hooks_constants.bash_post_call_dispatcher_constants import (
    ALL_BASH_POST_TOOL_USE_HOSTED_HOOK_ENTRIES,
)
from hooks_constants.bash_pre_tool_use_dispatcher_constants import (
    ALL_BASH_HOSTED_HOOK_ENTRIES,
    BASH_TOOL_NAME,
    POWERSHELL_TOOL_NAME,
    BashHostedHookEntry,
)

HOOKS_JSON_PATH = Path(__file__).resolve().parent.parent / "hooks.json"
SCRIPT_PATTERN = re.compile(r"/hooks/([\w/]+\.py)")
ALL_MATCH_EVERY_TOOL_MATCHERS = ("", "*")

ALL_ROUTES = (
    ("PreToolUse", "blocking/bash_pre_tool_use_dispatcher.py", ALL_BASH_HOSTED_HOOK_ENTRIES),
    (
        "PostToolUse",
        "blocking/bash_post_call_dispatcher.py",
        ALL_BASH_POST_TOOL_USE_HOSTED_HOOK_ENTRIES,
    ),
)


def standalone_scripts_for(event_name: str, tool_name: str) -> Counter[str]:
    all_groups = json.loads(HOOKS_JSON_PATH.read_text(encoding="utf-8"))["hooks"][event_name]
    return Counter(
        each_script
        for each_group in all_groups
        if each_group.get("matcher", "") in ALL_MATCH_EVERY_TOOL_MATCHERS
        or re.fullmatch(each_group["matcher"], tool_name)
        for each_hook in each_group["hooks"]
        for each_script in SCRIPT_PATTERN.findall(each_hook.get("command", ""))
    )


@pytest.mark.parametrize("tool_name", [BASH_TOOL_NAME, POWERSHELL_TOOL_NAME])
@pytest.mark.parametrize(("event_name", "dispatcher_path", "all_entries"), ALL_ROUTES)
def test_should_run_each_hosted_shell_hook_once_per_call(
    event_name: str,
    dispatcher_path: str,
    all_entries: tuple[BashHostedHookEntry, ...],
    tool_name: str,
) -> None:
    standalone_scripts = standalone_scripts_for(event_name, tool_name)
    assert standalone_scripts[dispatcher_path] == 1
    all_hosted_paths = [
        each_entry.script_relative_path
        for each_entry in all_entries
        if tool_name in each_entry.applicable_tool_names
    ]
    assert {
        each_path: standalone_scripts[each_path] + all_hosted_paths.count(each_path)
        for each_path in all_hosted_paths
    } == {each_path: 1 for each_path in all_hosted_paths}
