"""Tests for handoff_packet.py and handoff_packet_gate.py.

The three past handoffs below each named files that only the departing
machine held. The gate must refuse each of them, and must let the same text
through once ``build`` has carried those files in.
"""

from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path

import pytest

import handoff_packet
import handoff_packet_gate
from hooks_constants.handoff_packet_constants import (
    APPENDIX_HEADING,
    BINARY_KIND,
    IN_CHECKOUT_KIND,
    MAXIMUM_DIRECTORY_FILES,
    MAXIMUM_FILE_BYTES,
    MISSING_PRINCIPLES_KIND,
    NOT_INLINED_KIND,
    STALE_KIND,
    TOO_LARGE_KIND,
    TOO_MANY_FILES_KIND,
)
from prompt_principles import load_principles

FOLD_OPEN = "<details><summary>Full detail</summary>"
FOLD_CLOSE = "</details>"


def handoff(fold_body: str, *, include_principles: bool = True) -> str:
    return "\n".join(
        (
            "## What this does",
            "",
            "The checks run ten times faster.",
            "",
            FOLD_OPEN,
            "",
            "## The goal",
            "",
            fold_body,
            "",
            "## Done when",
            "",
            "- The final report is posted.",
            "",
            *((load_principles(), "") if include_principles else ()),
            FOLD_CLOSE,
            "",
        )
    )


@pytest.fixture
def project_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "project-files"
    folder.mkdir()
    monkeypatch.setattr(handoff_packet, "default_local_roots", lambda: (folder,))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    return folder


def write(location: Path, text: str) -> Path:
    location.parent.mkdir(parents=True, exist_ok=True)
    location.write_text(text, encoding="utf-8")
    return location


def ci_optimization_handoff(project_files: Path) -> str:
    """The Dec 18 ci-10x handoff that ci-optimization's threads could not open.

    Its paths were relative to the departing project's files folder, so the new
    channel's threads were told to rebuild the files from GitHub until the
    bundle was sent by hand.
    """
    write(project_files / "ci-10x/plan.md", "# Ten times faster checks\n\nSuite weights first.\n")
    write(project_files / "briefs/COMMON-BRIEF.md", "Run session setup first.\n")
    write(project_files / "agent-status/page.html", "<p>status</p>\n")
    write(project_files / ".task-notes/cmsg_01ci10x/working-notes.md", "Pull request 12644 next.\n")
    return handoff(
        "The plan is in `ci-10x/plan.md` and every thread reads `briefs/COMMON-BRIEF.md`."
        " The status page source is `agent-status/page.html`. Notes so far:"
        " `.task-notes/cmsg_01ci10x/working-notes.md`."
    )


def category_fixes_handoff(project_files: Path) -> str:
    """The Nov 26 write-up that pointed at three patch files and carried none of them."""
    fixes = (
        project_files
        / ".task-notes/cmsg_017LtZc5pYgAYJqdmM7mtxi7QEMan1uRigfsVk4uPfomtC/ci-category-fixes"
    )
    write(
        fixes / "0001-Read-the-clock-once-before-a-loop-that-offsets-it-pe.patch",
        "--- a/x\n+++ b/x\n",
    )
    write(
        fixes / "0002-Resolve-the-check-environment-as-of-the-tree-s-depen.patch",
        "--- a/y\n+++ b/y\n",
    )
    write(
        fixes / "0003-Grade-local-formatting-with-the-Ruff-job-s-own-flags.patch",
        "--- a/z\n+++ b/z\n",
    )
    return handoff(f"The folder is in {fixes.as_posix()}/:\n- ci-category-fixes/")


def temp_file_handoff(tmp_path: Path) -> str:
    """The Dec 14 Codex pool handoff whose notes sat only in a temporary file."""
    notes = write(
        tmp_path / "codex-pool-handoff-notes.md", "Add the hold label to each pull request.\n"
    )
    return handoff(f"My notes are in {notes.as_posix()}.")


@pytest.mark.parametrize(
    "past_handoff",
    [ci_optimization_handoff, category_fixes_handoff],
    ids=["ci-optimization-dec-18", "category-fixes-nov-26"],
)
def test_should_flag_each_past_project_files_handoff(project_files: Path, past_handoff) -> None:
    all_findings = handoff_packet.findings_on_this_machine(past_handoff(project_files))
    assert all_findings
    assert {each.kind for each in all_findings} == {NOT_INLINED_KIND}


