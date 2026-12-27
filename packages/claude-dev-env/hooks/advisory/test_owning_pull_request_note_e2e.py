"""Run the owner note over a scratch repository, with a stand-in for GitHub's open pull request list."""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import time
from collections.abc import Callable
from contextvars import copy_context
from pathlib import Path
from types import SimpleNamespace

import pytest

from advisory import owning_pull_request_note as note
from hooks_constants import owning_pull_request_constants as owning
from hooks_constants import pull_request_openings_constants as openings
from hooks_constants.gate_run_reads_constants import KILL_GRACE_SECONDS

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
OPENING_TOOL_NAME = "mcp__github__create_pull_request"
STAND_IN_START = f"""import pathlib, subprocess, sys
sys.path.insert(0, {str(PACKAGE_ROOT / "hooks")!r})
from hooks_constants import owning_pull_request_constants as owning
from hooks_constants import pull_request_openings_constants as openings
start_program = subprocess.Popen.__init__
def start_stand_in(self, all_words, *all_values, **all_options):
    if pathlib.Path(all_words[0]).stem == "gh":
        stand_in_path = pathlib.Path(__file__).with_name("gh.py")
        all_words = [sys.executable, "-I", str(stand_in_path), *all_words[1:]]
    start_program(self, all_words, *all_values, **all_options)
subprocess.Popen.__init__ = start_stand_in
"""
WIDE_LIMITS = """owning.NOTE_SECONDS = owning.READ_SECONDS = owning.LIST_SECONDS = 600
openings.READ_SECONDS = 600
"""
STUCK_LIST = """import os, pathlib, time
with pathlib.Path(__file__).with_name(f"{os.getpid()}.ticks").open("ab", buffering=0) as ticks:
    for _ in range(3000):
        ticks.write(b".")
        time.sleep(0.1)
"""
CUT_LIST = '[{"number": 7, "headRef'


def _git(checkout: Path, *all_words: str) -> str:
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.com")
    return subprocess.run(
        ["git", *identity, *all_words], cwd=checkout, check=True, capture_output=True, text=True
    ).stdout.strip()


def _branch(checkout: Path, name: str, start: str, all_paths: list[str]) -> None:
    _git(checkout, "switch", "-c", name, start)
    for each_path in all_paths:
        (checkout / each_path).write_text(f"{name}\n", encoding="utf-8")
    _git(checkout, "add", ".")
    _git(checkout, "commit", "-m", name)


