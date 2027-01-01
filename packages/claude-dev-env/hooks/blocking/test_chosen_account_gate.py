"""Prove the chosen account gate over generated process chains."""

from __future__ import annotations

import chosen_account_gate
import pytest
from hypothesis import given
from hypothesis import strategies as st

from chosen_account_gate import Program, is_account_chosen
from hooks_constants import windows_process_chain as process_chain
from hooks_constants.chosen_account_gate_constants import TERMINAL_WINDOW_NAME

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


@pytest.mark.parametrize(
    "runtime_path",
    [
        SESSION.path,
        "c:/users/a/appdata/local/claude-data/claude_pzs8sxrjxfjjc/claude-code/2.1/x/claude.exe",
    ],
)
def test_the_desktop_app_session_passes_from_either_data_folder(runtime_path: str) -> None:
    session = Program(runtime_path, SESSION.all_arguments)
    assert is_account_chosen(
        {"CLAUDE_CODE_ENTRYPOINT": "claude-desktop"}, [session, DESKTOP, EXPLORER]
    )
    assert not is_account_chosen({}, [session, session, DESKTOP, EXPLORER])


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


@given(MARKS, ARGUMENTS, SOME_SHELLS, st.data())
def test_a_window_a_session_opened_is_stopped_unless_explorer_carries_the_mark_too(
    all_marks: dict[str, str],
    all_arguments: list[str],
    all_shells: list[Program],
    data: st.DataObject,
) -> None:
    marked = data.draw(st.integers(0, len(all_shells)))
    own, *all_above = [
        Program(each.path, each.all_arguments, index == marked)
        for index, each in enumerate(
            [Program(ALL_CLAUDE_PATHS[0], tuple(all_arguments)), *all_shells]
        )
    ]
    assert not is_account_chosen(all_marks, [own, *all_above, EXPLORER])
    assert is_account_chosen(all_marks, [own, *all_above, Program(EXPLORER.path, (), True)])


ALL_DAEMON_ROWS = {
    1: (0, "claude.exe", ("rc", "--spawn=worktree")),
    2: (1, "claude.exe", ("--print", "--sdk-url", "u")),
    3: (2, "cde-hooks.exe", ("call", "claude", "UserPromptSubmit")),
    4: (1, "claude.exe", ("--print",)),
    5: (4, "cde-hooks.exe", ("call", "claude", "UserPromptSubmit")),
    6: (2, "cde-hooks.exe", ("call", "cursor", "beforeSubmitPrompt")),
    7: (0, "cde-hooks.exe", ("serve", "--state-dir", "s")),
    8: (7, "python.exe", ()),
    9: (8, "claude.exe", ("--print",)),
    10: (9, "cde-hooks.exe", ("call", "claude", "UserPromptSubmit")),
    11: (7, "python.exe", ()),
    12: (2, "cde-hooks.exe", ("call", "claude", "UserPromptSubmit")),
}


@pytest.mark.parametrize(
    ("caller", "daemon_parent", "all_expected", "is_allowed"),
    [
        pytest.param("3", 0, [7, 2, 1], True, id="remote-control"),
        pytest.param("5", 0, [7, 4, 1], False, id="unattended"),
        pytest.param("", 0, [7], False, id="no-caller"),
        pytest.param("99", 0, [7], False, id="caller-gone"),
        pytest.param("2", 0, [7], False, id="number-reused"),
        pytest.param("12", 0, [7], False, id="number-reused-by-a-later-call"),
        pytest.param("6", 6, [7], False, id="another-runtime-that-started-the-daemon"),
        pytest.param("10", 0, [7, 9, 8, 7], False, id="run-a-daemon-hook-started"),
    ],
)
def test_the_daemon_judges_the_session_that_called_it(
    monkeypatch: pytest.MonkeyPatch,
    caller: str,
    daemon_parent: int,
    all_expected: list[int],
    is_allowed: bool,
) -> None:
    all_rows = {**ALL_DAEMON_ROWS, 7: (daemon_parent, *ALL_DAEMON_ROWS[7][1:])}
    all_listed = {
        each: process_chain._Listed(parent, each, name)
        for each, (parent, name, _) in all_rows.items()
    }
    monkeypatch.setattr(process_chain.os, "getpid", lambda: 11)
    monkeypatch.setattr(process_chain, "_all_listed", lambda: all_listed)
    monkeypatch.setattr(
        process_chain,
        "_path_and_arguments",
        lambda each: (f"C:\\{each}\\{all_rows[each][1]}", all_rows[each][2]),
    )
    monkeypatch.setattr(process_chain, "_all_variable_names", lambda each: frozenset())
    monkeypatch.setenv("CDE_HOOKS_CALLER_PID", caller)
    chain = chosen_account_gate.read_chain()
    assert [int(each.path.split("/")[1]) for each in chain] == all_expected
    assert is_account_chosen({"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}, chain) is is_allowed