def test_should_flag_the_past_temporary_file_handoff(project_files: Path, tmp_path: Path) -> None:
    all_findings = handoff_packet.findings_on_this_machine(temp_file_handoff(tmp_path))
    assert [each.kind for each in all_findings] == [NOT_INLINED_KIND]


def test_should_name_every_file_of_a_named_folder(project_files: Path) -> None:
    all_references = [
        each.reference
        for each in handoff_packet.findings_on_this_machine(category_fixes_handoff(project_files))
    ]
    assert len(all_references) == 3
    assert all(each.endswith(".patch") for each in all_references)


@pytest.mark.parametrize(
    "past_handoff",
    [ci_optimization_handoff, category_fixes_handoff],
    ids=["ci-optimization-dec-18", "category-fixes-nov-26"],
)
def test_should_pass_a_past_handoff_once_built(project_files: Path, past_handoff) -> None:
    packet = handoff_packet.packet_on_this_machine(past_handoff(project_files))
    assert handoff_packet.findings_on_this_machine(packet) == []
    assert APPENDIX_HEADING in packet


def test_should_put_the_contents_inside_the_fold(project_files: Path) -> None:
    packet = handoff_packet.packet_on_this_machine(ci_optimization_handoff(project_files))
    assert packet.index(FOLD_OPEN) < packet.index(APPENDIX_HEADING) < packet.rindex(FOLD_CLOSE)
    assert "Suite weights first." in packet


def test_should_flag_a_copy_that_no_longer_matches_the_file(project_files: Path) -> None:
    packet = handoff_packet.packet_on_this_machine(ci_optimization_handoff(project_files))
    write(project_files / "ci-10x/plan.md", "# Changed plan\n")
    assert [each.kind for each in handoff_packet.findings_on_this_machine(packet)] == [STALE_KIND]
    rebuilt = handoff_packet.packet_on_this_machine(packet)
    assert handoff_packet.findings_on_this_machine(rebuilt) == []
    assert rebuilt.count(APPENDIX_HEADING) == 1


def test_should_flag_a_heading_whose_fence_holds_a_pointer_instead_of_the_file(
    project_files: Path,
) -> None:
    write(project_files / "ci-10x/plan.md", "# Plan\n")
    text = handoff(
        "See `ci-10x/plan.md`.\n\n"
        f"{APPENDIX_HEADING}\n\n### `ci-10x/plan.md`\n\n```text\n(see the file)\n```"
    )
    assert [each.kind for each in handoff_packet.findings_on_this_machine(text)] == [STALE_KIND]


def test_should_carry_a_file_that_holds_code_fences(project_files: Path) -> None:
    write(project_files / "notes.md", "Run:\n\n```sh\nmake\n```\n\n## Later heading\n")
    packet = handoff_packet.packet_on_this_machine(handoff("Read `./notes.md` and `notes/`."))
    assert handoff_packet.findings_on_this_machine(packet) == []


def test_should_skip_paths_that_do_not_exist_here(project_files: Path) -> None:
    text = handoff("Use /tmp/scratch-that-is-not-here/x.md and `fix/export-pagination`.")
    assert handoff_packet.findings_on_this_machine(text) == []


def test_should_skip_installed_tools_under_home(project_files: Path, tmp_path: Path) -> None:
    home = tmp_path / "home"
    write(home / ".claude/hooks/blocking/handoff_packet.py", "print()\n")
    text = handoff("Run ~/.claude/hooks/blocking/handoff_packet.py build draft.md.")
    assert handoff_packet.findings(text, (project_files,), home) == []


def test_should_refuse_a_file_inside_a_git_checkout(project_files: Path, tmp_path: Path) -> None:
    checkout = tmp_path / "app-checkout"
    (checkout / ".git").mkdir(parents=True)
    source = write(checkout / "ci/plan.py", "x = 1\n")
    text = handoff(f"Edit {source.as_posix()}.")
    assert [each.kind for each in handoff_packet.findings_on_this_machine(text)] == [
        IN_CHECKOUT_KIND
    ]
    with pytest.raises(handoff_packet.PacketRefusal):
        handoff_packet.packet_on_this_machine(text)


