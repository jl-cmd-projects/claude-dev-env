"""Prove the chosen account gate over generated process chains and through live shells."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from hypothesis import given
from hypothesis import strategies as st

import chosen_account_gate as gate
from chosen_account_gate import Program, is_account_chosen
from hooks_constants.chosen_account_gate_constants import TERMINAL_WINDOW_NAME

COMPILER = Path("C:/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe")
STAND_IN = """
using System.Diagnostics;
static class StandIn { static int Main() {
  var start = new ProcessStartInfo(@"PYTHON", "\\"GATE\\"") { UseShellExecute = false };
  using (var hook = Process.Start(start)) { hook.WaitForExit(); return hook.ExitCode; } } }
"""
DESKTOP = Program("c:/program files/windowsapps/claude_1/app/claude.exe")
SESSION = Program(
    "c:/users/a/appdata/roaming/claude/claude-code/2.1/x/claude.exe",
    ("--output-format", "stream-json"),
)
EXPLORER = Program("c:/windows/explorer.exe")
ALL_CLAUDE_PATHS = (
    "c:/users/a/.local/bin/claude.exe",
    "c:/users/a/.local/share/claude/versions/2.1/claude.exe",
    "c:/users/a/appdata/roaming/claude/claude-code/2.1/x/claude.exe",
    "c:/python313/lib/site-packages/claude_agent_sdk/_bundled/claude.exe",
    "claude.exe",
    "c:/users/a/.local/bin/claude.exe.old.1797995873378.70380",
    "c:/users/a/.local/share/claude/versions/2.1.358",
)
SCRIPT = "C:\\npm\\node_modules\\@anthropic-ai\\claude-code\\cli.js"
ALL_SHELL_NAMES = (
    "cmd.exe",
    "pwsh.exe",
    "powershell.exe",
    "bash.exe",
    "node.exe",
    "python.exe",
    "windowsterminal.exe",
)
SHELLS = st.lists(
    st.sampled_from([Program(f"c:/tools/{each}") for each in ALL_SHELL_NAMES]), max_size=4
)
SOME_SHELLS = SHELLS.filter(bool)
OWN_PATHS = st.sampled_from(ALL_CLAUDE_PATHS)
ARGUMENTS = st.lists(st.sampled_from(["--model", "opus", "hello", "--resume", "--bg"]), max_size=4)
UNATTENDED = st.sampled_from(["-p", "-cp", "--print", "--output-format=json", "--input-format"])
MARKS = st.dictionaries(
    st.sampled_from(
        ["CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CONFIG_DIR"]
    ),
    st.sampled_from(["", " ", "1", "cli", "sdk-py", "claude-desktop"]),
).filter(lambda all_marks: not all_marks.get("CLAUDE_CONFIG_DIR", "").strip())


@given(MARKS, OWN_PATHS, ARGUMENTS, SHELLS, SOME_SHELLS, st.sampled_from([SESSION, DESKTOP]))
def test_no_run_under_a_session_starts_without_an_account(
    all_marks: dict[str, str],
    path: str,
    all_arguments: list[str],
    all_hook_shells: list[Program],
    all_shells: list[Program],
    starter: Program,
) -> None:
    chain = [
        *all_hook_shells,
        Program(path, tuple(all_arguments)),
        *all_shells,
        starter,
        DESKTOP,
        EXPLORER,
    ]
    assert not is_account_chosen(all_marks, chain)


@given(MARKS, OWN_PATHS, ARGUMENTS, UNATTENDED, SOME_SHELLS, st.booleans())
def test_no_unattended_run_starts_without_an_account(
    all_marks: dict[str, str],
    path: str,
    all_arguments: list[str],
    flag: str,
    all_shells: list[Program],
    has_explorer: bool,
) -> None:
    chain = [
        Program(path, (*all_arguments, flag)),
        *all_shells,
        *([EXPLORER] if has_explorer else []),
    ]
    assert not is_account_chosen(all_marks, chain)


@given(MARKS, OWN_PATHS, ARGUMENTS, SHELLS)
def test_no_detached_run_starts_without_an_account(
    all_marks: dict[str, str], path: str, all_arguments: list[str], all_shells: list[Program]
) -> None:
    own = Program(path, tuple(all_arguments))
    marked = Program(path, tuple(all_arguments), is_session_child=True)
    service = Program("c:/windows/system32/services.exe")
    assert not is_account_chosen(all_marks, [marked, *all_shells])
    all_plain = [each for each in all_shells if each.name != TERMINAL_WINDOW_NAME]
    assert not is_account_chosen(all_marks, [own, *all_plain, service])
    assert not is_account_chosen(
        {**all_marks, "CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}, [own, *all_shells]
    )


@given(OWN_PATHS, ARGUMENTS, SHELLS)
def test_a_person_still_passes_after_explorer_restarts(
    path: str, all_arguments: list[str], all_shells: list[Program]
) -> None:
    own = Program(path, tuple(all_arguments))
    assert is_account_chosen({"CLAUDE_CODE_ENTRYPOINT": "cli"}, [own, *all_shells])


@pytest.mark.parametrize(("is_session_child", "is_allowed"), [(False, True), (True, False)])
def test_a_terminal_window_a_service_opened_passes_only_for_a_person(
    is_session_child: bool, is_allowed: bool
) -> None:
    chain = [
        Program(ALL_CLAUDE_PATHS[0]),
        Program("c:/tools/pwsh.exe", is_session_child=is_session_child),
        Program(f"c:/tools/{TERMINAL_WINDOW_NAME}"),
        Program("c:/windows/system32/svchost.exe"),
        Program("c:/windows/system32/services.exe"),
    ]
    assert is_account_chosen({"CLAUDE_CODE_ENTRYPOINT": "cli"}, chain) is is_allowed


@given(MARKS, ARGUMENTS, SOME_SHELLS)
def test_a_script_run_under_a_session_is_not_taken_for_that_session(
    all_marks: dict[str, str], all_arguments: list[str], all_shells: list[Program]
) -> None:
    own = Program("c:/program files/nodejs/node.exe", (SCRIPT, *all_arguments))
    assert not is_account_chosen(all_marks, [own, *all_shells, SESSION, DESKTOP, EXPLORER])


def test_a_parent_that_exits_mid_read_keeps_the_programs_already_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    psutil = pytest.importorskip("psutil")
    live = psutil.Process()
    exited = Mock(exe=Mock(side_effect=psutil.NoSuchProcess(0)))
    monkeypatch.setattr(psutil.Process, "parents", lambda _process: [live, exited])
    monkeypatch.setenv("CLAUDECODE", "1")
    all_programs = gate.read_chain()
    assert [each.name for each in all_programs] == [Path(live.exe()).name.casefold()]
    assert all_programs[0].is_session_child


@given(MARKS, ARGUMENTS, SHELLS, SOME_SHELLS)
def test_a_person_the_app_and_the_picker_always_pass(
    all_marks: dict[str, str],
    all_arguments: list[str],
    all_hook_shells: list[Program],
    all_shells: list[Program],
) -> None:
    own = Program(ALL_CLAUDE_PATHS[0], tuple(all_arguments))
    assert is_account_chosen(all_marks, [*all_hook_shells, own, *all_shells, EXPLORER])
    assert is_account_chosen(all_marks, [*all_hook_shells, SESSION, DESKTOP, EXPLORER])
    assert is_account_chosen(
        all_marks, [Program(own.path, ("--print", "--sdk-url", "u")), own, *all_shells]
    )
    assert is_account_chosen(
        {**all_marks, "CLAUDE_CONFIG_DIR": "C:/picked"}, [own, *all_shells, SESSION]
    )


@pytest.mark.parametrize(
    ("entrypoint", "is_allowed"), [("sdk-py", False), ("sdk-cli", False), ("claude-desktop", True)]
)
def test_an_unreadable_chain_blocks_only_sdk_runs(entrypoint: str, is_allowed: bool) -> None:
    assert is_account_chosen({"CLAUDE_CODE_ENTRYPOINT": entrypoint}, []) is is_allowed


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
