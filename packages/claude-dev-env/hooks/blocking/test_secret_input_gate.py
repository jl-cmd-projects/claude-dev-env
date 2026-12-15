"""Check direct Bitwarden writes through the shipped PreToolUse manifest."""

import json
import re
from pathlib import Path

import pytest

from test_hook_subprocess_support import read_hook_permission_decision, run_hook_as_subprocess

POSIX_CREATE = 'bws secret create --output none -- name "$SYNTHETIC" project 2>/dev/null'
POSIX_EDIT = 'bws secret edit id --value="$SYNTHETIC" -o none 2>/dev/null'
WINDOWS_CREATE = 'bws secret create -o none -- name "$env:SYNTHETIC" project 2>$null'
WINDOWS_EDIT = 'bws.exe secret edit id "--value=$env:SYNTHETIC" -o none 2>$null'
ABSOLUTE_WINDOWS_PROGRAM = r'& "C:\Program Files\Bitwarden\bws.exe"'


def _decision(tool: str, fields: dict, directory: Path) -> str:
    hooks = Path(__file__).resolve().parent.parent
    manifest = json.loads((hooks / "hooks.json").read_text(encoding="utf-8"))
    all_commands = [
        each_hook["command"]
        for each_group in manifest["hooks"]["PreToolUse"]
        if each_group["matcher"] != "*" and re.fullmatch(each_group["matcher"], tool)
        for each_hook in each_group["hooks"]
        if each_hook.get("command", "").endswith("/blocking/bash_pre_tool_use_dispatcher.py")
    ]
    if not all_commands:
        return ""
    assert len(all_commands) == 1
    script = hooks / all_commands[0].split("/hooks/")[-1]
    payload = json.dumps({"tool_name": tool, "tool_input": fields})
    completed = run_hook_as_subprocess(script, payload, directory, directory)
    assert completed.returncode == 0
    assert completed.stderr == ""
    decision, reason = read_hook_permission_decision(completed.stdout)
    if decision:
        logged = (directory / ".claude/logs/hook-blocks.log").read_text(encoding="utf-8")
        assert "synthetic" not in (logged + completed.stdout).lower()
        assert "preview" not in json.loads(logged)
        assert "status and size" in reason
    return decision


@pytest.mark.parametrize(("tool", "fields"), [
    ("Bash", {"command": POSIX_CREATE.replace(' -- name', ' name')}),
    ("Bash", {"command": POSIX_CREATE.replace('"$SYNTHETIC"', '-synthetic')}),
    ("Bash", {"command": POSIX_CREATE.replace('--output none ', '')}),
    ("Bash", {"command": POSIX_EDIT.replace(' 2>/dev/null', '')}),
    ("Bash", {"command": POSIX_EDIT.replace('--value=', '--value ')}),
    ("Bash", {"command": POSIX_EDIT.replace('"$SYNTHETIC"', '"$env:SYNTHETIC"')}),
    ("Bash", {"command": POSIX_EDIT.replace('id', '"$env:ID"', 1)}),
    ("Bash", {"command": POSIX_EDIT.replace('/dev/null', '$null')}),
    ("Bash", {"command": f'echo ready && {POSIX_EDIT}'}),
    ("PowerShell", {"command": WINDOWS_CREATE.replace(' -- name', ' name')}),
    ("PowerShell", {"command": WINDOWS_EDIT.replace('$null', '/dev/null')}),
    ("PowerShell", {"command": r'[string] $reply=bws secret create name "-synthetic" project'}),
    ("PowerShell", {"command": f'{ABSOLUTE_WINDOWS_PROGRAM} secret edit id --value=-synthetic'}),
    ("exec_command", {"cmd": POSIX_CREATE}),
    ("exec_command", {"cmd": POSIX_CREATE, "shell": "cmd.exe"}),
    ("shell_command", {"command": WINDOWS_EDIT, "shell": "bash"}),
    ("exec_command", {"cmd": 'bws secret \x60\nedit id --value=-synthetic', "shell": "pwsh"}),
    ("PowerShell", {"command": 'b\x60\nws secret edit id --value=-synthetic'}),
    ("Bash", {"command": 'bws secret --output none edit id --value=-synthetic'}),
])
def test_should_deny_writes_without_copying_input(tool: str, fields: dict, tmp_path: Path) -> None:
    assert _decision(tool, fields, tmp_path) == "deny"


@pytest.mark.parametrize(("tool", "fields"), [
    ("Bash", {"command": POSIX_CREATE}),
    ("Bash", {"command": POSIX_EDIT}),
    ("PowerShell", {"command": WINDOWS_CREATE}),
    ("PowerShell", {"command": WINDOWS_EDIT}),
    ("PowerShell", {"command": WINDOWS_CREATE.replace('bws', ABSOLUTE_WINDOWS_PROGRAM, 1)}),
    ("PowerShell", {"command": WINDOWS_EDIT.replace('bws.exe', ABSOLUTE_WINDOWS_PROGRAM, 1)}),
    ("exec_command", {"cmd": POSIX_CREATE, "shell": "/bin/bash"}),
    ("shell_command", {"command": WINDOWS_EDIT, "shell": r"C:\Synthetic Tools\pwsh.exe"}),
    ("Bash", {"command": "bws secret create --help"}),
    ("Bash", {"command": "bws secret get create"}),
    ("Bash", {"command": "echo 'bws secret edit'"}),
])
def test_should_pass_compliant_writes_and_other_commands(tool: str, fields: dict, tmp_path: Path) -> None:
    assert _decision(tool, fields, tmp_path) == ""
