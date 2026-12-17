"""Check direct Bitwarden writes through the shipped PreToolUse manifest."""

import json
import re
import shutil
import subprocess
import sys
from base64 import b64encode
from pathlib import Path

import pytest

from test_hook_subprocess_support import read_hook_permission_decision, run_hook_as_subprocess

POSIX_CREATE = 'bws secret create --output none -- name "$SYNTHETIC" project 2>/dev/null'
POSIX_EDIT = 'bws secret edit id --value="$SYNTHETIC" -o none 2>/dev/null'
WINDOWS_CREATE = 'bws secret create -o none -- name "$env:SYNTHETIC" project 2>$null'
WINDOWS_EDIT = 'bws.exe secret edit id "--value=$env:SYNTHETIC" -o none 2>$null'
ABSOLUTE_WINDOWS_PROGRAM = r'& "C:\Program Files\Bitwarden\bws.exe"'
WINDOWS_NATIVE_MODE_GUARD = (
    "if ($PSVersionTable.PSVersion -lt [version]'7.3') { exit 1 }; "
    r"Microsoft.PowerShell.Utility\Set-Variable PSNativeCommandArgumentPassing Standard -ErrorAction Stop 2>$null; "
)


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
    ("Bash", {"command": WINDOWS_EDIT}),
    ("Bash", {"command": WINDOWS_NATIVE_MODE_GUARD + WINDOWS_EDIT, "shell": "bash"}),
    ("Bash", {"cmd": WINDOWS_NATIVE_MODE_GUARD + WINDOWS_EDIT}),
    ("Bash", {"command": WINDOWS_NATIVE_MODE_GUARD.replace("Standard", "Legacy") + WINDOWS_EDIT}),
    ("Bash", {"command": "bws secret edit id --value=-synthetic -h"}),
    ("PowerShell", {"command": WINDOWS_CREATE}),
    ("PowerShell", {"command": WINDOWS_EDIT}),
    ("PowerShell", {"command": WINDOWS_NATIVE_MODE_GUARD + WINDOWS_CREATE.replace(' -- name', ' name')}),
    ("PowerShell", {"command": WINDOWS_NATIVE_MODE_GUARD + WINDOWS_EDIT.replace('$null', '/dev/null')}),
    ("PowerShell", {"command": WINDOWS_NATIVE_MODE_GUARD.replace("Standard", "Legacy") + WINDOWS_EDIT}),
    ("PowerShell", {"command": WINDOWS_NATIVE_MODE_GUARD.replace("7.3", "7.0") + WINDOWS_EDIT}),
    ("PowerShell", {"command": r'[string] $reply=bws secret create name "-synthetic" project'}),
    *(("PowerShell", {"command": f"{target} {write}"})
      for target in ("$reply +=", "$reply ??=", "$state.Last =", "$state['last write'] =", "$state.Items[$positions[0]] *=",
                     "[string[]] $reply-=", "[Console]::Title =", "${last write} =", "$state.($name) =", "($state).Last =", "$state.Item[$positions[$index[0]]] =")
      for write in ('bws secret create name "-synthetic" project', 'bws secret edit id --value="-synthetic"')),
    ("PowerShell", {"command": r"$first,$state.Last = C:\SyntheticTools\bws.exe secret edit id --value=-synthetic"}),
    ("PowerShell", {"command": 'if ($ready) { $state."last write" = bws secret edit id --value=-synthetic }'}),
    ("exec_command", {"shell": "pwsh", "cmd": "$state[$position] /= bws secret edit id --value=-synthetic"}),
    ("PowerShell", {"command": f'{ABSOLUTE_WINDOWS_PROGRAM} secret edit id --value=-synthetic'}),
    ("exec_command", {"cmd": POSIX_CREATE}),
    ("exec_command", {"cmd": WINDOWS_NATIVE_MODE_GUARD + WINDOWS_EDIT}),
    ("exec_command", {"cmd": POSIX_CREATE, "shell": "cmd.exe"}),
    ("shell_command", {"command": WINDOWS_EDIT, "shell": "bash"}),
    ("exec_command", {"cmd": 'bws secret \x60\nedit id --value=-synthetic', "shell": "pwsh"}),
    ("PowerShell", {"command": 'b\x60\nws secret edit id --value=-synthetic'}),
    ("Bash", {"command": 'bws secret --output none edit id --value=-synthetic'}),
    ("Bash", {"command": 'b"w"s secret edit id --value=-synthetic'}),
    ("Bash", {"command": "b'ws' secret create key synthetic-value project"}),
    ("Bash", {"command": 'b\\ws secret edit id --value=-synthetic'}),
    ("Bash", {"command": "bash -c 'echo ready\nb\"w\"s secret edit id --value=-synthetic'"}),
    ("Bash", {"command": "echo \x1f\ue000; bash -c 'echo ready\nb\"w\"s secret edit id --value=-synthetic'"}),
    ("Bash", {"command": "echo \\'\nb\"w\"s secret edit id --value=-synthetic"}),
    ("Bash", {"command": "# it's a note\nb\"w\"s secret edit id --value=-synthetic"}),
])
def test_should_deny_writes_without_copying_input(tool: str, fields: dict, tmp_path: Path) -> None:
    assert _decision(tool, fields, tmp_path) == "deny"