def test_should_accept_a_repository_path_found_through_the_working_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "app-checkout/.git").mkdir(parents=True)
    write(tmp_path / "app-checkout/docs/contract.md", "# Contract\n")
    write(tmp_path / "loose-notes/today.md", "Not in any repository.\n")
    monkeypatch.chdir(tmp_path)
    text = handoff("Edit `app-checkout/docs/contract.md` on main. See `loose-notes/today.md`.")
    assert [
        (each.reference, each.kind) for each in handoff_packet.findings_on_this_machine(text)
    ] == [("loose-notes/today.md", NOT_INLINED_KIND)]


def test_should_leave_git_files_out_of_a_named_folder(project_files: Path) -> None:
    write(project_files / "bundle/plan.md", "# Plan\n")
    for each_index in range(MAXIMUM_DIRECTORY_FILES + 1):
        write(project_files / f"bundle/nested/.git/objects/{each_index}", "x")
    write(project_files / "bundle/nested/notes/a.md", "a\n")
    all_findings = handoff_packet.findings_on_this_machine(handoff("See `./bundle/`."))
    assert [each.reference for each in all_findings] == [
        "./bundle/nested/notes/a.md",
        "./bundle/plan.md",
    ]


def test_should_refuse_binary_large_and_crowded_files(project_files: Path) -> None:
    (project_files / "shot.png").write_bytes(b"\x89PNG\x00\x00")
    write(project_files / "big.log", "x" * (MAXIMUM_FILE_BYTES + 1))
    for each_index in range(MAXIMUM_DIRECTORY_FILES + 1):
        write(project_files / f"many/{each_index}.txt", "x")
    text = handoff("See `./shot.png`, `./big.log` and `./many/`.")
    with pytest.raises(handoff_packet.PacketRefusal) as refusal:
        handoff_packet.packet_on_this_machine(text)
    assert {each.kind for each in refusal.value.all_findings} == {
        BINARY_KIND,
        TOO_LARGE_KIND,
        TOO_MANY_FILES_KIND,
    }


def test_should_leave_a_handoff_with_no_local_files_unchanged(project_files: Path) -> None:
    text = handoff("Branch `fix/export-pagination` at `abc1234` on GitHub.")
    assert handoff_packet.packet_on_this_machine(text) == text


def test_should_flag_and_inject_missing_working_principles(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], project_files: Path
) -> None:
    draft = handoff("Branch `fix/export-pagination` at `abc1234` on GitHub.", include_principles=False)
    assert [each.kind for each in handoff_packet.findings_on_this_machine(draft)] == [MISSING_PRINCIPLES_KIND]
    assert "Working principles" in (denied_reason(run_gate(monkeypatch, capsys, "mcp__hearthbot__reply", {"text": draft})) or "")
    built = handoff_packet.packet_on_this_machine(draft)
    assert handoff_packet.findings_on_this_machine(built) == [] and load_principles() in built
    assert built.index(FOLD_OPEN) < built.index("## Working principles") < built.rindex(FOLD_CLOSE)
    assert denied_reason(run_gate(monkeypatch, capsys, "mcp__hearthbot__reply", {"text": built})) is None


def run_gate(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tool_name: str,
    tool_input: dict,
) -> str:
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool_name, "tool_input": tool_input}
    monkeypatch.setattr(
        "sys.stdin", io.TextIOWrapper(io.BytesIO(json.dumps(payload).encode("utf-8")))
    )
    assert handoff_packet_gate.main() == 0
    return capsys.readouterr().out


def denied_reason(output: str) -> str | None:
    if not output.strip():
        return None
    decision = json.loads(output)["hookSpecificOutput"]
    assert decision["permissionDecision"] == "deny"
    return decision["permissionDecisionReason"]