@pytest.fixture(scope="module")
def checkout(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("checkout")
    _git(folder, "init", "-b", "main")
    _git(folder, "remote", "add", "origin", "https://github.com/o/r.git")
    _git(folder, "commit", "--allow-empty", "-m", "base")
    _git(folder, "update-ref", "refs/remotes/origin/main", "HEAD")
    _branch(folder, "badge-colors", "origin/main", ["badge.py"])
    _branch(folder, "stacked", "badge-colors", ["badge.py"])
    _branch(folder, "second-fix", "origin/main", ["badge.py", "uv.lock"])
    _branch(folder, "half-new", "origin/main", ["badge.py", "a.py"])
    _branch(folder, "release-please--branches--main", "origin/main", ["badge.py"])
    _branch(folder, "wide", "origin/main", ["a.py", "b.py", "c.py"])
    (folder / "wide").mkdir()
    _branch(folder, "panel-colors", "origin/main", ["badge.py"])
    _branch(folder, "on-panel-colors", "panel-colors", ["badge.py"])
    _branch(folder, "second-floor", "on-panel-colors", ["badge.py"])
    _git(folder, "switch", "-c", "moved", "panel-colors")
    _git(folder, "mv", "badge.py", "marker.py")
    _git(folder, "commit", "-m", "move")
    _git(folder, "update-ref", "refs/remotes/origin/old-names", "panel-colors")
    _git(folder, "switch", "panel-colors")
    _git(folder, "commit", "--allow-empty", "-m", "the parent moves on")
    _git(folder, "switch", "wide")
    for each_name in ("badge-colors", "stacked", "second-fix", "panel-colors", "on-panel-colors"):
        _git(folder, "update-ref", f"refs/remotes/origin/{each_name}", each_name)
        _git(folder, "branch", "-D", each_name)
    return folder


def _request(checkout: Path, **changed_fields: object) -> dict[str, object]:
    return {
        "number": 7,
        "headRefName": "badge-colors",
        "baseRefName": "main",
        "headRefOid": _git(checkout, "rev-parse", "origin/badge-colors"),
        "isCrossRepository": False,
        "files": [{"path": "badge.py"}, {"path": "other.py"}],
        **changed_fields,
    }


def _printed(
    checkout: Path,
    monkeypatch: pytest.MonkeyPatch,
    head: str,
    listed: str | None,
    needed_word: str = "gh",
    command: str = "",
    paged: str = "",
    all_calls: list[tuple[str, ...]] | None = None,
    tool_input: dict[str, str] | None = None,
) -> str:
    def child_stdout(all_words: tuple[str, ...], *_all_limits: object) -> str | None:
        if all_calls is not None:
            all_calls.append(tuple(all_words))
        if "api" in all_words:
            return paged
        return listed if needed_word in all_words else CUT_LIST

    command = command or f"gh pr create --head {head} --base main --title t --body b"
    payload = {"tool_name": "Bash", "cwd": str(checkout), "tool_input": {"command": command}}
    if tool_input:
        payload = {"tool_name": OPENING_TOOL_NAME, "cwd": str(checkout), "tool_input": tool_input}
    output, errors = io.StringIO(), io.StringIO()
    monkeypatch.setattr(note, "child_stdout", child_stdout)
    monkeypatch.setattr(owning, "NOTE_SECONDS", 600)
    monkeypatch.setattr(owning, "READ_SECONDS", 600)
    monkeypatch.setattr(openings, "READ_SECONDS", 600)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    monkeypatch.setattr(sys, "stdout", output)
    monkeypatch.setattr(sys, "stderr", errors)
    assert note.run_context_hook(note.owning_note) == 0
    assert errors.getvalue() == ""
    return output.getvalue()


@pytest.mark.parametrize(
    ("head", "changed_fields", "is_noted"),
    [
        ("second-fix", {}, True),
        ("half-new", {}, False),
        ("badge-colors", {}, False),
        ("badge-colors", {"isCrossRepository": True, "headRefOid": "0" * 40}, True),
        ("stacked", {"headRefOid": "0" * 40}, False),
        ("stacked", {"headRefOid": "0" * 40, "isCrossRepository": True}, True),
        ("second-fix", {"headRefName": "release-please--branches--main"}, False),
        ("release-please--branches--main", {}, False),
        ("second-fix", {"files": None}, False),
    ],
)
def test_note_names_the_open_pull_request_that_holds_most_files(
    checkout: Path,
    monkeypatch: pytest.MonkeyPatch,
    head: str,
    changed_fields: dict[str, object],
    is_noted: bool,
) -> None:
    listed = json.dumps([_request(checkout, **changed_fields)])
    printed = _printed(checkout, monkeypatch, head, listed)
    assert bool(printed) == is_noted, printed
    if is_noted:
        hook_output = json.loads(printed)["hookSpecificOutput"]
        assert set(hook_output) == {"hookEventName", "additionalContext"}
        assert "#7 (1 of 1)" in hook_output["additionalContext"]


@pytest.mark.parametrize("is_fork", [False, True])
@pytest.mark.parametrize(
    ("head", "base"), [("on-panel-colors", "panel-colors"), ("second-floor", "on-panel-colors")]
)
def test_a_pull_request_below_that_moved_on_is_not_named(
    checkout: Path, monkeypatch: pytest.MonkeyPatch, head: str, base: str, is_fork: bool
) -> None:
    tip = _git(checkout, "rev-parse", "origin/panel-colors")
    lowest = _request(
        checkout, headRefName="panel-colors", headRefOid=tip, isCrossRepository=is_fork
    )
    middle = {
        **lowest,
        "number": 9,
        "headRefName": "on-panel-colors",
        "baseRefName": "panel-colors",
        "headRefOid": "0" * 40,
        "isCrossRepository": False,
    }
    command = f"gh pr create --head {head} --base {base} --title t --body b"
    second_middle = {**middle, "number": 10, "baseRefName": "main"}
    listed = json.dumps([lowest, middle, second_middle])
    printed = _printed(checkout, monkeypatch, head, listed, command=command)
    assert bool(printed) == is_fork, printed


@pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")
@pytest.mark.parametrize("listed", [None, CUT_LIST, '["x"]'])
def test_unusable_github_answer_gives_no_note(
    checkout: Path, monkeypatch: pytest.MonkeyPatch, listed: str | None
) -> None:
    assert _printed(checkout, monkeypatch, "second-fix", listed) == ""


@pytest.mark.parametrize("failed_word", ["rev-list", "for-each-ref", "--show-current"])
def test_a_failed_git_answer_gives_no_note(
    checkout: Path, monkeypatch: pytest.MonkeyPatch, failed_word: str
) -> None:
    read = note.read

    def read_all_but_one(all_words: tuple[str, ...], *all_values: object) -> str | None:
        return None if failed_word in all_words else read(all_words, *all_values)

    all_files = [{"path": each_path} for each_path in ("a.py", "b.py", "c.py")]
    listed = json.dumps([_request(checkout, files=all_files)])
    command = "gh pr create --base main --title t --body b"
    assert "#7 (3 of 3)" in _printed(checkout, monkeypatch, "", listed, command=command)
    monkeypatch.setattr(note, "read", read_all_but_one)
    assert _printed(checkout, monkeypatch, "", listed, command=command) == ""


def test_a_head_named_by_a_shell_variable_gives_no_note(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    listed = json.dumps([_request(checkout, files=[{"path": "a.py"}, {"path": "b.py"}])])
    assert "#7 (2 of 3)" in _printed(checkout, monkeypatch, "wide", listed)
    assert _printed(checkout, monkeypatch, '"$B"', listed) == ""


def test_a_pull_request_above_the_new_one_is_not_named(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    child = _request(checkout, headRefName="child", baseRefName="second-fix")
    grandchild = {**child, "number": 8, "headRefName": "grandchild", "baseRefName": "child"}
    assert _printed(checkout, monkeypatch, "second-fix", json.dumps([child, grandchild])) == ""


def test_an_owner_of_two_new_pull_requests_is_named_once(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    create = "gh pr create --head {} --base main --title t --body b"
    command = f"{create.format('second-fix')} && {create.format('half-new')}"
    all_files = [{"path": "badge.py"}, {"path": "a.py"}]
    listed = json.dumps([_request(checkout, files=all_files)])
    printed = _printed(checkout, monkeypatch, "", listed, command=command)
    assert printed.count("#7") == 1, printed


@pytest.mark.parametrize("owner_path", ["badge.py", "marker.py"])
def test_a_moved_file_counts_once_under_its_old_or_new_name(
    checkout: Path, monkeypatch: pytest.MonkeyPatch, owner_path: str
) -> None:
    listed = json.dumps([_request(checkout, files=[{"path": owner_path}])])
    command = "gh pr \\\nnew --head moved --base old-names --title t --body b"
    assert "#7 (1 of 1)" in _printed(checkout, monkeypatch, "", listed, command=command)


def test_note_uses_the_oldest_list_when_the_other_two_are_cut_off(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    listed = json.dumps([_request(checkout)])
    printed = _printed(checkout, monkeypatch, "second-fix", listed, needed_word="sort:created-asc")
    assert "#7 (1 of 1)" in printed


def test_note_covers_a_workflow_that_opens_the_pull_request(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    command = "gh workflow run open-pr-as-app.yml -f head=second-fix -f base=main -f title=t"
    listed = json.dumps([_request(checkout)])
    assert "#7 (1 of 1)" in _printed(checkout, monkeypatch, "", listed, command=command)


def test_note_names_three_owners_with_most_files_first(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    all_paths = [{"path": each_path} for each_path in ("a.py", "b.py", "c.py")]
    base_commit = _git(checkout, "rev-parse", "origin/main")
    all_requests = [
        _request(checkout, number=1, headRefName="one", files=all_paths[:2]),
        _request(checkout, number=2, headRefName="two", files=all_paths),
        _request(checkout, number=3, headRefName="three", files=all_paths[:2]),
        _request(checkout, number=4, headRefName="four", files=all_paths),
        _request(checkout, number=5, headRefName="wide", files=all_paths),
        _request(checkout, number=6, headRefName="x", headRefOid=base_commit, files=all_paths),
    ]
    listed = json.dumps(all_requests)
    printed = _printed(checkout, monkeypatch, "o:wide --repo o/r", listed, needed_word="o/r")
    assert ": #4 (3 of 3), #2 (3 of 3), #3 (2 of 3)." in printed
    unread_command = "git commit --allow-empty -m x && gh pr create --base main --title t --body b"
    assert _printed(checkout, monkeypatch, "", listed, command=unread_command) == ""


def _installed_note_output(
    checkout: Path,
    monkeypatch: pytest.MonkeyPatch,
    folder: Path,
    listing_program: str,
    start_text: str,
    command: str = "",
) -> str:
    settings = json.loads((PACKAGE_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8-sig"))
    [hook_command] = [
        each_hook["command"]
        for each_group in settings["hooks"]["PreToolUse"]
        for each_hook in each_group["hooks"]
        if each_hook["command"].endswith("owning_pull_request_note.py")
        and re.fullmatch(each_group["matcher"], OPENING_TOOL_NAME)
    ]
    script_path = hook_command.removeprefix("python3 ").replace(
        "${CLAUDE_PLUGIN_ROOT}", str(PACKAGE_ROOT)
    )
    (folder / "sitecustomize.py").write_text(STAND_IN_START + start_text, encoding="utf-8")
    (folder / "gh.py").write_text(listing_program, encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(folder))
    all_fields = {"owner": "o", "repo": "r", "head": "second-fix", "base": "main", "title": "t"}
    opening = {
        "tool_name": "Bash" if command else OPENING_TOOL_NAME,
        "cwd": str(checkout),
        "tool_input": {"command": command} if command else all_fields,
    }
    return subprocess.run(
        [sys.executable, script_path],
        input=json.dumps(opening),
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def _growing_stand_ins(folder: Path) -> list[str]:
    size_by_path = {each_path: each_path.stat().st_size for each_path in folder.glob("*.ticks")}
    time.sleep(3)
    return [
        each_path.stem
        for each_path in folder.glob("*.ticks")
        if each_path.stat().st_size != size_by_path.get(each_path)
    ]


def test_installed_hook_names_the_owner(
    checkout: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    listing_program = f"print({json.dumps([_request(checkout)])!r})"
    printed = _installed_note_output(checkout, monkeypatch, tmp_path, listing_program, WIDE_LIMITS)
    assert "#7 (1 of 1)" in json.loads(printed)["hookSpecificOutput"]["additionalContext"]


@pytest.mark.parametrize(
    ("seconds_gone", "expected_list_ends"),
    [(0, [12] * 3), (10, [14] * 3), (14, [])],
    ids=["lists-start-at-once", "lists-start-late", "no-time-left"],
)
def test_every_list_ends_before_the_whole_check_does(
    checkout: Path,
    monkeypatch: pytest.MonkeyPatch,
    seconds_gone: int,
    expected_list_ends: list[int],
) -> None:
    clock = SimpleNamespace(seconds=0.0)
    all_list_ends: list[float] = []

    def branch_read(*_all_values: object) -> str:
        clock.seconds += seconds_gone
        return "second-fix"

    def child_stdout(_all_words: object, seconds: float, *_all_values: object) -> None:
        all_list_ends.append(clock.seconds + seconds)

    def answer(read: Callable[[float], str], seconds: float, _read_slice: object) -> str:
        return read(seconds)

    monkeypatch.setattr(note, "time", SimpleNamespace(monotonic=lambda: clock.seconds))
    monkeypatch.setattr(note, "read", branch_read)
    monkeypatch.setattr(note, "child_stdout", child_stdout)
    monkeypatch.setattr(note, "answer_within_allowance", answer)
    tool_input = {"command": "gh pr create --title t --body b"}
    all_hook_fields = {"tool_name": "Bash", "cwd": str(checkout), "tool_input": tool_input}
    copy_context().run(note.owning_note, all_hook_fields)
    assert all_list_ends == expected_list_ends
    assert max(all_list_ends, default=0) + KILL_GRACE_SECONDS <= owning.NOTE_SECONDS


@pytest.mark.parametrize(
    "command",
    [
        "",
        "gh pr create --head second-fix --title t --body b"
        " && gh pr create --head half-new --title t --body b",
    ],
    ids=["one-create", "two-creates"],
)
def test_installed_hook_leaves_no_stuck_list_running(
    checkout: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, command: str
) -> None:
    printed = _installed_note_output(checkout, monkeypatch, tmp_path, STUCK_LIST, "", command)
    assert printed == ""
    assert list(tmp_path.glob("*.ticks"))
    give_up_at = time.monotonic() + 60
    while (all_running := _growing_stand_ins(tmp_path)) and time.monotonic() < give_up_at:
        continue
    assert all_running == []


def test_note_reads_paths_from_the_repository_root(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    listed = json.dumps([_request(checkout)])
    _git(checkout, "config", "diff.relative", "true")
    try:
        printed = _printed(checkout / "wide", monkeypatch, "second-fix", listed)
    finally:
        _git(checkout, "config", "--unset", "diff.relative")
    assert "#7 (1 of 1)" in printed


@pytest.mark.parametrize("repository", ["example.com/o/r", "git@example.com:o/r"])
def test_a_repository_on_another_host_is_never_listed(
    checkout: Path, monkeypatch: pytest.MonkeyPatch, repository: str
) -> None:
    listed = json.dumps([_request(checkout)])
    printed = _printed(checkout, monkeypatch, f"second-fix --repo {repository}", listed)
    assert printed == ""


@pytest.mark.parametrize("repository", ["github.com/o/r", "https://github.com/o/r"])
def test_a_github_repository_written_in_full_is_still_listed(
    checkout: Path, monkeypatch: pytest.MonkeyPatch, repository: str
) -> None:
    listed = json.dumps([_request(checkout)])
    printed = _printed(checkout, monkeypatch, f"second-fix --repo {repository}", listed)
    assert "#7 (1 of 1)" in printed


def test_a_file_past_the_listed_hundred_is_still_counted(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    all_listed = [{"path": f"other{each}.py"} for each in range(100)]
    listed = json.dumps([_request(checkout, files=all_listed)])
    printed = _printed(checkout, monkeypatch, "second-fix", listed, paged="x.py\nbadge.py\n")
    assert "#7 (1 of 1)" in printed


def test_two_openings_in_one_command_list_once(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    all_calls: list[tuple[str, ...]] = []
    listed = json.dumps([_request(checkout)])
    command = (
        "gh pr create --head second-fix --base main --title t --body b && "
        "gh pr create --head half-new --base main --title t --body b"
    )
    _printed(checkout, monkeypatch, "", listed, command=command, all_calls=all_calls)
    assert len([each for each in all_calls if "list" in each]) == len(owning.ALL_LIST_ORDERS)


def test_a_tool_call_compares_the_head_github_holds(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    listed = json.dumps([_request(checkout, files=[{"path": "a.py"}, {"path": "b.py"}])])
    wide_commit = _git(checkout, "rev-parse", "wide")
    monkeypatch.setattr(note, "pushed_commit_of", lambda _opening: wide_commit, raising=False)
    tool_input = {"owner": "o", "repo": "r", "head": "fork:second-fix", "base": "main"}
    printed = _printed(checkout, monkeypatch, "", listed, tool_input=tool_input)
    assert "#7 (2 of 3)" in printed


def test_a_pushed_commit_the_clone_lacks_falls_back_to_the_tracking_branch(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    listed = json.dumps([_request(checkout)])
    monkeypatch.setattr(note, "pushed_commit_of", lambda _opening: "0" * 40)
    tool_input = {"owner": "o", "repo": "r", "head": "old-names", "base": "main"}
    printed = _printed(checkout, monkeypatch, "", listed, tool_input=tool_input)
    assert "#7 (1 of 1)" in printed


@pytest.mark.parametrize(
    ("head", "pushed_ref"), [("old-names", "origin/main"), ("fork:old-names", None)]
)
def test_a_tool_call_never_swaps_in_another_head(
    checkout: Path, monkeypatch: pytest.MonkeyPatch, head: str, pushed_ref: str | None
) -> None:
    listed = json.dumps([_request(checkout)])
    pushed_commit = _git(checkout, "rev-parse", pushed_ref) if pushed_ref else None
    monkeypatch.setattr(note, "pushed_commit_of", lambda _opening: pushed_commit)
    tool_input = {"owner": "o", "repo": "r", "head": head, "base": "main"}
    assert _printed(checkout, monkeypatch, "", listed, tool_input=tool_input) == ""


def test_a_full_list_is_read_to_the_end_before_ranking(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    all_listed = [{"path": "a.py"}, {"path": "b.py"}]
    all_listed += [{"path": f"other{each}.py"} for each in range(98)]
    listed = json.dumps([_request(checkout, files=all_listed)])
    printed = _printed(checkout, monkeypatch, "wide", listed, paged="c.py\n")
    assert "#7 (3 of 3)" in printed


def test_a_configured_base_branch_is_the_base_compared(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    listed = json.dumps([_request(checkout)])
    setting = "branch.second-fix.gh-merge-base"
    _git(checkout, "config", setting, "badge-colors")
    command = "gh pr create --head second-fix --title t --body b"
    try:
        printed = _printed(checkout, monkeypatch, "", listed, command=command)
    finally:
        _git(checkout, "config", "--unset", setting)
    assert printed == ""


def test_no_file_list_is_read_for_a_pull_request_that_cannot_be_named(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    all_calls: list[tuple[str, ...]] = []
    all_listed = [{"path": f"other{each}.py"} for each in range(100)]
    release = _request(checkout, headRefName="release-please--branches--main", files=all_listed)
    _printed(checkout, monkeypatch, "second-fix", json.dumps([release]), all_calls=all_calls)
    assert not [each for each in all_calls if "api" in each]


def test_a_fork_head_does_not_claim_the_branches_above_its_bare_name(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    above = _request(checkout, baseRefName="second-fix", headRefOid="0" * 40)
    printed = _printed(
        checkout, monkeypatch, "alice:second-fix --repo o/r", json.dumps([above]), "o/r"
    )
    assert "#7 (1 of 1)" in printed


def test_an_own_owner_prefix_keeps_the_stack_above_excluded(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    above = _request(checkout, baseRefName="second-fix", headRefOid="0" * 40)
    printed = _printed(checkout, monkeypatch, "o:second-fix", json.dumps([above]))
    assert printed == ""