@pytest.mark.parametrize(("tool", "fields"), [
    ("Bash", {"command": POSIX_CREATE}),
    ("Bash", {"command": POSIX_EDIT}),
    ("PowerShell", {"command": WINDOWS_NATIVE_MODE_GUARD + WINDOWS_CREATE}),
    ("PowerShell", {"command": WINDOWS_NATIVE_MODE_GUARD + WINDOWS_EDIT}),
    ("PowerShell", {"command": WINDOWS_NATIVE_MODE_GUARD + WINDOWS_CREATE.replace('bws', ABSOLUTE_WINDOWS_PROGRAM, 1)}),
    ("PowerShell", {"command": WINDOWS_NATIVE_MODE_GUARD + WINDOWS_EDIT.replace('bws.exe', ABSOLUTE_WINDOWS_PROGRAM, 1)}),
    ("Bash", {"command": WINDOWS_NATIVE_MODE_GUARD + WINDOWS_CREATE}),
    ("Bash", {"command": WINDOWS_NATIVE_MODE_GUARD + WINDOWS_EDIT.replace('bws.exe', ABSOLUTE_WINDOWS_PROGRAM, 1)}),
    ("exec_command", {"cmd": POSIX_CREATE, "shell": "/bin/bash"}),
    ("shell_command", {"command": WINDOWS_NATIVE_MODE_GUARD + WINDOWS_EDIT, "shell": r"C:\Synthetic Tools\pwsh.exe"}),
    *(("Bash", {"command": f"bws secret {operation} {help_flag}"})
      for operation in ("create", "edit") for help_flag in ("--help", "-h")),
    ("Bash", {"command": "bws secret get create"}),
    ("Bash", {"command": "echo 'bws secret edit'"}),
    ("Bash", {"command": "bash -c 'echo ready\x1fbws secret edit id --value=-synthetic'"}),
    ("PowerShell", {"command": "$state.Items[0] = bws secret get id"}),
    ("PowerShell", {"command": "$state['last] = bws secret edit']"}),
    ("PowerShell", {"command": r'''Write-Output '; $state.Last = bws secret edit' '''}),
])
def test_should_pass_compliant_writes_and_other_commands(tool: str, fields: dict, tmp_path: Path) -> None:
    assert _decision(tool, fields, tmp_path) == ""


def test_should_stop_at_the_windows_guard_when_bash_parses_the_command() -> None:
    executable = shutil.which("bash")
    if not executable:
        pytest.skip("Requires Bash to check the guarded command syntax")
    command = WINDOWS_NATIVE_MODE_GUARD + WINDOWS_CREATE
    completed = subprocess.run([executable, "-n", "-c", command], capture_output=True, check=False, timeout=15)
    assert completed.returncode == 2


def _run_powershell(executable: str, script: str) -> subprocess.CompletedProcess[str]:
    encoded = b64encode(script.encode("utf-16-le")).decode("ascii")
    return subprocess.run(
        [executable, "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )


@pytest.mark.parametrize("shell", ["powershell", "pwsh"])
@pytest.mark.parametrize("write", [WINDOWS_CREATE, WINDOWS_EDIT], ids=["create", "edit"])
def test_should_preserve_native_arguments_or_stop_before_execution(
    shell: str, write: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable = shutil.which(shell)
    if sys.platform != "win32" or not executable:
        pytest.skip("Requires both Windows PowerShell argument modes")
    probe = tmp_path / "argv_probe.py"
    probe.write_text("import json, sys\nprint(json.dumps(sys.argv[1:]))\n", encoding="utf-8")
    synthetic = '-synthetic "quoted value'
    monkeypatch.setenv("SYNTHETIC", synthetic)
    monkeypatch.setenv("SYNTHETIC_PYTHON", sys.executable)
    monkeypatch.setenv("SYNTHETIC_PROBE", str(probe))
    native_call = r'& "$env:SYNTHETIC_PYTHON" "$env:SYNTHETIC_PROBE"' + write[write.index(" secret "):]
    all_expected = (
        ["secret", "create", "-o", "none", "--", "name", synthetic, "project"]
        if write == WINDOWS_CREATE
        else ["secret", "edit", "id", f"--value={synthetic}", "-o", "none"]
    )
    legacy_mode = "$PSNativeCommandArgumentPassing = 'Legacy'; "
    legacy = _run_powershell(executable, legacy_mode + native_call)
    assert legacy.returncode == 0
    assert json.loads(legacy.stdout) != all_expected
    guarded = _run_powershell(executable, legacy_mode + WINDOWS_NATIVE_MODE_GUARD + native_call)
    if shell == "powershell":
        assert guarded.returncode == 1
        assert guarded.stdout == ""
    else:
        assert guarded.returncode == 0
        assert json.loads(guarded.stdout) == all_expected