@pytest.mark.parametrize(
    ("tool_name", "input_key"),
    [
        ("mcp__hearthbot__reply", "text"),
        ("mcp__hearthbot__start_thread_session", "instructions"),
        ("mcp__hearthbot__message_thread", "message"),
        ("mcp__claude-code-remote__send_message", "message"),
    ],
)
def test_gate_should_deny_the_ci_optimization_handoff_on_each_message_tool(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    project_files: Path,
    tool_name: str,
    input_key: str,
) -> None:
    reason = denied_reason(
        run_gate(
            monkeypatch, capsys, tool_name, {input_key: ci_optimization_handoff(project_files)}
        )
    )
    assert reason is not None
    assert "ci-10x/plan.md" in reason
    assert "handoff_packet.py build" in reason


def test_gate_should_allow_the_built_handoff(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], project_files: Path
) -> None:
    packet = handoff_packet.packet_on_this_machine(ci_optimization_handoff(project_files))
    assert (
        denied_reason(run_gate(monkeypatch, capsys, "mcp__hearthbot__reply", {"text": packet}))
        is None
    )


def test_gate_should_allow_a_reply_that_is_not_a_handoff(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], project_files: Path
) -> None:
    write(project_files / "ci-10x/plan.md", "plan\n")
    reply = {"text": "I updated `ci-10x/plan.md`."}
    assert denied_reason(run_gate(monkeypatch, capsys, "mcp__hearthbot__reply", reply)) is None


def test_gate_should_deny_writing_a_handoff_file_without_a_fold(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], project_files: Path
) -> None:
    write(project_files / "ci-10x/plan.md", "plan\n")
    tool_input = {
        "file_path": str(project_files / "handoffs/ci-10x.md"),
        "content": "Pick up from `ci-10x/plan.md`.",
    }
    assert "ci-10x/plan.md" in (
        denied_reason(run_gate(monkeypatch, capsys, "Write", tool_input)) or ""
    )


@pytest.mark.parametrize("tool_name", ["Write", "Edit", "MultiEdit"])
def test_gate_should_allow_a_script_under_a_handoff_folder(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    project_files: Path,
    tool_name: str,
) -> None:
    notes = write(project_files / "notes.md", "notes\n")
    script = write(project_files / "handoff-tool/read_notes.py", "NOTES = None\n")
    edit = {"old_string": "None", "new_string": f"'{notes.as_posix()}'"}
    tool_input = {
        "file_path": str(script),
        "content": f"NOTES = '{notes.as_posix()}'\n",
        "edits": [edit],
        **edit,
    }
    assert denied_reason(run_gate(monkeypatch, capsys, tool_name, tool_input)) is None


def test_gate_should_deny_an_edit_that_drops_the_contents(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], project_files: Path
) -> None:
    packet = handoff_packet.packet_on_this_machine(ci_optimization_handoff(project_files))
    handoff_file = write(project_files / "handoffs/ci-10x.md", packet)
    tool_input = {
        "file_path": str(handoff_file),
        "old_string": "Suite weights first.",
        "new_string": "(see the file)",
    }
    assert "no longer matches" in (
        denied_reason(run_gate(monkeypatch, capsys, "Edit", tool_input)) or ""
    )


def test_gate_should_deny_sending_a_handoff_file(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], project_files: Path
) -> None:
    handoff_file = write(
        project_files / "out/next-session.md", ci_optimization_handoff(project_files)
    )
    tool_input = {"files": [str(handoff_file)], "caption": "Paste this into the new session."}
    assert "briefs/COMMON-BRIEF.md" in (
        denied_reason(run_gate(monkeypatch, capsys, "SendUserFile", tool_input)) or ""
    )


def test_cli_should_build_then_check_clean(project_files: Path, tmp_path: Path) -> None:
    draft = write(tmp_path / "draft.md", ci_optimization_handoff(project_files))
    built = tmp_path / "built.md"
    module_path = Path(handoff_packet.__file__)
    check_before = subprocess.run(
        ["python3", str(module_path), "check", str(draft)],
        cwd=project_files,
        capture_output=True,
        text=True,
        check=False,
    )
    assert check_before.returncode == 1
    assert "ci-10x/plan.md" in check_before.stderr
    subprocess.run(
        ["python3", str(module_path), "build", str(draft), "-o", str(built)],
        cwd=project_files,
        check=True,
    )
    check_after = subprocess.run(
        ["python3", str(module_path), "check", str(built)],
        cwd=project_files,
        capture_output=True,
        text=True,
        check=False,
    )
    assert check_after.returncode == 0, check_after.stderr
