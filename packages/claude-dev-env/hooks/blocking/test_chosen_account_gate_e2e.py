"""Start a stand-in Claude through every live route and read what the account gate answers."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import chosen_account_gate as gate

COMPILER = Path("C:/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe")
STAND_IN = """
using System.Diagnostics;
static class StandIn { static int Main() {
  var start = new ProcessStartInfo(@"PYTHON", "-I -S \\"GATE\\"") { UseShellExecute = false };
  using (var hook = Process.Start(start)) { hook.WaitForExit(); return hook.ExitCode; } } }
"""


@pytest.fixture(scope="module")
def stand_in(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if sys.platform != "win32":
        pytest.skip("the gate reads Windows process chains")
    folder = tmp_path_factory.mktemp("bin")
    source = folder / "stand_in.cs"
    source.write_text(
        STAND_IN.replace("PYTHON", Path(sys.executable).as_posix()).replace(
            "GATE", Path(gate.__file__).as_posix()
        ),
        encoding="utf-8",
    )
    program = folder / "claude.exe"
    subprocess.run([str(COMPILER), "-nologo", f"-out:{program}", str(source)], check=True)
    return program


@pytest.mark.parametrize("named_home", ["", "C:/picked"])
@pytest.mark.parametrize("route", ["direct", "pwsh", "powershell", "cmd", "bash", "node", "python"])
def test_every_live_route_is_stopped_unless_it_names_an_account(
    stand_in: Path, route: str, named_home: str
) -> None:
    program = stand_in.as_posix()
    all_routes = {
        "direct": [program, "--print"],
        "pwsh": ["pwsh", "-NoProfile", "-Command", f"& '{program}' --print"],
        "powershell": ["powershell", "-NoProfile", "-Command", f"& '{program}' --print"],
        "cmd": ["cmd", "/c", str(stand_in), "--print"],
        "bash": ["C:/Program Files/Git/bin/bash.exe", "-c", f"'{program}' --print; true"],
        "node": [
            "node",
            "-e",
            f"require('child_process').spawnSync('{program}',['--print'],{{stdio:'inherit'}})",
        ],
        "python": [
            sys.executable,
            "-c",
            f"import subprocess;subprocess.run(['{program}','--print'])",
        ],
    }
    environment = {
        name: text for name, text in os.environ.items() if not name.upper().startswith("CLAUDE")
    }
    environment["CLAUDE_CONFIG_DIR"] = named_home
    environment["USERPROFILE"] = str(stand_in.parent)
    all_command = all_routes[route]
    done = subprocess.run(
        [shutil.which(all_command[0]) or all_command[0], *all_command[1:]],
        env=environment,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    if named_home:
        assert done.stdout == "", done.stderr
    else:
        assert json.loads(done.stdout)["decision"] == "block", done.stderr
