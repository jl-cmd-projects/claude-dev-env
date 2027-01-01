"""Behavior tests for the clean-review merge gate."""

import io
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

HOOKS_DIRECTORY = Path(__file__).resolve().parent.parent
SCRIPTS_DIRECTORY = HOOKS_DIRECTORY.parent / "scripts"
for each_directory in (HOOKS_DIRECTORY, SCRIPTS_DIRECTORY):
    if str(each_directory) not in sys.path:
        sys.path.insert(0, str(each_directory))

import merge_review_receipt
from blocking import gate_run_reads
from blocking import merge_review_gate as gate
from blocking.gate_run_reads import read_deadlines_started
from blocking.merge_review_gate_parts import open_request, receipts
from hooks_constants.gate_run_reads_constants import READS_RAN_OUT_SENTENCE
from hooks_constants.merge_review_gate_constants import (
    ALL_LONE_CREATE_REFUSED_CHARACTERS,
    LONE_CREATE_UNQUOTED_REFUSED_CHARACTERS,
    NOT_LONE_CAUSE,
    UNKNOWN_OPEN_TARGET_REASON,
)

CLEAN_HEAD = "abc1234def5678abc1234def5678abc1234def56"
NEW_HEAD = "9999999aaaaaaa9999999aaaaaaa9999999aaaaa"
RULINGS_LINK = "https://github.com/acme/tools/pull/12#issuecomment-1"
FOLLOW_UP_LINK = "https://github.com/acme/tools/pull/40"


@pytest.fixture(autouse=True)
def receipt_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CLAUDE_MERGE_REVIEW_RECEIPT_DIR", str(tmp_path))
    monkeypatch.delenv("CLAUDE_MERGE_REVIEW_EXEMPT_REPOSITORIES", raising=False)
    monkeypatch.delenv("CLAUDE_MERGE_REVIEW_COMMAND", raising=False)
    remotes = tmp_path / "github.com"
    subprocess.run(
        ["git", "init", "--quiet", "--bare", "--initial-branch", "main", str(remotes / "acme" / "tools.git")],
        check=True,
    )
    index = int(os.environ.get("GIT_CONFIG_COUNT", "0"))
    monkeypatch.setenv("GIT_CONFIG_COUNT", str(index + 1))
    monkeypatch.setenv(f"GIT_CONFIG_KEY_{index}", f"url.{remotes}/.insteadOf")
    monkeypatch.setenv(f"GIT_CONFIG_VALUE_{index}", "https://github.com/")
    return tmp_path


@pytest.fixture(autouse=True)
def no_review_statuses(monkeypatch: pytest.MonkeyPatch) -> None:
    """Answer every GitHub read the receipt recorder makes with nothing."""
    monkeypatch.setattr(merge_review_receipt, "_github_answer", lambda api_path, deadline=None: None)


@pytest.fixture
def github_repository(receipt_folder: Path) -> Path:
    return receipt_folder / "github.com" / "acme" / "tools.git"


def _merge_tool(head: str | None = None) -> dict[str, object]:
    tool_input: dict[str, object] = {"owner": "acme", "repo": "tools", "pullNumber": 12}
    if head is not None:
        tool_input["expectedHeadSha"] = head
    return {"tool_name": "mcp__github__merge_pull_request", "tool_input": tool_input}


def _bash(command: str) -> dict[str, object]:
    return {"tool_name": "Bash", "tool_input": {"command": command}}


def _reason(payload: dict[str, object]) -> str | None:
    decision = gate.decision_for(payload)
    if decision is None:
        return None
    return decision["hookSpecificOutput"]["permissionDecisionReason"]


def _deny_reason(payload: dict[str, object]) -> str:
    reason = _reason(payload)
    assert reason is not None, "the gate allowed the call"
    return reason


def _first_try_reason(payload: dict[str, object]) -> str:
    for each_marker in (receipts.receipt_directory() / "refused-opens").glob("*"):
        each_marker.unlink()
    return _deny_reason(payload)


def test_should_deny_a_merge_with_no_review() -> None:
    assert "no clean review" in _deny_reason(_merge_tool(CLEAN_HEAD))


def test_should_deny_a_merge_whose_last_pass_found_findings() -> None:
    merge_review_receipt.record_review("acme/tools", 12, CLEAN_HEAD, 2)
    assert "no clean review" in _deny_reason(_merge_tool(CLEAN_HEAD))


def test_should_allow_a_merge_pinned_to_the_clean_head() -> None:
    merge_review_receipt.record_review("acme/tools", 12, CLEAN_HEAD, 0)
    assert _reason(_merge_tool(CLEAN_HEAD)) is None


def test_should_allow_a_merge_whose_findings_are_all_ruled_out_with_a_link() -> None:
    merge_review_receipt.record_review("acme/tools", 12, CLEAN_HEAD, 2, 2, RULINGS_LINK)
    assert _reason(_merge_tool(CLEAN_HEAD)) is None


def test_should_deny_a_merge_with_a_finding_left_open() -> None:
    merge_review_receipt.record_review("acme/tools", 12, CLEAN_HEAD, 3, 2, RULINGS_LINK)
    assert "no clean review" in _deny_reason(_merge_tool(CLEAN_HEAD))


@pytest.mark.parametrize(
    "receipt",
    [
        {"head": CLEAN_HEAD, "findings": 2, "ruled_out": 2},
        {"head": CLEAN_HEAD, "findings": 2, "ruled_out": 2, "rulings": "  "},
        {"head": CLEAN_HEAD, "findings": 2, "ruled_out": 2, "rulings": "x"},
        {
            "head": CLEAN_HEAD,
            "findings": 2,
            "ruled_out": 2,
            "rulings": "https://github.com/acme/other/pull/12#issuecomment-1",
        },
        {
            "head": CLEAN_HEAD,
            "findings": 2,
            "ruled_out": 2,
            "rulings": "https://github.com/acme/tools/pull/13#issuecomment-1",
        },
        {
            "head": CLEAN_HEAD,
            "findings": 2,
            "ruled_out": 2,
            "rulings": "https://evil.example/?https://github.com/acme/tools/pull/12#issuecomment-1",
        },
        {"head": CLEAN_HEAD, "findings": True},
        {"head": CLEAN_HEAD, "findings": "0"},
        {"head": CLEAN_HEAD, "findings": 1, "ruled_out": True, "rulings": RULINGS_LINK},
        {"head": CLEAN_HEAD, "findings": -1, "ruled_out": -1, "rulings": RULINGS_LINK},
    ],
)
def test_is_clean_receipt_should_reject_a_receipt_it_cannot_back(
    receipt: dict[str, object],
) -> None:
    assert gate.is_clean_receipt(receipt, "acme", "tools", 12) is False


def test_is_clean_receipt_should_accept_zero_findings() -> None:
    assert gate.is_clean_receipt({"head": CLEAN_HEAD, "findings": 0}, "acme", "tools", 12) is True



def _record_passes_with_findings(pass_count: int) -> None:
    for each_pass_number in range(1, pass_count + 1):
        merge_review_receipt.record_review("acme/tools", 12, format(each_pass_number, "040x"), 2)


def test_should_allow_a_merge_pinned_to_the_head_of_a_filed_pass_after_three_full_passes() -> None:
    _record_passes_with_findings(3)
    merge_review_receipt.record_review("acme/tools", 12, CLEAN_HEAD, 2, filed=FOLLOW_UP_LINK)
    assert _reason(_merge_tool(CLEAN_HEAD)) is None


def test_should_deny_a_merge_whose_pass_after_the_third_left_findings_unfiled() -> None:
    _record_passes_with_findings(3)
    merge_review_receipt.record_review("acme/tools", 12, CLEAN_HEAD, 2)
    assert "no clean review" in _deny_reason(_merge_tool(CLEAN_HEAD))


def test_should_deny_a_merge_pinned_past_the_head_of_a_filed_pass() -> None:
    _record_passes_with_findings(3)
    merge_review_receipt.record_review("acme/tools", 12, CLEAN_HEAD, 2, filed=FOLLOW_UP_LINK)
    assert "Review the new head" in _deny_reason(_merge_tool(NEW_HEAD))


@pytest.mark.parametrize(
    "receipt",
    [
        {"head": CLEAN_HEAD, "findings": 2, "pass": 3, "filed": FOLLOW_UP_LINK},
        {"head": CLEAN_HEAD, "findings": 2, "filed": FOLLOW_UP_LINK},
        {"head": CLEAN_HEAD, "findings": 2, "pass": "4", "filed": FOLLOW_UP_LINK},
        {"head": CLEAN_HEAD, "findings": 2, "pass": 4},
        {"head": CLEAN_HEAD, "findings": 2, "pass": 4, "filed": "x"},
        {
            "head": CLEAN_HEAD,
            "findings": 2,
            "pass": 4,
            "filed": "https://github.com/acme/other/issues/40",
        },
        {
            "head": CLEAN_HEAD,
            "findings": 2,
            "pass": 4,
            "filed": "https://github.com/acme/tools/pull/12",
        },
        {
            "head": CLEAN_HEAD,
            "findings": 2,
            "pass": 4,
            "filed": "https://github.com/acme/tools/issues/12",
        },
        {"head": CLEAN_HEAD, "findings": "2", "pass": 4, "filed": FOLLOW_UP_LINK},
        {
            "head": CLEAN_HEAD,
            "findings": 3,
            "pass": 4,
            "ruled_out": 1,
            "rulings": "https://github.com/acme/tools/pull/99#issuecomment-1",
            "filed": FOLLOW_UP_LINK,
        },
    ],
)
def test_should_deny_a_merge_on_a_filed_receipt_it_cannot_back(
    receipt: dict[str, object], receipt_folder: Path
) -> None:
    (receipt_folder / "acme__tools__12.json").write_text(json.dumps(receipt), encoding="utf-8")
    assert "no clean review" in _deny_reason(_merge_tool(CLEAN_HEAD))


def test_should_name_the_three_pass_rule_and_the_filed_route_in_the_deny_reason() -> None:
    reason = _deny_reason(_merge_tool(CLEAN_HEAD))
    assert "three full passes" in reason
    assert "--filed" in reason
    assert "security" in reason


@pytest.mark.parametrize("rulings", ["x", "https://github.com/acme/tools/pull/13#issuecomment-1"])
def test_should_deny_a_merge_whose_rulings_link_is_not_a_comment_on_this_pull_request(
    rulings: str,
) -> None:
    merge_review_receipt.record_review("acme/tools", 12, CLEAN_HEAD, 2, 2, rulings)
    assert "no clean review" in _deny_reason(_merge_tool(CLEAN_HEAD))


def test_should_name_the_ruled_out_route_in_the_deny_reason() -> None:
    assert "--ruled-out" in _deny_reason(_merge_tool(CLEAN_HEAD))


def test_should_deny_a_merge_pinned_to_a_head_pushed_after_the_review() -> None:
    merge_review_receipt.record_review("acme/tools", 12, CLEAN_HEAD, 0)
    assert "Review the new head" in _deny_reason(_merge_tool(NEW_HEAD))


def test_should_deny_an_unpinned_merge_after_a_clean_review() -> None:
    merge_review_receipt.record_review("acme/tools", 12, CLEAN_HEAD, 0)
    assert "names no head" in _deny_reason(_merge_tool())


def test_should_deny_auto_merge_that_names_no_head() -> None:
    merge_review_receipt.record_review("acme/tools", 12, CLEAN_HEAD, 0)
    payload = {
        "tool_name": "mcp__github__enable_pr_auto_merge",
        "tool_input": {"owner": "acme", "repo": "tools", "pullNumber": 12},
    }
    assert f"--match-head-commit {CLEAN_HEAD}" in _deny_reason(payload)


def test_should_allow_any_merge_in_an_exempt_repository(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_MERGE_REVIEW_EXEMPT_REPOSITORIES", "other/x, ACME/Tools")
    assert _reason(_merge_tool()) is None


def test_should_read_a_gh_pr_merge_pinned_with_a_short_head() -> None:
    merge_review_receipt.record_review("acme/tools", 12, CLEAN_HEAD, 0)
    command = f"gh pr merge --squash 12 --repo acme/tools --match-head-commit {CLEAN_HEAD[:7]}"
    assert _reason(_bash(command)) is None


def test_should_deny_gh_pr_merge_auto() -> None:
    merge_review_receipt.record_review("acme/tools", 12, CLEAN_HEAD, 0)
    assert "Auto-merge" in _deny_reason(
        _bash("gh pr merge https://github.com/acme/tools/pull/12 --auto")
    )


def test_should_deny_gh_pr_merge_with_no_repository() -> None:
    assert "names no repository" in _deny_reason(_bash("gh pr merge 12 --squash"))


def test_should_read_a_gh_api_merge_with_a_sha_field() -> None:
    merge_review_receipt.record_review("acme/tools", 12, CLEAN_HEAD, 0)
    command = f"gh api -X PUT repos/acme/tools/pulls/12/merge -f sha={CLEAN_HEAD}"
    assert _reason(_bash(command)) is None


@pytest.mark.parametrize(
    "command",
    [
        "gh pr merge --disable-auto 7844",
        "gh pr merge 12 --repo acme/tools --disable-auto",
        "gh pr merge --disable-auto 12 --repo acme/tools; gh pr merge --disable-auto 13 --repo acme/tools",
        "gh pr merge 12 --repo acme/tools --body 'turn auto-merge off' --disable-auto",
        'gh pr merge 12 --repo acme/tools --disable-auto --body "Done (see notes); thanks"',
        'gh pr merge --disable-auto 12 --repo acme/tools --body "#12 done"',
        "gh pr merge --disable-auto 12 --repo acme/tools --body issue#12",
        'gh pr merge --body "" --disable-auto 12 --repo acme/tools',
    ],
)
def test_should_allow_a_merge_call_that_only_disables_auto_merge(command: str) -> None:
    assert gate.decision_for(_bash(command)) is None


@pytest.mark.parametrize(
    "command",
    [
        "gh pr merge --disable-auto 12 --repo acme/tools && gh pr merge 12 --repo acme/tools",
        "gh pr merge --disable-auto 12 --repo acme/tools\ngh pr merge 12 --repo acme/tools",
        "gh pr merge 12 --repo acme/tools && gh pr merge --disable-auto 12 --repo acme/tools",
        "gh pr merge 12 --repo acme/tools --body ' --disable-auto '",
        "gh pr merge --disable-auto 12 --repo acme/tools $(gh pr merge 12 --repo acme/tools)",
        "gh pr merge --disable-auto 12 --repo acme/tools `gh pr merge 12 --repo acme/tools`",
        "gh pr merge 12 --repo acme/tools --body x\\ --disable-auto",
        "gh pr merge 12 --repo acme/tools --body --disable-auto",
        "gh pr merge 12 --repo acme/tools --disable-auto --body 'unclosed",
        "gh pr merge 12 --repo acme/tools # --disable-auto",
        "gh pr merge --disable-auto 12 --repo acme/tools a#b; gh pr merge 12 --repo acme/tools",
        'gh pr merge --disable-auto 12 --repo acme/tools --body "$(gh pr merge 12 --repo acme/tools)"',
        'gh pr merge --disable-auto 12 --repo acme/tools && g""h pr merge --disable-auto 14 --repo acme/tools'
        " && echo x#y && gh pr merge 12 --repo acme/tools",
        "bash -c ' gh pr merge 12 --repo acme/tools --squash' sh --disable-auto",
        "gh pr merge 12 --repo acme/tools --auto --disable-auto",
        "gh pr merge 12 --repo acme/tools --disable-auto --auto=true",
        "gh pr merge 12 --repo acme/tools --disable-auto --disable-auto=false",
        "gh pr merge 12 --repo acme/tools -sb --disable-auto",
        "gh pr merge 12 --repo acme/tools -dt --disable-auto",
        "gh pr merge 12 --repo acme/tools -mF --disable-auto",
        "gh pr merge 12 --repo acme/tools -- --disable-auto",
    ],
)
def test_should_check_a_merge_chained_with_a_disable_auto_call(command: str) -> None:
    assert "no clean review" in _deny_reason(_bash(command))


def test_should_ignore_commands_that_merge_nothing() -> None:
    assert gate.decision_for(_bash("gh pr view 12 --repo acme/tools")) is None
    assert gate.decision_for(_bash("git merge origin/main")) is None


MERGE_TARGET = "12 --repo acme/tools"
MERGE_ROUTE = "repos/acme/tools/pulls/12/merge"
MERGE_WORDS = ["gh", "pr", "merge", *MERGE_TARGET.split()]


@pytest.mark.parametrize(
    ("tool_name", "command"),
    [
        ("Bash", f"/usr/bin/gh pr merge {MERGE_TARGET}"),
        ("Bash", f'"C:\\Program Files\\GitHub CLI\\gh.exe" pr merge {MERGE_TARGET}'),
        ("Bash", f"'/opt/my tools/gh' pr merge {MERGE_TARGET}"),
        ("Bash", f'"$HOME"/bin/gh pr merge {MERGE_TARGET}'),
        ("Bash", f'"gh" pr merge {MERGE_TARGET}'),
        ("Bash", f"cd sub && GH_DEBUG=1 ./gh pr merge {MERGE_TARGET} # now"),
        ("Bash", f"/usr/bin/gh pr merge \\\n  {MERGE_TARGET}"),
        ("Bash", "/usr/bin/gh pr merge 12 --repo acme/gh"),
        ("Bash", f"(/usr/bin/gh pr merge {MERGE_TARGET})"),
        ("Bash", f'echo "$(/usr/bin/gh pr merge {MERGE_TARGET})"'),
        ("Bash", f'bash -c "cd sub && /usr/bin/gh pr merge {MERGE_TARGET}"'),
        ("Bash", f"/usr/bin/gh pr merge {MERGE_TARGET} --disable-auto; /usr/bin/gh pr merge {MERGE_TARGET}"),
        ("Bash", f"/usr/bin/gh api -X PUT {MERGE_ROUTE}"),
        ("PowerShell", f'& "C:\\Program Files\\GitHub CLI\\gh.exe" pr merge {MERGE_TARGET}'),
        ("PowerShell", f'Set-Location "C:\\work\\"; C:\\tools\\gh.exe pr merge {MERGE_TARGET}'),
        ("PowerShell", f"& 'C:\\tools\\gh.exe' api -X PUT {MERGE_ROUTE}"),
        ("Bash", f"echo 'gh pr merge {MERGE_TARGET}' | bash"),
        ("Bash", f"bash <<< '/usr/bin/gh pr merge {MERGE_TARGET}'"),
        ("Bash", f'python3 -c "import os; os.system(\'gh api -X PUT {MERGE_ROUTE}\')"'),
        ("Bash", f'python3 -c "\nimport subprocess\nsubprocess.run({MERGE_WORDS})\n"'),
        ("Bash", f'python3 -c "subprocess.run({MERGE_WORDS}, cwd=folder)"'),
    ],
)
def test_should_check_a_merge_however_it_is_written(tool_name: str, command: str) -> None:
    decision, _ = _run_gate({"tool_name": tool_name, "tool_input": {"command": command}})
    assert "#12 has no clean review" in decision


@pytest.mark.parametrize(
    "command",
    [
        f"/usr/bin/gh pr view {MERGE_TARGET}",
        f'"/usr/bin/gh" pr merge {MERGE_TARGET} --disable-auto',
        f'gh pr comment 5 --body "/usr/bin/gh pr merge {MERGE_TARGET}"',
        f'gh pr comment 5 --body "run /usr/bin/gh pr merge {MERGE_TARGET}"',
        f"gh pr comment 5 --body 'run \"/usr/bin/gh\" pr merge {MERGE_TARGET}'",
        f"gh pr comment 5 --body 'run `gh pr merge {MERGE_TARGET}`'",
        f'gh pr comment 5 --body "call /usr/bin/gh api {MERGE_ROUTE}"',
        f'git commit -m "fix: a\n\n/usr/bin/gh pr merge {MERGE_TARGET}"',
        f"cat > notes.md <<'EOF'\n`gh pr merge {MERGE_TARGET}`\n/usr/bin/gh pr merge {MERGE_TARGET}\nEOF",
        f"/usr/bin/gh pr view 12 # /usr/bin/gh pr merge {MERGE_TARGET}",
        f"gh pr comment 5 --body \"echo 'gh pr merge {MERGE_TARGET}' | bash\"",
        f"python3 -c \"print('gh pr merge {MERGE_TARGET}')\"",
    ],
)
def test_should_allow_text_that_only_mentions_a_merge(command: str) -> None:
    decision, _ = _run_gate(_bash(command))
    assert decision == ""


def test_should_allow_a_merge_by_path_pinned_to_the_clean_head() -> None:
    merge_review_receipt.record_review("acme/tools", 12, CLEAN_HEAD, 0)
    decision, _ = _run_gate(_bash(f"/usr/bin/gh pr merge {MERGE_TARGET} --match-head-commit {CLEAN_HEAD}"))
    assert decision == ""


def test_should_name_the_configured_review_command(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_MERGE_REVIEW_COMMAND", "/team-review")
    assert "`/team-review`" in _deny_reason(_merge_tool(CLEAN_HEAD))


def test_should_name_the_low_fix_pass_after_three_full_reviews_in_the_deny_reason() -> None:
    reason = _deny_reason(_merge_tool(CLEAN_HEAD))
    assert "three full passes" in reason
    assert "`/code-review low 12`" in reason


def test_should_allow_auto_merge_pinned_to_the_clean_head() -> None:
    merge_review_receipt.record_review("acme/tools", 12, CLEAN_HEAD, 0)
    command = f"gh pr merge 12 --repo acme/tools --auto --match-head-commit {CLEAN_HEAD}"
    assert _reason(_bash(command)) is None


def test_should_deny_pinned_auto_merge_with_no_clean_review() -> None:
    command = f"gh pr merge 12 --repo acme/tools --auto --match-head-commit {CLEAN_HEAD}"
    assert "no clean review" in _deny_reason(_bash(command))


def test_should_deny_auto_merge_pinned_to_a_newer_head() -> None:
    merge_review_receipt.record_review("acme/tools", 12, CLEAN_HEAD, 0)
    command = f"gh pr merge 12 --repo acme/tools --auto --match-head-commit {NEW_HEAD}"
    assert "Review the new head" in _deny_reason(_bash(command))


def _git(folder: Path, *all_arguments: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(folder), *all_arguments], capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


@pytest.fixture
def branch_checkout(
    tmp_path: Path, github_repository: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, str]:
    folder = tmp_path / "checkout"
    folder.mkdir()
    monkeypatch.chdir(folder)
    _git(folder, "init", "--quiet", "--initial-branch", "main")
    _git(folder, "config", "user.name", "t")
    _git(folder, "config", "user.email", "t@example.com")
    _git(folder, "remote", "add", "origin", "https://github.com/acme/tools.git")
    _git(
        folder,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "commit",
        "--quiet",
        "--allow-empty",
        "-m",
        "base",
    )
    _git(folder, "push", "--quiet", str(github_repository), "main")
    _git(folder, "checkout", "--quiet", "-b", "feature")
    (folder / "feature.txt").write_text("feature work\n", encoding="utf-8")
    _git(folder, "add", "feature.txt")
    _git(
        folder,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "commit",
        "--quiet",
        "-m",
        "first",
    )
    _git(folder, "push", "--quiet", str(github_repository), "feature")
    return folder, _git(folder, "rev-parse", "HEAD")


@pytest.fixture
def ruled_checkout(
    branch_checkout: tuple[Path, str], github_repository: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, str]:
    folder, _head = branch_checkout
    (folder / "a.py").write_text("one\n", encoding="utf-8")
    (folder / "b.py").write_text("one\ntwo\n", encoding="utf-8")
    _git(folder, "add", "a.py", "b.py")
    _git(
        folder,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "commit",
        "--quiet",
        "-m",
        "files",
    )
    _git(folder, "push", "--quiet", str(github_repository), "feature")
    monkeypatch.chdir(folder)
    return folder, _git(folder, "rev-parse", "HEAD")


def _record_open_pass(head: str, findings: int, ruled_out: int, rulings: str) -> None:
    merge_review_receipt.main(
        [
            "acme/tools",
            "open",
            head,
            str(findings),
            "--ruled-out",
            str(ruled_out),
            "--rulings",
            rulings,
        ],
        io.StringIO(),
    )


def _create_tool(folder: Path, head: str = "feature") -> dict[str, object]:
    return {
        "tool_name": "mcp__github__create_pull_request",
        "tool_input": {"owner": "acme", "repo": "tools", "head": head, "base": "main"},
        "cwd": str(folder),
    }


def _bash_in(folder: Path, command: str) -> dict[str, object]:
    return {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(folder)}


def test_should_deny_a_pull_request_open_with_no_review(branch_checkout: tuple[Path, str]) -> None:
    folder, head = branch_checkout
    reason = _deny_reason(_create_tool(folder))
    assert f"no clean review for head {head}" in reason
    assert "acme/tools open <reviewed head sha> <finding count>" in reason
    assert "--ruled-out" in reason
    assert "--rulings" in reason


def test_should_allow_a_pull_request_open_whose_findings_are_ruled_out_at_file_and_line(
    ruled_checkout: tuple[Path, str],
) -> None:
    folder, head = ruled_checkout
    _record_open_pass(head, 2, 2, "a.py:1,b.py:2")
    assert _reason(_create_tool(folder)) is None


def test_should_deny_a_pull_request_open_whose_rulings_leave_a_finding_unproven(
    ruled_checkout: tuple[Path, str],
) -> None:
    folder, head = ruled_checkout
    _record_open_pass(head, 3, 2, "a.py:1,b.py:2")
    assert "no clean review" in _deny_reason(_create_tool(folder))


def test_should_allow_a_pull_request_open_reviewed_clean_at_its_head(
    branch_checkout: tuple[Path, str],
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    assert _reason(_create_tool(folder)) is None


def test_should_deny_a_pull_request_open_whose_pass_found_findings(
    branch_checkout: tuple[Path, str],
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 2)
    assert "no clean review" in _deny_reason(_create_tool(folder))


def test_should_deny_a_pull_request_open_after_a_push_past_the_review(
    branch_checkout: tuple[Path, str],
) -> None:
    folder, _head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", NEW_HEAD, 0)
    assert "no clean review" in _deny_reason(_create_tool(folder))


def _commit_and_push(folder: Path, github_repository: Path, message: str) -> str:
    _git(
        folder,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "commit",
        "--quiet",
        "--allow-empty",
        "-m",
        message,
    )
    _git(folder, "push", "--quiet", "--force", str(github_repository), "HEAD:feature")
    return _git(folder, "rev-parse", "HEAD")


def test_should_allow_a_pull_request_open_after_fix_commits_on_one_review_pass_with_findings(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, reviewed_head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 2)
    _commit_and_push(folder, github_repository, "fix one")
    _commit_and_push(folder, github_repository, "fix two")
    assert _reason(_create_tool(folder)) is None
    assert _reason(_bash_in(folder, "gh pr create --fill")) is None


def test_should_deny_a_pull_request_open_whose_earlier_review_names_another_repository(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, reviewed_head = branch_checkout
    merge_review_receipt.record_open_review("acme/other", reviewed_head, 2)
    _commit_and_push(folder, github_repository, "fix")
    assert "no clean review" in _deny_reason(_create_tool(folder))


def test_should_deny_a_pull_request_open_whose_review_sits_only_on_a_merged_side_branch(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, _head = branch_checkout
    _git(folder, "checkout", "--quiet", "-b", "side")
    side_head = _commit_and_push(folder, github_repository, "side")
    _git(folder, "checkout", "--quiet", "feature")
    _commit_and_push(folder, github_repository, "feature work")
    merge_review_receipt.record_open_review("acme/tools", side_head, 0)
    _git(
        folder,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "merge",
        "--quiet",
        "--no-ff",
        "-m",
        "merge side",
        "side",
    )
    _git(folder, "branch", "--quiet", "-D", "side")
    _git(folder, "push", "--quiet", "--force", str(github_repository), "HEAD:feature")
    assert "no clean review" in _deny_reason(_create_tool(folder))


def test_should_deny_a_pull_request_open_whose_only_review_sits_on_the_branch_it_stacks_on(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, base_branch_head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", base_branch_head, 0)
    _git(folder, "checkout", "--quiet", "-b", "stacked")
    _commit_and_push(folder, github_repository, "stacked work")
    assert "no clean review" in _deny_reason(_create_tool(folder))


def test_should_deny_a_stacked_open_after_the_branch_it_stacks_on_is_merged_and_deleted(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, base_branch_head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", base_branch_head, 2)
    _git(folder, "checkout", "--quiet", "-b", "second")
    _git(
        folder,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "commit",
        "--quiet",
        "--allow-empty",
        "-m",
        "second work",
    )
    _git(folder, "branch", "--quiet", "-D", "feature")
    _git(folder, "push", "--quiet", str(github_repository), "--delete", "feature")
    assert "no clean review" in _deny_reason(_create_tool(folder, "second"))
    assert "no clean review" in _deny_reason(_bash_in(folder, "gh pr create --fill"))


def _commit_on(folder: Path, message: str) -> str:
    _git(
        folder,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "commit",
        "--quiet",
        "--allow-empty",
        "-m",
        message,
    )
    return _git(folder, "rev-parse", "HEAD")


def test_should_deny_a_stacked_open_whose_pass_was_recorded_on_it_at_the_head_it_stacks_on(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, feature_head = branch_checkout
    _git(folder, "checkout", "--quiet", "-b", "second")
    merge_review_receipt.record_open_review("acme/tools", feature_head, 2)
    _commit_on(folder, "second work")
    _git(folder, "push", "--quiet", str(github_repository), "second")
    feature_tree = _git(folder, "rev-parse", f"{feature_head}^{{tree}}")
    squash_commit = _git(
        folder,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "commit-tree",
        feature_tree,
        "-p",
        "main",
        "-m",
        "squash feature",
    )
    _git(folder, "branch", "--quiet", "-f", "main", squash_commit)
    _git(folder, "push", "--quiet", str(github_repository), "main")
    _git(folder, "branch", "--quiet", "-D", "feature")
    _git(folder, "push", "--quiet", str(github_repository), "--delete", "feature")
    assert "no clean review" in _deny_reason(_create_tool(folder, "second"))
    assert "no clean review" in _deny_reason(_bash_in(folder, "gh pr create --fill"))


def test_should_deny_an_open_whose_only_pass_sits_on_the_base_commit_no_local_ref_holds(
    branch_checkout: tuple[Path, str],
    github_repository: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder, _feature_head = branch_checkout
    base_commit = _git(folder, "rev-parse", "main")
    _git(folder, "push", "--quiet", str(github_repository), "main:late")
    single_branch_clone = tmp_path / "single branch clone"
    subprocess.run(
        [
            "git",
            "clone",
            "--quiet",
            "--single-branch",
            "--branch",
            "late",
            "https://github.com/acme/tools.git",
            str(single_branch_clone),
        ],
        check=True,
    )
    monkeypatch.chdir(single_branch_clone)
    merge_review_receipt.record_open_review("acme/tools", base_commit, 2)
    _commit_on(single_branch_clone, "late work")
    _git(single_branch_clone, "push", "--quiet", "origin", "late")
    assert "no clean review" in _deny_reason(_create_tool(single_branch_clone, "late"))
    assert "no clean review" in _deny_reason(_bash_in(single_branch_clone, "gh pr create --fill"))


def _fixed_after_a_pass_with_stack_at_the_review(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> Path:
    folder, reviewed_head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 2)
    _git(github_repository, "branch", "stack", reviewed_head)
    _commit_and_push(folder, github_repository, "work on top of stack")
    return folder


def test_should_deny_an_open_whose_reviewed_commit_the_gh_merge_base_branch_holds(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    _git(folder, "config", "branch.feature.gh-merge-base", "stack")
    assert "no clean review" in _deny_reason(_bash_in(folder, "gh pr create --fill"))
    assert "no clean review" in _deny_reason(_bash_in(folder, "gh pr create --fill -H acme:feature"))
    assert _reason(_bash_in(folder, "gh pr create --fill --base main")) is None


def test_should_allow_an_open_whose_gh_merge_base_branch_lacks_the_reviewed_commit(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    _git(folder, "push", "--quiet", str(github_repository), "main:release")
    _git(folder, "config", "branch.feature.gh-merge-base", "release")
    assert _reason(_bash_in(folder, "gh pr create --fill")) is None


def test_should_deny_an_open_whose_command_sets_the_gh_merge_base_first(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    command = "git config branch.feature.gh-merge-base stack && gh pr create --fill"
    assert "no clean review" in _deny_reason(_bash_in(folder, command))
    environment_command = "GIT_CONFIG_GLOBAL=/elsewhere/gitconfig gh pr create --fill"
    assert "no clean review" in _deny_reason(_bash_in(folder, environment_command))


@pytest.mark.parametrize(
    "command",
    [
        "git config \"branch.feature.gh-merge\"\"-base\" stack && gh pr create --fill",
        "printf '[branch \"feature\"]\\n\\tgh-merge-%s = stack\\n' base >> .git/config && gh pr create --fill",
        "LANG=C gh pr create --fill",
        "gh pr create --fill > created.txt",
        "gh pr create --fill #x\ngit config branch.feature.gh-merge-base stack",
        "gh pr create --fill # ; git config branch.feature.gh-merge-base stack",
        "GH_HOST=ghe.example.com gh pr create --base main --fill",
        "git status && gh pr create --fill --base main",
        "gh pr create --fill --title fix(x)",
        "gh pr create --fill --title a&b",
        "gh pr create --fill --title t >created.txt",
    ],
)
def test_should_give_no_earlier_pass_credit_to_an_open_beside_any_other_shell_word(
    branch_checkout: tuple[Path, str], github_repository: Path, command: str
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    assert "no clean review" in _deny_reason(_bash_in(folder, command))


@pytest.mark.parametrize(
    "command",
    [
        'gh pr create --fill --title "Fix edge cases (Windows)"',
        "gh pr create --fill --title 'a {b,c} d'",
        "gh pr create --fill --title 'why?'",
        "gh pr create --fill --title 'a*b'",
        "gh pr create --fill --title '[WIP] gate'",
        "gh pr create --fill --title '~5 percent'",
        "gh pr create --fill --title 'a & b; c > d | e #f'",
    ],
)
def test_should_credit_an_earlier_pass_to_a_lone_open_whose_title_punctuation_is_quoted(
    branch_checkout: tuple[Path, str], github_repository: Path, command: str
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    assert _reason(_bash_in(folder, command)) is None


def _launcher_create(script_path: str) -> str:
    return (
        f"python3 {script_path} create --repo acme/tools --base main --head feature "
        "--title 'Fix edge cases (Windows)' --body-file body.md"
    )


MANAGED_LAUNCHER_TAIL = ".agents/skills/pr-lifecycle/scripts/pull_request.py"


def _managed_launcher_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    return f"{home.as_posix()}/{MANAGED_LAUNCHER_TAIL}"


def test_should_credit_an_earlier_pass_to_a_lone_pull_request_launcher_create(
    branch_checkout: tuple[Path, str], github_repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    script_path = _managed_launcher_path(tmp_path, monkeypatch)
    assert _reason(_bash_in(folder, _launcher_create(script_path))) is None
    assert _reason(_bash_in(folder, _launcher_create(f"~/{MANAGED_LAUNCHER_TAIL}"))) is None
    assert _reason(_bash_in(folder, _launcher_create(f"$HOME/{MANAGED_LAUNCHER_TAIL}"))) is None
    assert "no clean review" in _deny_reason(_bash_in(folder, "cd . && " + _launcher_create(script_path)))
    assert "no clean review" in _deny_reason(
        _bash_in(folder, _launcher_create("~/pull-request/scripts/pull_request.py"))
    )


@pytest.mark.parametrize(
    "script_path",
    [
        "./pull_request.py",
        "/tmp/x/pull_request.py",
        "scripts/pull_request.py",
        f"/opt/lookalike/{MANAGED_LAUNCHER_TAIL}",
    ],
)
def test_should_give_no_earlier_pass_credit_to_a_launcher_create_whose_script_is_not_the_managed_launcher(
    branch_checkout: tuple[Path, str],
    github_repository: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    script_path: str,
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    _managed_launcher_path(tmp_path, monkeypatch)
    assert "no clean review" in _deny_reason(_bash_in(folder, _launcher_create(script_path)))


ALL_PATH_QUALIFIED_PROGRAM_CREATES = [
    "./python3 {launcher} create --repo acme/tools --base main --head feature --title t --body-file body.md",
    "./Python3 {launcher} create --repo acme/tools --base main --head feature --title t --body-file body.md",
    "/tmp/x/python3 {launcher} create --repo acme/tools --base main --head feature --title t --body-file body.md",
    "./gh pr create --base main --head feature --fill",
    "/tmp/x/gh pr create --base main --head feature --fill",
    "bin/gh pr create --base main --head feature --fill",
]
ALL_BARE_PROGRAM_CREATES = [
    "python3 {launcher} create --repo acme/tools --base main --head feature --title t --body-file body.md",
    "python {launcher} create --repo acme/tools --base main --head feature --title t --body-file body.md",
    "gh pr create --base main --head feature --fill",
]


@pytest.mark.parametrize("command_template", ALL_PATH_QUALIFIED_PROGRAM_CREATES)
def test_should_give_no_earlier_pass_credit_to_a_create_whose_program_word_holds_a_path(
    branch_checkout: tuple[Path, str],
    github_repository: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command_template: str,
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    command = command_template.format(launcher=_managed_launcher_path(tmp_path, monkeypatch))
    reason = _deny_reason(_bash_in(folder, command))
    assert "no clean review" in reason
    assert "the create is not the whole command" in reason


@pytest.mark.parametrize("command_template", ALL_BARE_PROGRAM_CREATES)
def test_should_credit_an_earlier_pass_to_a_create_whose_program_word_is_a_bare_name(
    branch_checkout: tuple[Path, str],
    github_repository: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command_template: str,
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    command = command_template.format(launcher=_managed_launcher_path(tmp_path, monkeypatch))
    assert _reason(_bash_in(folder, command)) is None


@pytest.mark.parametrize("command_template", ALL_PATH_QUALIFIED_PROGRAM_CREATES)
def test_should_deny_a_clean_head_to_a_create_whose_program_word_holds_a_path(
    branch_checkout: tuple[Path, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command_template: str
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    command = command_template.format(launcher=_managed_launcher_path(tmp_path, monkeypatch))
    reason = _deny_reason(_bash_in(folder, command))
    assert f"acme/tools has a clean review for head {head}" in reason
    assert "run the create on its own" in reason


@pytest.mark.parametrize("command_template", ALL_BARE_PROGRAM_CREATES)
def test_should_allow_a_clean_head_to_a_create_whose_program_word_is_a_bare_name(
    branch_checkout: tuple[Path, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command_template: str
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    command = command_template.format(launcher=_managed_launcher_path(tmp_path, monkeypatch))
    assert _reason(_bash_in(folder, command)) is None


ALL_UNMANAGED_LAUNCHER_CREATES = [
    "uv run ./pull_request.py create --repo acme/tools --base main --head feature --title t --body-file body.md",
    "uv run pull_request.py create --repo acme/tools --base main --head feature --title t --body-file body.md",
    "/tmp/x/pull_request.py create --repo acme/tools --base main --head feature --title t --body-file body.md",
    "python3 ./pull_request.py create --repo acme/tools --base main --head feature --title t --body-file body.md",
    "python3 pull_request.py create --repo acme/tools --base main --head feature --title t --body-file body.md",
    f"python3 /opt/lookalike/{MANAGED_LAUNCHER_TAIL} create --repo acme/tools --base main --head feature "
    "--title t --body-file body.md",
]


@pytest.mark.parametrize("command", ALL_UNMANAGED_LAUNCHER_CREATES)
def test_should_deny_a_clean_head_to_a_launcher_create_whose_script_is_not_the_managed_launcher(
    branch_checkout: tuple[Path, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    _managed_launcher_path(tmp_path, monkeypatch)
    reason = _deny_reason(_bash_in(folder, command))
    assert f"acme/tools has a clean review for head {head}" in reason
    assert "run the create on its own" in reason


def test_should_allow_a_clean_head_to_a_managed_launcher_create_behind_a_settled_step(
    branch_checkout: tuple[Path, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    script_path = _managed_launcher_path(tmp_path, monkeypatch)
    assert _reason(_bash_in(folder, "cd . && " + _launcher_create(script_path))) is None
    assert _reason(_bash_in(folder, "cd . && " + _launcher_create(f"~/{MANAGED_LAUNCHER_TAIL}"))) is None


@pytest.mark.parametrize(
    "lead",
    [
        "uv run ",
        "uv run --no-project ",
        "VIRTUAL_ENV=/x ",
        "CONDA_PREFIX=/x ",
        "GH_REPO=acme/tools ",
        "X=1 ",
        "env ",
        "exec ",
        "command ",
        "nice ",
        "nohup ",
        "time ",
    ],
)
def test_should_give_no_earlier_pass_credit_to_a_managed_launcher_create_behind_a_prefix_or_a_lead_word(
    branch_checkout: tuple[Path, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lead: str
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    script_path = _managed_launcher_path(tmp_path, monkeypatch)
    reason = _deny_reason(_bash_in(folder, "cd . && " + lead + _launcher_create(script_path)))
    assert f"acme/tools has a clean review for head {head}" in reason
    assert "run the create on its own" in reason
    assert "no `uv run`, `env` or other wrapper and no assignment" in reason
    assert "When the create uses the managed launcher, run it after a bare `python` or `python3`" in reason
    assert "export that variable in the shell environment before the create" in reason


@pytest.mark.parametrize(
    "launcher_options",
    [
        "--repo acme/tools --base main --title --head --body-file body.md",
        "--repo acme/tools --base main --head feature --head feature --title t --body-file body.md",
        "--repo acme/tools --repo acme/tools --base main --head feature --title t --body-file body.md",
        "--repo acme/tools --base main --head= --title t --body-file body.md",
    ],
)
def test_should_give_no_earlier_pass_credit_to_a_launcher_create_whose_repo_base_or_head_is_not_named_once(
    branch_checkout: tuple[Path, str],
    github_repository: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    launcher_options: str,
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    script_path = _managed_launcher_path(tmp_path, monkeypatch)
    assert "no clean review" in _deny_reason(_bash_in(folder, f"python3 {script_path} create {launcher_options}"))


@pytest.mark.parametrize(
    "command",
    [
        "gh pr create --fill --base main --head feature --head=",
        "python3 {launcher} create --repo acme/tools --base main --head feature "
        "--title t --body-file body.md --head=",
    ],
)
def test_should_give_no_credit_to_an_open_whose_last_head_is_empty_while_the_branch_tracks_another_name(
    branch_checkout: tuple[Path, str],
    github_repository: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
) -> None:
    folder, reviewed_head = branch_checkout
    command = command.format(launcher=_managed_launcher_path(tmp_path, monkeypatch))
    _git(github_repository, "update-ref", "refs/heads/other", reviewed_head)
    _git(folder, "config", "branch.feature.remote", "origin")
    _git(folder, "config", "branch.feature.merge", "refs/heads/other")
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 0)
    assert _reason(_bash_in(folder, command.removesuffix(" --head="))) is None
    assert "Name the head with `--head feature`" in _deny_reason(_bash_in(folder, command))


def test_should_give_no_credit_to_an_open_whose_checkout_branch_tracks_another_branch_name(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, reviewed_head = branch_checkout
    _git(github_repository, "update-ref", "refs/heads/other", reviewed_head)
    _git(folder, "config", "branch.feature.remote", "origin")
    _git(folder, "config", "branch.feature.merge", "refs/heads/other")
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 0)
    clean_reason = _deny_reason(_bash_in(folder, "gh pr create --fill --base main"))
    assert f"has a clean review for head {reviewed_head}" in clean_reason
    assert "Name the head with `--head feature`" in clean_reason
    assert _reason(_bash_in(folder, "gh pr create --fill --base main --head feature")) is None
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 2)
    _commit_and_push(folder, github_repository, "fix")
    earlier_reason = _deny_reason(_bash_in(folder, "gh pr create --fill --base main"))
    assert f"A review pass on {reviewed_head}" in earlier_reason
    assert "names no `--head`" in earlier_reason
    assert _reason(_bash_in(folder, "gh pr create --fill --base main --head feature")) is None


ALL_CREATES_BASH_EXPANDS = [
    "gh pr create --fill --ba{se=main,se=stack}",
    "gh pr create --fill --b?se=stack",
    "gh pr create --fill --b*se=stack",
    "gh pr create --fill --b[a]se=stack",
    "gh pr create --fill ~",
    "gh pr create --fill --base main --he{ad=feature,ad=evil}",
    "cd . && gh pr create --fill --base main --he{ad=feature,ad=evil}",
    "bash -c 'gh pr create --fill --base main --he{ad=feature,ad=evil}'",
    "bash -O extglob -c 'gh pr create --fill --base main --he@(ad=evil)'",
    "bash -O extglob -c 'gh pr create --fill --base main --he+(ad=evil)'",
    "bash -O extglob -c 'gh pr create --fill --base main --he!(xx)'",
    "X=--head=evil; gh pr create --fill --base main $X",
    "X=--head=evil; gh pr create --fill --base main \"$X\"",
    "set -- --head=evil; gh pr create --fill --base main \"$@\"",
    "gh pr create --fill --base main $\"--head=evil\"",
    "gh pr create --fill --base main `echo --head=evil`",
    "gh pr create --fill --base main --head \"$B\"",
    "gh pr create --fill --base \"$M\"",
    "gh pr create --fill --base main --label x -R \"$REPO\"",
    "gh pr create --fill --base main --label \"$@\"",
    "gh pr create --fill --base main --label $L",
    "gh pr create --fill --base main --body $(cat body.md)",
    "gh pr create --fill --base main --body \"$@\"",
    "X=--head=evil; gh pr create --base main --title -t \"$X\" --body b",
    "X=--head=evil; gh pr create --base main --body -b \"$X\" --title t",
    "X=--repo=acme/other; gh pr create --base main --title -t \"$X\" --body b",
    "gh pr create --base main --title -t \"--he$(printf ad)=evil\" --body b",
    "gh pr create --base main --label -l \"--he`printf ad`=evil\" --title t --body b",
    "gh pr create --base main --head --title=\"$X\" --fill",
]


@pytest.mark.parametrize("command", ALL_CREATES_BASH_EXPANDS)
def test_should_deny_a_create_whose_words_bash_expands_even_at_a_clean_head(
    branch_checkout: tuple[Path, str], command: str
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    reason = _deny_reason(_bash_in(folder, command))
    assert "outside quotes" in reason
    assert "Write each flag as a plain word" in reason


@pytest.mark.parametrize(
    "command",
    [
        "gh pr create --fill --base main --title 'a {b,c} [d]?'",
        "gh pr create --fill --base main --title \\{a,b\\}",
        "gh pr create --title \"fix: glob\" --body \"$(cat <<'EOF'\n## Summary\n- Match \"*.py\" files\nEOF\n)\"",
        "gh pr create --base main --title \"$(cat title.txt)\" --body=\"- [x] $USER\"",
        "gh pr create --base main --title \"$T\" -b\"$(cat body.md)\" --label \"$L\"",
        "gh pr create --fill --base main -dt \"$T\"",
        "gh pr create --fill --base main $'--head=feature'",
        "cd ~/checkout && gh pr create --title \"fix: checklist\" --body \"- [x] tests pass\"",
        "gh pr create --fill --base main --label \"$LABEL\"",
        "gh pr create --fill --base main --reviewer \"$REVIEWER\" -a \"$(printf '%s' me)\"",
        "gh pr create --fill --base main 2>&1 | tail -5",
        "gh pr create --fill --base main && git push origin feature",
        "gh pr create --fill --base main --milestone=\"${MILESTONE}\" --project \"$P\"",
        "gh pr create --fill",
        "gh pr create --base main --title \"$T\" --body \"$(cat body.md)\"",
        "cd . && gh pr create --base main --fill",
        "gh pr create --base main --fill --body-file body.md",
        "X=1 gh pr create --base main --fill",
        "gh pr create --base main --fill | tee out.txt",
        "gh pr create --base main --fill > pr.txt",
        "gh pr create --base main --fill; echo done",
        "gh pr create --base main --fill || true",
        "cd . 2>/dev/null && echo hi > /dev/null && gh pr create --base main --fill",
        "cat body.md && gh pr create --base main --title t --body-file body.md",
        "gh pr create --base main --fill 2>&1 | grep -o 'https.*'",
        'gh pr create --base main --title "$(printf %s "$T")" --fill',
        "gh pr create --base main --title '$[PATH=0]' --fill",
        "gh pr create --base main --title '${BASH_COMMAND@P}' --fill",
        'gh pr create --base main --title "${T}" --fill',
    ],
)
def test_should_allow_a_clean_head_whose_create_words_bash_leaves_as_written(
    branch_checkout: tuple[Path, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    folder, head = branch_checkout
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    assert _reason(_bash_in(folder, command)) is None


ALL_CREATES_A_PROGRAM_MAY_MOVE = [
    "git push -q -f origin evil:feature && gh pr create --base main --fill",
    "git push -q -f origin evil:feature; gh pr create --base main --fill",
    "git push -q -f origin evil:feature && gh pr create --base main --fill --head feature",
    "cd . && git push -q -f origin evil:feature && gh pr create --base main --fill",
    "env git push -q -f origin evil:feature && gh pr create --base main --fill",
    "bash -c 'git push -q -f origin evil:feature' && gh pr create --base main --fill",
    "x=$(git push -q -f origin evil:feature); gh pr create --base main --fill",
    "gh pr create --base main --title \"$(git push -q -f origin evil:feature)\" --fill",
    "gh pr create --base main --fill | git push -q -f origin evil:feature",
    "gh pr create --base main --fill & git push -q -f origin evil:feature",
    "git add *.txt && gh pr create --fill --base main",
    "gh pr create --base main --title \"$(git log -1 --format=%s)\" --fill",
    "cat <(git push -q -f origin evil:feature) && gh pr create --base main --fill",
    "head -n1 <(git push -q -f origin evil:feature) && gh pr create --base main --fill",
    "cat <<EOF\n$(git push -q -f origin evil:feature)\nEOF\ngh pr create --base main --fill",
    "gh pr create --base main --title t --body \"$(cat <<EOF\n$(git push -q -f origin evil:feature)\nEOF\n)\"",
    "gh pr create --base main --title t --body \"$(cat <<'EOF'\nhi\nEOF\ngit push -q -f origin evil:feature\n)\"",
    "X=$(git push -q -f origin evil:feature) gh pr create --base main --fill",
    "echo 'ref: refs/heads/evil' > .git/HEAD && gh pr create --base main --fill",
    "printf 'ref: refs/heads/evil\\n' | tee .git/HEAD && gh pr create --base main --fill",
    "gh pr create --base main --title t --body-file <(git push -q -f origin evil:feature; echo b)",
    "gh pr create --base main --fill > >(git push -q -f origin evil:feature)",
    "gh pr create --base main --fill 2> >(git push -q -f origin evil:feature)",
    "tee >(git push -q -f origin evil:feature) < /dev/null && gh pr create --base main --fill",
    "./cat && gh pr create --base main --fill",
    "/tmp/x/echo && gh pr create --base main --fill",
    "printf '[branch \"feature\"]\\n\\tmerge = refs/heads/evil\\n' >> .git/config && gh pr create --base main --fill",
    "export GH_REPO=a/b ; gh pr create --repo acme/tools --head feature",
    "export GH_REPO=a/b ; GH_REPO=acme/tools gh pr create --head feature",
    "gh pr create --base main --fill | tee .git/HEAD",
    "(echo x; gh pr create --base main --fill) | git push -q -f origin evil:feature",
    "GIT_DIR=../other/.git gh pr create --base main --fill",
    "printf $(echo -v) X %s 'a[$(git push -q -f origin evil:feature)]'; echo ${b[X]}; gh pr create --base main --fill",
    "printf ${Z:--v} X %s 'a[$(git push -q -f origin evil:feature)]'; echo ${b[X]}; gh pr create --base main --fill",
    "printf $(echo -v) PATH %s /nonexist && gh pr create --base main --fill",
    "gh pr create --base main --fill | tee .gi?/HEAD",
    "gh_repo=acme/other gh pr create --base main --fill",
    'gh pr create --base main --title "$[PATH=0]" --fill',
    'gh pr create --base main --title "x$[PATH=0]" --fill',
    'gh pr create --base main --title "$[HOME=1]" --fill',
    'gh pr create --base main --title "${T:PATH=0}" --fill',
    'echo x "${BASH_COMMAND@P}" && gh pr create --base main --fill',
    'echo x "${T@E}" && gh pr create --base main --fill',
    'gh pr create --base main --title "${GH_REPO:=x}" --fill',
    'gh pr create --base main --title "${!T}" --fill',
    'gh pr create --base main --title "${T/a/b}" --fill',
    'gh pr create --base main --title "${#T}" --fill',
    "cd .git && gh pr create --base main --fill > HEAD",
    "cd .git && gh pr create --base main --fill | tee HEAD",
    "cd .git && gh pr create --base main --fill | grep -o x > HEAD",
    "cd .git && gh pr create --base main --fill | tee -a config",
    "pushd .git && gh pr create --base main --fill > HEAD",
    "cd .git/ && gh pr create --base main --fill > HEAD",
    "cd ./.git && gh pr create --base main --fill > HEAD",
    "cd .git/refs/heads && gh pr create --base main --fill > feature",
]


@pytest.mark.parametrize("command", ALL_CREATES_A_PROGRAM_MAY_MOVE)
def test_should_deny_a_clean_head_when_another_program_in_the_command_may_move_it_first(
    branch_checkout: tuple[Path, str], command: str
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    reason = _deny_reason(_bash_in(folder, command))
    assert f"acme/tools has a clean review for head {head}" in reason
    assert "run the create on its own" in reason


@pytest.mark.parametrize(
    "head_word",
    ["$'--he\\x61d=evil'", "$'--he\\141d=evil'", "$'--he\\u0061d=evil'", "$'--head=evil\\0feature'"],
)
def test_should_read_the_head_an_ansi_c_escape_spells_as_bash_decodes_it(
    branch_checkout: tuple[Path, str], github_repository: Path, head_word: str
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    _git(folder, "checkout", "--quiet", "-b", "evil", "main")
    evil_head = _commit_on(folder, "unreviewed")
    _git(folder, "push", "--quiet", str(github_repository), "evil")
    _git(folder, "checkout", "--quiet", "feature")
    command = f"gh pr create --fill --base main {head_word}"
    assert f"no clean review for head {evil_head}" in _deny_reason(_bash_in(folder, command))


@pytest.mark.parametrize(
    "command",
    [
        "gh -R acme/tools pr create --fill --base main",
        "gh --repo acme/tools pr create --fill",
        "gh --repo=acme/tools pr create --fill --base main",
        "gh -Racme/tools pr create --fill --base main",
    ],
)
def test_should_credit_an_earlier_pass_to_a_lone_open_that_names_its_repository_before_pr(
    branch_checkout: tuple[Path, str], github_repository: Path, command: str
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    assert _reason(_bash_in(folder, command)) is None


def test_should_read_the_base_of_a_lone_open_that_names_its_repository_before_pr(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    inside_base_reason = _deny_reason(_bash_in(folder, "gh -R acme/tools pr create --fill --base stack"))
    assert "already holds" in inside_base_reason
    other_host_reason = _deny_reason(_bash_in(folder, "gh -R ghe.example.com/acme/tools pr create --fill"))
    assert "cannot read" in other_host_reason


def test_should_credit_an_earlier_pass_to_a_lone_open_that_names_its_base(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    assert _reason(_bash_in(folder, "gh pr create --fill --base main")) is None
    assert _reason(_bash_in(folder, "gh pr create --fill --title 'one pass, then fixes'")) is None


def test_should_deny_an_earlier_pass_for_an_open_on_another_host(
    branch_checkout: tuple[Path, str], github_repository: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    assert _reason(_bash_in(folder, "gh pr create --fill -R github.com/acme/tools")) is None
    other_host_command = "gh pr create --fill -R ghe.example.com/acme/tools"
    assert "no clean review" in _deny_reason(_bash_in(folder, other_host_command))
    monkeypatch.setenv("GH_HOST", "ghe.example.com")
    assert "no clean review" in _deny_reason(_bash_in(folder, "gh pr create --fill -R acme/tools"))


def test_should_deny_an_earlier_pass_when_the_session_names_another_repository(
    branch_checkout: tuple[Path, str], github_repository: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    monkeypatch.setenv("GH_REPO", "acme/tools")
    assert _reason(_bash_in(folder, "gh pr create --fill --base main")) is None
    monkeypatch.setenv("GH_REPO", "evil/tools")
    assert "no clean review" in _deny_reason(_bash_in(folder, "gh pr create --fill --base main"))


def test_should_deny_an_earlier_pass_when_gh_resolves_the_open_to_another_remote(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    assert _reason(_bash_in(folder, "gh pr create --fill --base main")) is None
    _git(folder, "remote", "add", "upstream", "https://github.com/upstream/tools.git")
    _git(folder, "config", "remote.upstream.gh-resolved", "base")
    assert "no clean review" in _deny_reason(_bash_in(folder, "gh pr create --fill --base main"))
    assert (
        _reason(_bash_in(folder, "gh pr create --repo acme/tools --fill --base main --head feature"))
        is None
    )


def test_should_deny_an_earlier_pass_when_origin_resolves_to_another_repository(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    _git(folder, "config", "remote.origin.gh-resolved", "base")
    assert _reason(_bash_in(folder, "gh pr create --fill --base main")) is None
    _git(folder, "config", "remote.origin.gh-resolved", "upstream/tools")
    assert "no clean review" in _deny_reason(_bash_in(folder, "gh pr create --fill --base main"))


def test_should_deny_an_earlier_pass_when_the_folder_has_a_second_remote(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    _git(folder, "remote", "add", "Origin", "https://github.com/upstream/tools.git")
    assert "no clean review" in _deny_reason(_bash_in(folder, "gh pr create --fill --base main"))


@pytest.mark.parametrize("session_repository", ["github.com/acme/tools", "GitHub.COM/acme/tools"])
def test_should_credit_an_earlier_pass_when_the_session_names_the_repository_with_the_github_host(
    branch_checkout: tuple[Path, str],
    github_repository: Path,
    monkeypatch: pytest.MonkeyPatch,
    session_repository: str,
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    monkeypatch.setenv("GH_REPO", session_repository)
    assert _reason(_bash_in(folder, "gh pr create --fill --base main")) is None


def test_should_deny_an_earlier_pass_when_the_session_names_the_repository_on_another_host(
    branch_checkout: tuple[Path, str], github_repository: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = _fixed_after_a_pass_with_stack_at_the_review(branch_checkout, github_repository)
    monkeypatch.setenv("GH_REPO", "ghe.example.com/acme/tools")
    assert "no clean review" in _deny_reason(_bash_in(folder, "gh pr create --fill --base main"))


def _push_squash_of_to_main(folder: Path, github_repository: Path, squashed_head: str) -> None:
    squashed_tree = _git(folder, "rev-parse", f"{squashed_head}^{{tree}}")
    squash_commit = _git(
        folder,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "commit-tree",
        squashed_tree,
        "-p",
        "main",
        "-m",
        "squash feature",
    )
    _git(folder, "push", "--quiet", str(github_repository), f"{squash_commit}:refs/heads/main")


def test_should_deny_an_earlier_pass_on_a_reused_branch_whose_reviewed_work_the_base_squashed_in(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, reviewed_head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 2)
    _push_squash_of_to_main(folder, github_repository, reviewed_head)
    _commit_and_push(folder, github_repository, "second pull request work")
    _git(folder, "fetch", "--quiet", "origin")
    assert "no clean review" in _deny_reason(_create_tool(folder))
    assert "no clean review" in _deny_reason(_bash_in(folder, "gh pr create --fill"))


def test_should_tell_the_agent_to_fetch_the_base_when_github_moved_it_past_the_local_clone(
    branch_checkout: tuple[Path, str], github_repository: Path, tmp_path: Path
) -> None:
    folder, reviewed_head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 2)
    _commit_and_push(folder, github_repository, "fix")
    other_clone = tmp_path / "other clone"
    subprocess.run(
        ["git", "clone", "--quiet", "--branch", "main", str(github_repository), str(other_clone)],
        check=True,
    )
    _commit_on(other_clone, "someone else")
    _git(other_clone, "push", "--quiet", "origin", "main")
    reason = _deny_reason(_create_tool(folder))
    assert "git fetch origin main" in reason
    assert "no clean review" not in reason
    assert "git fetch origin`" in _deny_reason(_bash_in(folder, "gh pr create --fill"))
    _git(folder, "fetch", "--quiet", "origin")
    assert _reason(_create_tool(folder)) is None
    assert _reason(_bash_in(folder, "gh pr create --fill")) is None


def _fixed_after_a_pass(branch_checkout: tuple[Path, str], github_repository: Path) -> tuple[Path, str]:
    folder, reviewed_head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 2)
    _commit_and_push(folder, github_repository, "fix")
    return folder, reviewed_head


def _assert_names_the_recorded_pass_and_no_new_review(reason: str, reviewed_head: str) -> None:
    assert "no clean review for head" in reason
    assert f"A review pass on {reviewed_head}" in reason
    assert "is recorded" in reason
    assert "Run one review pass" not in reason


@pytest.mark.parametrize(
    "command",
    [
        "cd . && gh pr create --fill",
        "gh pr create --fill --title fix(gate)",
        "gh pr create --fill --body a;b",
        "gh pr create --fill > created.txt",
    ],
)
def test_should_tell_an_open_that_is_not_the_whole_command_to_run_alone_without_a_new_review(
    branch_checkout: tuple[Path, str], github_repository: Path, command: str
) -> None:
    folder, reviewed_head = _fixed_after_a_pass(branch_checkout, github_repository)
    reason = _deny_reason(_bash_in(folder, command))
    _assert_names_the_recorded_pass_and_no_new_review(reason, reviewed_head)
    assert "as its own command" in reason
    assert "--body-file" in reason
    assert "create pull request tool" in reason


def test_should_tell_a_create_tool_call_with_no_base_to_name_its_base_without_a_new_review(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, reviewed_head = _fixed_after_a_pass(branch_checkout, github_repository)
    payload = _create_tool(folder)
    del payload["tool_input"]["base"]
    reason = _deny_reason(payload)
    _assert_names_the_recorded_pass_and_no_new_review(reason, reviewed_head)
    assert "names no base" in reason


def test_should_name_the_base_it_could_not_read_without_asking_for_a_new_review(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, reviewed_head = _fixed_after_a_pass(branch_checkout, github_repository)
    reason = _deny_reason(_bash_in(folder, "gh pr create --fill --base missing"))
    _assert_names_the_recorded_pass_and_no_new_review(reason, reviewed_head)
    assert "could not read the base `missing` of acme/tools" in reason


def test_should_name_the_other_host_without_asking_for_a_new_review(
    branch_checkout: tuple[Path, str], github_repository: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, reviewed_head = _fixed_after_a_pass(branch_checkout, github_repository)
    monkeypatch.setenv("GH_HOST", "ghe.example.com")
    reason = _deny_reason(_bash_in(folder, "gh pr create --fill --base main"))
    _assert_names_the_recorded_pass_and_no_new_review(reason, reviewed_head)
    assert "`GH_HOST` is ghe.example.com" in reason


def test_should_name_a_repository_flag_on_another_host_without_asking_for_a_new_review(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, reviewed_head = _fixed_after_a_pass(branch_checkout, github_repository)
    reason = _deny_reason(_bash_in(folder, "gh pr create --fill -R ghe.example.com/acme/tools"))
    _assert_names_the_recorded_pass_and_no_new_review(reason, reviewed_head)
    assert "cannot read" in reason


def test_should_name_the_session_repository_without_asking_for_a_new_review(
    branch_checkout: tuple[Path, str], github_repository: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, reviewed_head = _fixed_after_a_pass(branch_checkout, github_repository)
    monkeypatch.setenv("GH_REPO", "evil/tools")
    reason = _deny_reason(_bash_in(folder, "gh pr create --fill --base main"))
    _assert_names_the_recorded_pass_and_no_new_review(reason, reviewed_head)
    assert "`GH_REPO` is evil/tools" in reason


def test_should_tell_an_open_beside_a_second_remote_to_pass_the_repository_without_a_new_review(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, reviewed_head = _fixed_after_a_pass(branch_checkout, github_repository)
    _git(folder, "remote", "add", "upstream", "https://github.com/upstream/tools.git")
    reason = _deny_reason(_bash_in(folder, "gh pr create --fill --base main"))
    _assert_names_the_recorded_pass_and_no_new_review(reason, reviewed_head)
    assert "Pass `--repo acme/tools`" in reason


def test_should_name_the_other_branch_that_holds_the_reviewed_commit(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, reviewed_head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 2)
    _git(folder, "branch", "feature-backup")
    _commit_and_push(folder, github_repository, "fix")
    reason = _deny_reason(_bash_in(folder, "gh pr create --fill"))
    _assert_names_the_recorded_pass_and_no_new_review(reason, reviewed_head)
    assert f"refs/heads/feature-backup holds {reviewed_head}" in reason


def test_should_say_the_branch_list_could_not_be_read_when_that_read_fails(
    branch_checkout: tuple[Path, str], github_repository: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, reviewed_head = _fixed_after_a_pass(branch_checkout, github_repository)
    run_before_patch = open_request.child_stdout

    def refuse_the_branch_list(*all_arguments: object, **all_keywords: object) -> str | None:
        all_command_words = all_arguments[0]
        assert isinstance(all_command_words, list)
        if "for-each-ref" in all_command_words:
            return None
        return run_before_patch(*all_arguments, **all_keywords)

    monkeypatch.setattr(open_request, "child_stdout", refuse_the_branch_list)
    reason = _deny_reason(_bash_in(folder, "gh pr create --fill"))
    _assert_names_the_recorded_pass_and_no_new_review(reason, reviewed_head)
    assert "could not list the branches" in reason


def test_should_ask_for_a_new_review_when_the_base_already_holds_the_reviewed_content(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, reviewed_head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 2)
    _push_squash_of_to_main(folder, github_repository, reviewed_head)
    _commit_and_push(folder, github_repository, "second pull request work")
    _git(folder, "fetch", "--quiet", "origin")
    reason = _deny_reason(_create_tool(folder))
    assert f"A review pass on {reviewed_head}" in reason
    assert "already holds the content of" in reason
    assert "Run one review pass" in reason


def test_should_ask_for_a_new_review_when_the_base_already_holds_the_reviewed_commit(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, reviewed_head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 2)
    _commit_and_push(folder, github_repository, "fix")
    _git(github_repository, "update-ref", "refs/heads/main", reviewed_head)
    reason = _deny_reason(_create_tool(folder))
    assert f"A review pass on {reviewed_head}" in reason
    assert f"already holds {reviewed_head}" in reason
    assert "Run one review pass" in reason


def test_should_credit_an_earlier_pass_when_only_the_branch_own_tracking_reference_sits_at_the_review(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, reviewed_head = branch_checkout
    _git(folder, "push", "--quiet", "--set-upstream", "origin", "feature")
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 2)
    _commit_on(folder, "fix")
    _git(folder, "push", "--quiet", str(github_repository), "HEAD:feature")
    _git(folder, "update-ref", "refs/remotes/origin/feature", reviewed_head)
    assert _git(folder, "rev-parse", "refs/remotes/origin/feature") == reviewed_head
    assert _reason(_bash_in(folder, "gh pr create --fill")) is None
    assert _reason(_create_tool(folder)) is None


def test_should_still_deny_when_another_origin_branch_sits_at_the_review(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, reviewed_head = branch_checkout
    _git(folder, "push", "--quiet", "--set-upstream", "origin", "feature")
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 2)
    _git(folder, "update-ref", "refs/remotes/origin/feature-copy", reviewed_head)
    _commit_on(folder, "fix")
    _git(folder, "push", "--quiet", str(github_repository), "HEAD:feature")
    reason = _deny_reason(_bash_in(folder, "gh pr create --fill"))
    assert f"refs/remotes/origin/feature-copy holds {reviewed_head}" in reason


def test_should_still_deny_when_a_fork_head_shares_the_branch_name_of_an_origin_branch_at_the_review(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, reviewed_head = branch_checkout
    _git(folder, "push", "--quiet", "--set-upstream", "origin", "feature")
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 2)
    fork_head = _commit_on(folder, "fix")
    fork_repository = github_repository.parent.parent / "someone" / "tools.git"
    subprocess.run(["git", "init", "--quiet", "--bare", str(fork_repository)], check=True)
    _git(folder, "push", "--quiet", str(fork_repository), "HEAD:refs/heads/feature")
    assert _git(fork_repository, "rev-parse", "feature") == fork_head
    reason = _deny_reason(_create_tool(folder, "someone:feature"))
    assert f"refs/remotes/origin/feature holds {reviewed_head}" in reason


@pytest.mark.parametrize(
    ("setting", "refspec"),
    [
        ("remote.origin.fetch", "+refs/heads/other:refs/remotes/origin/feature"),
        ("remote.upstream.fetch", "+refs/heads/*:refs/remotes/*"),
        ("remote.upstream.fetch", "+refs/heads/feature:refs/remotes/origin/feature"),
    ],
)
def test_should_keep_the_deny_when_a_fetch_setting_can_write_another_branch_onto_the_origin_tracking_name(
    branch_checkout: tuple[Path, str], github_repository: Path, setting: str, refspec: str
) -> None:
    folder, reviewed_head = branch_checkout
    _git(folder, "push", "--quiet", "--set-upstream", "origin", "feature")
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 2)
    _commit_on(folder, "fix")
    _git(folder, "push", "--quiet", str(github_repository), "HEAD:feature")
    _git(folder, "update-ref", "refs/remotes/origin/feature", reviewed_head)
    command = "gh pr create --fill --repo acme/tools"
    assert _reason(_bash_in(folder, command)) is None
    _git(folder, "config", "--add", setting, refspec)
    reason = _deny_reason(_bash_in(folder, command))
    _assert_names_the_recorded_pass_and_no_new_review(reason, reviewed_head)
    assert f"refs/remotes/origin/feature holds {reviewed_head}" in reason
    assert refspec in reason
    assert "+refs/heads/*:refs/remotes/origin/*" in reason


def _commit_file_on(folder: Path, name: str, text: str, message: str) -> str:
    (folder / name).write_text(text, encoding="utf-8")
    _git(folder, "add", name)
    return _commit_on(folder, message)


def test_should_credit_an_earlier_pass_whose_reviewed_commit_conflicts_with_a_moved_base(
    branch_checkout: tuple[Path, str], github_repository: Path, tmp_path: Path
) -> None:
    folder, _first_head = branch_checkout
    reviewed_head = _commit_file_on(folder, "shared.txt", "feature edit\n", "feature edits shared")
    _git(folder, "push", "--quiet", str(github_repository), "feature")
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 2)
    _commit_and_push(folder, github_repository, "fix")
    other_clone = tmp_path / "base mover"
    subprocess.run(
        ["git", "clone", "--quiet", "--branch", "main", str(github_repository), str(other_clone)],
        check=True,
    )
    _commit_file_on(other_clone, "shared.txt", "main edit\n", "main edits shared")
    _git(other_clone, "push", "--quiet", "origin", "main")
    _git(folder, "fetch", "--quiet", "origin")
    assert _reason(_create_tool(folder)) is None


def test_should_tell_a_pass_with_findings_at_the_head_itself_to_commit_and_push_the_fixes(
    branch_checkout: tuple[Path, str],
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 2)
    for each_payload in (_create_tool(folder), _bash_in(folder, "gh pr create --fill --base main")):
        reason = _first_try_reason(each_payload)
        assert f"no clean review for head {head}" in reason
        assert f"A review pass on {head}, this head itself, is recorded with 2 findings" in reason
        assert "git push origin HEAD:refs/heads/feature" in reason
        assert "Run one review pass" not in reason


def test_should_tell_an_open_whose_fix_commits_are_not_pushed_to_push_them(
    branch_checkout: tuple[Path, str],
) -> None:
    folder, reviewed_head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 3)
    _commit_on(folder, "fix")
    for each_payload in (_create_tool(folder), _bash_in(folder, "gh pr create --fill --base main")):
        reason = _first_try_reason(each_payload)
        assert f"A review pass on {reviewed_head}, this head itself, is recorded with 3 findings" in reason
        assert "open the pull request at the head GitHub holds" in reason
        assert "Run one review pass" not in reason


def test_should_say_the_local_branch_is_behind_its_pushed_fix_commits(
    branch_checkout: tuple[Path, str], github_repository: Path, tmp_path: Path
) -> None:
    folder, reviewed_head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 2)
    other_clone = tmp_path / "fixing clone"
    subprocess.run(
        ["git", "clone", "--quiet", "--branch", "feature", str(github_repository), str(other_clone)],
        check=True,
    )
    fixed_head = _commit_on(other_clone, "fix")
    _git(other_clone, "push", "--quiet", "origin", "feature")
    _git(folder, "fetch", "--quiet", "origin")
    reason = _deny_reason(_create_tool(folder))
    _assert_names_the_recorded_pass_and_no_new_review(reason, reviewed_head)
    assert "local branch `feature` is behind this head" in reason
    assert f"git merge --ff-only {fixed_head}" in reason
    assert "Delete" not in reason
    _commit_on(folder, "local work the head lacks")
    diverged_reason = _first_try_reason(_create_tool(folder))
    assert "refs/heads/feature holds" in diverged_reason
    assert "is behind" not in diverged_reason


def test_should_name_the_newest_recorded_pass_when_every_pass_gets_no_credit(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, first_reviewed = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_reviewed, 2)
    second_reviewed = _commit_and_push(folder, github_repository, "second work")
    merge_review_receipt.record_open_review("acme/tools", second_reviewed, 2)
    _git(folder, "branch", "feature-backup")
    _commit_and_push(folder, github_repository, "fix")
    reason = _deny_reason(_create_tool(folder))
    assert f"A review pass on {second_reviewed}" in reason
    assert first_reviewed not in reason


def test_should_name_every_refused_character_in_the_reason_and_the_docs() -> None:
    spelled_by_character = {"\n": "a line break", "\r": "a line break", "`": "a backtick"}
    all_doc_paths = [HOOKS_DIRECTORY / "features" / "conduct-gates.md"]
    all_doc_list_pairs = []
    for each_path in all_doc_paths:
        [doc_list_pair] = re.findall(
            r"none of ([^.]*?) outside quotes, and no ([^.]*?) anywhere", each_path.read_text(encoding="utf-8")
        )
        all_doc_list_pairs.append(doc_list_pair)
    [reason_list_pair] = re.findall(
        r"Outside quotes, any of (.*?) counts as another word, and (.*?) counts anywhere",
        NOT_LONE_CAUSE.format(),
    )
    all_character_groups = (LONE_CREATE_UNQUOTED_REFUSED_CHARACTERS, ALL_LONE_CREATE_REFUSED_CHARACTERS)
    all_characters_with_group = [
        (each_character, each_group_index)
        for each_group_index, each_group in enumerate(all_character_groups)
        for each_character in each_group
    ]
    for each_character, each_group_index in all_characters_with_group:
        reason_list = reason_list_pair[each_group_index]
        spelled = spelled_by_character.get(each_character)
        assert (spelled or each_character) in (
            reason_list if spelled else set(reason_list.replace(",", " ").split())
        )
        assert all(
            (spelled or f"`{each_character}`") in each_doc_list_pair[each_group_index]
            for each_doc_list_pair in all_doc_list_pairs
        )


def test_should_name_one_review_pass_then_fixes_when_an_open_is_denied(
    branch_checkout: tuple[Path, str],
) -> None:
    folder, _head = branch_checkout
    reason = _deny_reason(_create_tool(folder))
    assert "one review pass" in reason
    assert "re-verify the new head with a fresh review pass" in reason
    assert "until a pass reports zero findings" not in reason


def test_should_deny_a_merge_pinned_to_a_fix_commit_after_an_open_pass_with_findings(
    branch_checkout: tuple[Path, str], github_repository: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, reviewed_head = branch_checkout
    monkeypatch.chdir(folder)
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 2)
    fixed_head = _commit_and_push(folder, github_repository, "fix")
    assert "no clean review" in _deny_reason(_merge_tool(fixed_head))


def test_should_read_gh_pr_create_with_repo_and_head(branch_checkout: tuple[Path, str]) -> None:
    folder, head = branch_checkout
    command = "gh pr create --repo acme/tools --head feature --title t --body b"
    assert "no clean review" in _deny_reason(_bash_in(folder, command))
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    assert _reason(_bash_in(folder, command)) is None


def test_should_read_gh_pr_create_repository_from_origin(branch_checkout: tuple[Path, str]) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    assert _reason(_bash_in(folder, "gh pr create --fill")) is None


def test_should_read_the_pull_request_script_create(branch_checkout: tuple[Path, str]) -> None:
    folder, head = branch_checkout
    command = "python scripts/pull_request.py create --repo acme/tools --head feature"
    assert f"head {head}" in _deny_reason(_bash_in(folder, command))


def test_should_deny_a_pull_request_open_whose_head_cannot_be_read(tmp_path: Path) -> None:
    reason = _deny_reason(_create_tool(tmp_path, head="missing-branch"))
    assert "names no repository or head commit" in reason


def test_should_read_the_pushed_head_of_a_branch_outside_any_checkout(
    branch_checkout: tuple[Path, str], tmp_path: Path
) -> None:
    _folder, head = branch_checkout
    outside = tmp_path / "outside"
    outside.mkdir()
    assert f"no clean review for head {head}" in _deny_reason(_create_tool(outside))
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    assert _reason(_create_tool(outside)) is None


def test_should_read_the_checkout_head_when_github_lists_no_such_repository(
    branch_checkout: tuple[Path, str],
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/ghost", head, 0)
    unlisted_create = _create_tool(folder)
    unlisted_create["tool_input"]["repo"] = "ghost"
    assert _reason(unlisted_create) is None


def test_should_allow_a_pull_request_open_in_an_exempt_repository(
    branch_checkout: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, _head = branch_checkout
    monkeypatch.setenv("CLAUDE_MERGE_REVIEW_EXEMPT_REPOSITORIES", "acme/tools")
    assert _reason(_create_tool(folder)) is None


def test_should_allow_a_merge_pinned_to_the_head_reviewed_clean_before_open() -> None:
    merge_review_receipt.record_open_review("acme/tools", CLEAN_HEAD, 0)
    assert _reason(_merge_tool(CLEAN_HEAD)) is None
    command = f"gh pr merge 12 --repo acme/tools --match-head-commit {CLEAN_HEAD[:7]}"
    assert _reason(_bash(command)) is None


def test_should_deny_a_merge_pinned_to_a_head_whose_open_pass_only_ruled_findings_out(
    ruled_checkout: tuple[Path, str],
) -> None:
    _folder, head = ruled_checkout
    _record_open_pass(head, 2, 2, "a.py:1,b.py:2")
    assert "no clean review" in _deny_reason(_merge_tool(head))


def test_should_deny_a_merge_pinned_past_the_head_reviewed_before_open() -> None:
    merge_review_receipt.record_open_review("acme/tools", CLEAN_HEAD, 0)
    assert "no clean review" in _deny_reason(_merge_tool(NEW_HEAD))


def test_should_deny_an_unpinned_merge_with_only_an_open_review() -> None:
    merge_review_receipt.record_open_review("acme/tools", CLEAN_HEAD, 0)
    assert "no clean review" in _deny_reason(_merge_tool())


def test_should_not_accept_an_open_review_from_another_repository() -> None:
    merge_review_receipt.record_open_review("acme/other", CLEAN_HEAD, 0)
    assert "no clean review" in _deny_reason(_merge_tool(CLEAN_HEAD))


def test_should_accept_an_open_review_recorded_under_the_old_owner() -> None:
    merge_review_receipt.record_open_review("oldowner/tools", CLEAN_HEAD, 0)
    assert _reason(_merge_tool(CLEAN_HEAD)) is None


def test_should_deny_a_merge_whose_numbered_pass_found_findings_at_the_open_reviewed_head() -> None:
    merge_review_receipt.record_open_review("acme/tools", CLEAN_HEAD, 0)
    merge_review_receipt.record_review("acme/tools", 12, CLEAN_HEAD, 2)
    assert "no clean review" in _deny_reason(_merge_tool(CLEAN_HEAD))


def test_should_ignore_an_open_receipt_whose_head_is_not_a_commit(receipt_folder: Path) -> None:
    heads_folder = receipt_folder / "heads"
    heads_folder.mkdir()
    (heads_folder / "acme__tools__a.json").write_text(
        '{"head": "a", "findings": 0}', encoding="utf-8"
    )
    assert "no clean review" in _deny_reason(_merge_tool(CLEAN_HEAD))


def test_should_check_a_merge_chained_after_a_reviewed_open(
    branch_checkout: tuple[Path, str],
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    command = (
        "gh pr create --repo acme/tools --head feature --fill && "
        f"gh pr merge 12 --repo acme/tools --match-head-commit {NEW_HEAD}"
    )
    assert "no clean review" in _deny_reason(_bash_in(folder, command))


def test_should_read_the_pushed_branch_before_the_local_one(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, local_head = branch_checkout
    _git(
        folder,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "commit",
        "--quiet",
        "--allow-empty",
        "-m",
        "pushed",
    )
    pushed_head = _git(folder, "rev-parse", "HEAD")
    _git(folder, "push", "--quiet", str(github_repository), "HEAD:feature")
    _git(folder, "reset", "--quiet", "--hard", local_head)
    merge_review_receipt.record_open_review("acme/tools", local_head, 0)
    assert f"head {pushed_head}" in _deny_reason(_create_tool(folder))


def test_should_read_the_github_branch_before_the_fetched_one_for_a_shell_open(
    branch_checkout: tuple[Path, str],
) -> None:
    folder, pushed_head = branch_checkout
    fetched_head = _commit_on(folder, "fetched")
    _git(folder, "update-ref", "refs/remotes/origin/feature", fetched_head)
    merge_review_receipt.record_open_review("acme/tools", fetched_head, 0)
    for each_command in ("gh pr create --repo acme/tools --head feature", "gh pr create --fill"):
        assert f"head {pushed_head}" in _first_try_reason(_bash_in(folder, each_command))


def test_should_read_a_fork_head_of_a_shell_open_from_the_fork(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, reviewed_head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 0)
    fork_repository = github_repository.parent.parent / "someone" / "tools.git"
    subprocess.run(["git", "init", "--quiet", "--bare", str(fork_repository)], check=True)
    _git(folder, "checkout", "--quiet", "-b", "unreviewed", "main")
    fork_head = _commit_on(folder, "unreviewed")
    _git(folder, "push", "--quiet", str(fork_repository), "HEAD:refs/heads/feature")
    _git(folder, "checkout", "--quiet", "feature")
    _git(folder, "update-ref", "refs/remotes/origin/feature", reviewed_head)
    command = "gh pr create --fill --base main --head someone:feature"
    assert f"head {fork_head}" in _deny_reason(_bash_in(folder, command))
    missing_fork_command = "gh pr create --fill --base main --head nobody:feature"
    assert _deny_reason(_bash_in(folder, missing_fork_command)) == UNKNOWN_OPEN_TARGET_REASON


@pytest.mark.parametrize("place", ["outside any checkout", "detached HEAD"])
def test_should_name_the_re_record_step_for_an_earlier_pass_recorded_with_no_branch(
    branch_checkout: tuple[Path, str], github_repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, place: str
) -> None:
    folder, reviewed_head = branch_checkout
    if place == "detached HEAD":
        _git(folder, "checkout", "--quiet", "--detach", reviewed_head)
    else:
        outside_folder = tmp_path / "outside"
        outside_folder.mkdir()
        monkeypatch.chdir(outside_folder)
    merge_review_receipt.main(["acme/tools", "open", reviewed_head, "2"], io.StringIO())
    monkeypatch.chdir(folder)
    _git(folder, "checkout", "--quiet", "feature")
    _commit_on(folder, "fix")
    _git(folder, "push", "--quiet", str(github_repository), "HEAD:feature")
    reason = _deny_reason(_bash_in(folder, "gh pr create --fill --base main"))
    _assert_names_the_recorded_pass_and_no_new_review(reason, reviewed_head)
    assert "recorded with 2 findings and no branch" in reason
    assert f"merge_review_receipt.py acme/tools open {reviewed_head} 2`" in reason
    merge_review_receipt.main(["acme/tools", "open", reviewed_head, "2"], io.StringIO())
    assert _reason(_bash_in(folder, "gh pr create --fill --base main")) is None


def test_should_give_no_earlier_pass_credit_when_github_does_not_answer_for_the_head(
    branch_checkout: tuple[Path, str], github_repository: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, reviewed_head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", reviewed_head, 2)
    _commit_on(folder, "fix")
    _git(folder, "push", "--quiet", str(github_repository), "HEAD:feature")
    command = "gh pr create --fill --base main"
    assert _reason(_bash_in(folder, command)) is None
    monkeypatch.setattr(open_request, "_remote_listing", lambda _url, _reference: None)
    reason = _deny_reason(_bash_in(folder, command))
    _assert_names_the_recorded_pass_and_no_new_review(reason, reviewed_head)
    assert "could not read the head branch `feature` on GitHub" in reason


def test_should_not_match_an_open_receipt_on_a_short_pinned_head() -> None:
    merge_review_receipt.record_open_review("acme/tools", CLEAN_HEAD, 0)
    assert "no clean review" in _deny_reason(_merge_tool(CLEAN_HEAD[:3]))


def test_should_allow_an_open_in_an_exempt_repository_with_an_unread_head(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_MERGE_REVIEW_EXEMPT_REPOSITORIES", "acme/tools")
    assert _reason(_create_tool(tmp_path, head="missing-branch")) is None


def test_should_skip_options_quoted_inside_the_title_or_body(
    branch_checkout: tuple[Path, str],
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    command = (
        "gh pr create --repo acme/tools --title 'use -R other/x' "
        f"--body \"curl -H 'Accept: x'; -H {NEW_HEAD}\" --head feature"
    )
    assert _reason(_bash_in(folder, command)) is None


def test_should_read_the_head_in_the_folder_a_cd_moves_to(
    branch_checkout: tuple[Path, str], tmp_path: Path
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    assert _reason(_bash_in(elsewhere, f'cd "{folder}" && gh pr create --fill')) is None
    assert "names no repository or head commit" in _deny_reason(
        _bash_in(folder, f'cd "{elsewhere}" && gh pr create --repo acme/tools --fill')
    )


@pytest.fixture
def two_branch_checkout(branch_checkout: tuple[Path, str]) -> tuple[Path, str, str]:
    folder, first_head = branch_checkout
    _git(folder, "checkout", "--quiet", "-b", "second")
    _git(
        folder,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "commit",
        "--quiet",
        "--allow-empty",
        "-m",
        "second",
    )
    return folder, first_head, _git(folder, "rev-parse", "HEAD")


def test_should_deny_the_second_chained_open_when_only_the_first_head_was_reviewed(
    two_branch_checkout: tuple[Path, str, str],
) -> None:
    folder, first_head, second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    command = (
        "gh pr create --repo acme/tools --head feature --fill && "
        "gh pr create --repo acme/tools --head second --fill"
    )
    assert f"no clean review for head {second_head}" in _deny_reason(_bash_in(folder, command))


def test_should_deny_a_script_create_chained_after_a_reviewed_gh_create(
    two_branch_checkout: tuple[Path, str, str],
) -> None:
    folder, first_head, second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    command = (
        "gh pr create --repo acme/tools --head feature --fill; "
        "python scripts/pull_request.py create --repo acme/tools --head second"
    )
    assert f"no clean review for head {second_head}" in _deny_reason(_bash_in(folder, command))


def test_should_deny_the_second_open_on_its_own_line_when_only_the_first_head_was_reviewed(
    two_branch_checkout: tuple[Path, str, str],
) -> None:
    folder, first_head, second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    command = (
        "gh pr create --repo acme/tools --head feature --fill\n"
        "gh pr create --repo acme/tools --head second --fill"
    )
    assert f"no clean review for head {second_head}" in _deny_reason(_bash_in(folder, command))


def test_should_read_the_origin_once_for_creates_in_one_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    all_started_commands: list[list[str]] = []

    def answer_origin_and_head(all_command_words: list[str], *_all_arguments: object) -> str:
        all_started_commands.append(all_command_words)
        if "get-url" in all_command_words:
            return "https://github.com/acme/tools.git\n"
        if "ls-remote" in all_command_words:
            return f"{CLEAN_HEAD}\t{all_command_words[-1]}\n"
        return CLEAN_HEAD + "\n"

    monkeypatch.setattr(open_request, "child_stdout", answer_origin_and_head)
    merge_review_receipt.record_open_review("acme/tools", CLEAN_HEAD, 0)
    command = "gh pr create --head one --fill && gh pr create --head two --fill"
    assert _reason(_bash_in(tmp_path, command)) is None
    all_origin_reads = [
        each_command for each_command in all_started_commands if "get-url" in each_command
    ]
    assert len(all_origin_reads) == 1
    assert len(all_started_commands) == 3


def test_should_name_the_first_unreviewed_open_in_command_order(
    two_branch_checkout: tuple[Path, str, str],
) -> None:
    folder, first_head, second_head = two_branch_checkout
    command = (
        "gh pr create --repo acme/tools --head second --fill && "
        "gh pr create --repo acme/tools --head feature --fill"
    )
    reason = _deny_reason(_bash_in(folder, command))
    assert f"no clean review for head {second_head}" in reason
    assert first_head not in reason


def test_should_allow_chained_opens_when_every_head_was_reviewed(
    two_branch_checkout: tuple[Path, str, str],
) -> None:
    folder, first_head, second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    merge_review_receipt.record_open_review("acme/tools", second_head, 0)
    command = (
        "gh pr create --repo acme/tools --head feature --fill && "
        "gh pr create --repo acme/tools --head second --fill"
    )
    assert _reason(_bash_in(folder, command)) is None


def _clock_past_the_read_deadline() -> Callable[[], float]:
    all_readings = iter([0.0])
    return lambda: next(all_readings, 1000.0)


def test_should_deny_a_reviewed_shell_open_whose_head_reads_ran_out_of_time(
    branch_checkout: tuple[Path, str],
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    payload = _bash_in(folder, "gh pr create --repo acme/tools --head feature --fill")
    assert _reason(payload) is None
    with read_deadlines_started(clock=_clock_past_the_read_deadline()):
        assert "names no repository or head commit" in _deny_reason(payload)


def test_should_start_no_github_listing_once_the_read_deadline_passed(
    branch_checkout: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    all_started_commands: list[list[str]] = []
    start_before_patch = gate_run_reads.subprocess.Popen

    def record_and_start(
        all_arguments: list[str], **all_keyword_arguments: object
    ) -> subprocess.Popen[str]:
        all_started_commands.append(all_arguments)
        return start_before_patch(all_arguments, **all_keyword_arguments)

    monkeypatch.setattr(gate_run_reads.subprocess, "Popen", record_and_start)
    with read_deadlines_started(clock=_clock_past_the_read_deadline()):
        assert "names no repository or head commit" in _deny_reason(_create_tool(folder))
    assert all_started_commands == []


def test_should_say_a_second_run_may_pass_when_a_git_read_ran_out_of_time(
    branch_checkout: tuple[Path, str],
) -> None:
    folder, _head = branch_checkout
    payload = _bash_in(folder, "gh pr create --repo acme/tools --head feature --fill")
    with read_deadlines_started(clock=_clock_past_the_read_deadline()):
        assert _reason(payload) == UNKNOWN_OPEN_TARGET_REASON + READS_RAN_OUT_SENTENCE


def test_should_say_a_second_run_may_pass_when_the_github_listing_was_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _failing_git_on_path(tmp_path, monkeypatch)
    with read_deadlines_started(clock=_clock_past_the_read_deadline()):
        reason = _reason(_create_tool(tmp_path))
    assert reason == UNKNOWN_OPEN_TARGET_REASON + READS_RAN_OUT_SENTENCE


def test_should_not_say_a_second_run_may_pass_when_no_read_ran_out_of_time(
    branch_checkout: tuple[Path, str],
) -> None:
    folder, head = branch_checkout
    payload = _bash_in(folder, "gh pr create --repo acme/tools --head feature --fill")
    with read_deadlines_started(clock=lambda: 0.0):
        reason = _deny_reason(payload)
    assert f"no clean review for head {head}" in reason
    assert READS_RAN_OUT_SENTENCE not in reason


def _raise_check_fault(*_all_arguments: object) -> str | None:
    raise KeyError("head")


def test_should_deny_an_open_whose_check_raises(
    branch_checkout: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, _head = branch_checkout
    monkeypatch.setattr(gate, "open_deny_reason", _raise_check_fault)
    reason = _deny_reason(_bash_in(folder, "gh pr create --repo acme/tools --head feature --fill"))
    assert "merge review gate hit a fault" in reason
    assert "KeyError" in reason


def test_should_deny_a_merge_whose_check_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gate, "deny_reason", _raise_check_fault)
    reason = _deny_reason(_bash(f"gh pr merge 12 --repo acme/tools --match-head-commit {CLEAN_HEAD}"))
    assert "merge review gate hit a fault" in reason
    assert "KeyError" in reason


def test_should_leave_a_call_that_opens_and_merges_nothing_to_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(gate, "open_deny_reason", _raise_check_fault)
    monkeypatch.setattr(gate, "deny_reason", _raise_check_fault)
    assert gate.decision_for(_bash("git status")) is None


@pytest.mark.parametrize(
    "command",
    [
        "gh pr new --head second --fill",
        "gh -R acme/tools pr create --head second",
        "gh --repo=acme/tools pr create --head second",
        "GH_REPO=acme/tools gh pr create --head second",
        'bash -c "gh pr create --head second"',
        "python3 ~/.agents/skills/pr-lifecycle/scripts/pull_request.py create --head second",
    ],
)
def test_should_deny_every_create_spelling_whose_head_has_no_review(
    two_branch_checkout: tuple[Path, str, str], command: str
) -> None:
    folder, first_head, second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    reviewed_command = command.replace("--head second", "--head feature")
    assert _reason(_bash_in(folder, reviewed_command)) is None
    assert f"no clean review for head {second_head}" in _deny_reason(_bash_in(folder, command))


@pytest.mark.parametrize(
    "command",
    [
        "python3.11 pull_request.py create --head second",
        "python3 -u pull_request.py create --head second",
        "python -X dev pull_request.py create --head second",
        "py -3 pull_request.py create --head second",
        "uv run python pull_request.py create --head second",
        "uv run pull_request.py create --head second",
    ],
)
def test_should_deny_every_unmanaged_launcher_create_spelling_whatever_review_its_head_has(
    two_branch_checkout: tuple[Path, str, str], command: str
) -> None:
    folder, first_head, second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    reviewed_command = command.replace("--head second", "--head feature")
    assert "run the create on its own" in _deny_reason(_bash_in(folder, reviewed_command))
    assert f"no clean review for head {second_head}" in _deny_reason(_bash_in(folder, command))


def test_should_deny_a_create_whose_last_repository_flag_names_an_unreviewed_repository(
    branch_checkout: tuple[Path, str],
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    assert _reason(_bash_in(folder, "gh -R o/r pr create --repo acme/tools --head feature")) is None
    assert "no clean review" in _deny_reason(
        _bash_in(folder, "gh -R o/r pr create -R acme/tools --repo=a/b --repo=a/b --head feature")
    )


@pytest.mark.parametrize(
    "command",
    [
        "export GH_REPO=a/b ; gh pr create --head feature",
        "export GH_REPO=acme/tools && gh pr create --head feature",
        "GH_REPO=a/b ; gh pr create --head feature",
        "export GH_REPO ; gh pr create --head feature",
        "declare -x GH_REPO=a/b ; gh pr create --head feature",
        "typeset -x GH_REPO=a/b ; gh pr create --head feature",
        "eval 'export GH_REPO=a/b' ; gh pr create --head feature",
        "bash -c 'export GH_REPO=a/b ; gh pr create --head feature'",
        "GH_REPO=a/b bash -c 'gh pr create --head feature'",
        "env GH_REPO=a/b sh -c 'gh pr create --head feature'",
        "gh pr create --head feature ; export GH_REPO=a/b",
        "export GH_REPO+=a/b ; gh pr create --head feature",
        "GH_REPO+=a/b ; gh pr create --head feature",
        "GH_REPO+=a/b gh pr create --head feature",
        "GH_REPO=acme/tools GH_REPO+=x gh pr create --head feature",
    ],
)
def test_should_deny_as_unread_a_create_with_no_repository_when_the_command_sets_gh_repo(
    branch_checkout: tuple[Path, str], command: str
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    reason = _deny_reason(_bash_in(folder, command))
    assert "names no repository or head commit" in reason
    assert "--repo owner/name" in reason


@pytest.mark.parametrize(
    "command",
    [
        "GH_REPO=acme/tools gh pr create --head feature ; gh pr create --head feature",
        "echo GH_REPO=a/b ; gh pr create --head feature",
        "gh pr create --head feature --body 'export GH_REPO=a/b'",
        "GH_REPO+=a/b gh pr create --repo acme/tools --head feature",
        "GH_REPO=a/b GH_REPO=acme/tools gh pr create --head feature",
        "echo GH_REPO+=a/b ; gh pr create --head feature",
    ],
)
def test_should_read_a_create_that_names_its_own_repository_when_the_command_sets_gh_repo(
    branch_checkout: tuple[Path, str], command: str
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    assert _reason(_bash_in(folder, command)) is None


def test_should_deny_as_unread_a_create_past_the_unwrap_depth(
    branch_checkout: tuple[Path, str],
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    assert _reason(_bash_in(folder, "eval " * 18 + "'echo hi'")) is None
    command = "eval " * 18 + "'gh pr create --head feature'"
    assert "names no repository or head commit" in _deny_reason(_bash_in(folder, command))


@pytest.mark.parametrize(
    "command",
    [
        "gh pr create --title --repo=x/y --head feature",
        "gh pr create --head feature --title --repo x/y",
        "gh pr create --head feature --title -Hsecond",
        "gh pr create --head feature --body -H --title second",
        "gh pr create --head feature -bHsecond",
        "gh pr create --head feature -tH second",
    ],
)
def test_should_read_a_flag_word_that_is_the_value_of_another_option_as_that_value(
    two_branch_checkout: tuple[Path, str, str], command: str
) -> None:
    folder, first_head, _second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    assert _reason(_bash_in(folder, command)) is None


@pytest.mark.parametrize(
    "command",
    [
        "gh pr create --head feature --body '$(gh pr create --head second)'",
        "gh pr create --head feature --title '`gh pr create --head second`'",
        "gh pr create --head feature ; echo '$(gh pr create --head second)'",
        "gh pr create --head feature ; echo \\$(gh pr create --head second)",
        "gh pr create --head feature ; echo \\`gh pr create --head second\\`",
    ],
)
def test_should_read_no_create_in_a_substitution_bash_does_not_run(
    two_branch_checkout: tuple[Path, str, str], command: str
) -> None:
    folder, first_head, _second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    assert _reason(_bash_in(folder, command)) is None


@pytest.mark.parametrize(
    "command",
    [
        'gh pr create --head feature --body "$(gh pr create --head second)"',
        'gh pr create --head feature --body "$(gh pr create --title \\"x\\" --head second)"',
        "gh pr create --head feature ; echo $(gh pr create --head second)",
    ],
)
def test_should_deny_a_create_in_a_substitution_bash_runs_on_an_unreviewed_head(
    two_branch_checkout: tuple[Path, str, str], command: str
) -> None:
    folder, first_head, second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    assert f"no clean review for head {second_head}" in _deny_reason(_bash_in(folder, command))


@pytest.mark.parametrize(
    "command",
    [
        "gh pr create --head feature ; case x in x) gh pr create --head second ;; esac",
        "gh pr create --head feature ; case x in x) gh -R acme/tools pr create --head second ;; esac",
        "case x in x) gh pr create --head feature ;; y) gh pr create --head second ;; esac",
    ],
)
def test_should_deny_a_create_in_a_case_arm_on_an_unreviewed_head(
    two_branch_checkout: tuple[Path, str, str], command: str
) -> None:
    folder, first_head, second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    assert f"no clean review for head {second_head}" in _deny_reason(_bash_in(folder, command))


def test_should_deny_a_create_whose_short_flag_cluster_names_an_unreviewed_head(
    two_branch_checkout: tuple[Path, str, str],
) -> None:
    folder, first_head, second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", second_head, 0)
    assert _reason(_bash_in(folder, "gh pr create --repo acme/tools -dHsecond")) is None
    assert f"no clean review for head {first_head}" in _first_try_reason(
        _bash_in(folder, "gh pr create --repo acme/tools -dHfeature")
    )
    assert f"no clean review for head {first_head}" in _first_try_reason(
        _bash_in(folder, "gh pr create --repo acme/tools -dHfeature --head second")
    )
    assert f"no clean review for head {first_head}" in _first_try_reason(
        _bash_in(folder, "gh pr create --repo acme/tools --head second -dH feature")
    )


@pytest.fixture
def reviewed_sibling(two_branch_checkout: tuple[Path, str, str]) -> tuple[Path, str]:
    folder, first_head, second_head = two_branch_checkout
    _git(folder, "worktree", "add", "--quiet", str(folder.parent / "sibling"), "feature")
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    return folder, second_head


@pytest.mark.parametrize(
    "command",
    [
        "(cd ../sibling && gh pr create --fill) ; gh pr create --fill",
        "pushd ../sibling && gh pr create --fill && popd && gh pr create --fill",
    ],
)
def test_should_read_the_create_after_a_subshell_or_popd_in_the_starting_folder(
    reviewed_sibling: tuple[Path, str], command: str
) -> None:
    folder, second_head = reviewed_sibling
    assert _reason(_bash_in(folder, "cd ../sibling && gh pr create --fill")) is None
    assert f"no clean review for head {second_head}" in _deny_reason(_bash_in(folder, command))


def test_should_deny_a_create_after_a_folder_change_it_cannot_follow(
    reviewed_sibling: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, _second_head = reviewed_sibling
    monkeypatch.chdir(folder)
    assert _reason(_bash_in(folder, "gh pr create --repo acme/tools --head feature --fill")) is None
    command = 'cd "$SIBLING" && gh pr create --repo acme/tools --head feature --fill'
    assert _reason(_bash_in(folder, command)) == UNKNOWN_OPEN_TARGET_REASON


def test_should_read_no_create_in_a_heredoc_body(
    two_branch_checkout: tuple[Path, str, str],
) -> None:
    folder, first_head, _second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    command = "gh pr create --head feature --body-file - <<'EOF'\ngh pr create --head second\nEOF"
    assert _reason(_bash_in(folder, command)) is None


def test_should_read_the_repository_of_a_create_whose_label_quotes_a_create(
    two_branch_checkout: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, _first_head, second_head = two_branch_checkout
    monkeypatch.setenv("CLAUDE_MERGE_REVIEW_EXEMPT_REPOSITORIES", "acme/tools")
    assert _reason(_bash_in(folder, "gh pr create --head second")) is None
    command = 'gh pr create --head second --label "see gh pr create" --repo acme/other'
    assert f"no clean review for head {second_head}" in _deny_reason(_bash_in(folder, command))


def test_should_read_the_repository_gh_repo_names(
    two_branch_checkout: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, _first_head, second_head = two_branch_checkout
    monkeypatch.setenv("CLAUDE_MERGE_REVIEW_EXEMPT_REPOSITORIES", "acme/tools")
    command = "GH_REPO=acme/other gh pr create --head second"
    assert f"no clean review for head {second_head}" in _deny_reason(_bash_in(folder, command))


@pytest.mark.parametrize(
    "command",
    [
        "GH_REPO=acme/other gh pr create --head feature",
        "GH_REPO=acme/other env -u GH_REPO gh pr create --head feature",
        "GH_REPO=acme/other env -i gh pr create --head feature",
    ],
)
def test_should_ask_for_an_origin_review_of_a_first_create_behind_a_gh_repo_prefix(
    branch_checkout: tuple[Path, str], command: str
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.main(["acme/other", "open", head, "0"], io.StringIO())
    assert f"acme/tools has no clean review for head {head}" in _deny_reason(
        _bash_in(folder, command)
    )


ALL_LATER_PREFIXED_CREATES = [
    'gh pr create --head feature --label "see gh pr create" --repo acme/other ; '
    "GH_REPO=acme/other env -u GH_REPO gh pr create --head feature",
    *(
        f"gh pr create --head feature --repo acme/other {separator} "
        f"GH_REPO=acme/other {wrapper} gh pr create --head feature"
        for separator in (";", "&&")
        for wrapper in (
            "env -u GH_REPO",
            "env -i",
            "sudo",
            "env --unset=GH_REPO",
            "env -uGH_REPO",
            "env -",
            "env --ignore-environment",
            "sudo --preserve-env",
            "nohup env -u GH_REPO",
            "nice env -u GH_REPO",
            "nice -n 5 env -u GH_REPO",
            "stdbuf -o0 env -u GH_REPO",
            "time env -u GH_REPO",
            "setsid env -u GH_REPO",
            "env nice env -u GH_REPO",
            "nohup nice env -i env -u GH_REPO",
            "nice -n 5 env -u GH_REPO stdbuf -o0",
            "time nohup env --unset GH_REPO nice",
            "nohup timeout -s KILL 60",
        )
    ),
    "echo 'gh pr create --head feature --label \"see gh pr create\" --repo acme/other' ; "
    "GH_REPO=acme/other env -u GH_REPO gh pr create --head feature",
    "gh pr create --head feature --repo acme/other ; GH_REPO=acme/other gh pr create --head feature",
    "gh pr create --head feature --repo acme/other ; env GH_REPO=acme/other gh pr create --head feature",
    "gh pr create --head feature --repo acme/other ; "
    "env -u GH_REPO GH_REPO=acme/other gh pr create --head feature",
    "gh pr create --head feature --repo acme/other ; "
    "GH_REPO=acme/other env -u GH_REPO python3 pull_request.py create --head feature",
]


@pytest.mark.parametrize("command", ALL_LATER_PREFIXED_CREATES)
def test_should_ask_for_an_origin_review_of_any_create_behind_a_gh_repo_prefix_with_the_prefix_repository_exempt(
    branch_checkout: tuple[Path, str], monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    folder, head = branch_checkout
    monkeypatch.setenv("CLAUDE_MERGE_REVIEW_EXEMPT_REPOSITORIES", "acme/other")
    assert f"acme/tools has no clean review for head {head}" in _deny_reason(
        _bash_in(folder, command)
    )


@pytest.mark.parametrize("command", ALL_LATER_PREFIXED_CREATES)
def test_should_ask_for_an_origin_review_of_any_create_behind_a_gh_repo_prefix_with_the_prefix_repository_reviewed(
    branch_checkout: tuple[Path, str], command: str
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.main(["acme/other", "open", head, "0"], io.StringIO())
    assert f"acme/tools has no clean review for head {head}" in _deny_reason(
        _bash_in(folder, command)
    )


ALL_ORIGIN_CREATES_BESIDE_AN_OTHER_REPOSITORY = [
    "GH_REPO=acme/other sudo gh pr create --head feature",
    "gh pr create --head feature --repo acme/other ; gh pr create --head feature --repo acme/tools",
    "gh pr create --head feature --repo acme/other && gh pr create --head feature",
    "gh pr create --head feature --repo acme/other ; gh pr create --head feature",
    "gh pr create --head feature --repo acme/other ; nohup env -u FOO gh pr create --head feature",
    "gh pr create --head feature --repo acme/other ; "
    "nice -n 5 env -u FOO stdbuf -o0 gh pr create --head feature",
]


@pytest.mark.parametrize("command", ALL_ORIGIN_CREATES_BESIDE_AN_OTHER_REPOSITORY)
def test_should_ask_for_an_origin_review_beside_an_exempt_other_repository(
    branch_checkout: tuple[Path, str], monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    folder, head = branch_checkout
    monkeypatch.setenv("CLAUDE_MERGE_REVIEW_EXEMPT_REPOSITORIES", "acme/other")
    assert f"acme/tools has no clean review for head {head}" in _deny_reason(
        _bash_in(folder, command)
    )


@pytest.mark.parametrize("command", ALL_ORIGIN_CREATES_BESIDE_AN_OTHER_REPOSITORY)
def test_should_ask_for_an_origin_review_beside_a_reviewed_other_repository(
    branch_checkout: tuple[Path, str], command: str
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.main(["acme/other", "open", head, "0"], io.StringIO())
    assert f"acme/tools has no clean review for head {head}" in _deny_reason(
        _bash_in(folder, command)
    )


def test_should_tell_a_create_behind_a_gh_repo_prefix_to_name_its_repository_with_the_repo_flag(
    branch_checkout: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, _head = branch_checkout
    monkeypatch.setenv("CLAUDE_MERGE_REVIEW_EXEMPT_REPOSITORIES", "acme/other")
    reason = _deny_reason(
        _bash_in(folder, "GH_REPO=acme/other env -u GH_REPO gh pr create --head feature")
    )
    assert "GH_REPO=" in reason
    assert "--repo owner/name" in reason


@pytest.mark.parametrize(
    "command",
    [
        "GH_REPO=nonsense gh pr create --head feature",
        "gh pr create --head feature --repo acme/other ; "
        "GH_REPO=nonsense env -u GH_REPO gh pr create --head feature",
    ],
)
def test_should_tell_a_create_behind_an_unreadable_gh_repo_prefix_to_name_its_repository_with_the_repo_flag(
    branch_checkout: tuple[Path, str], monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    folder, head = branch_checkout
    monkeypatch.setenv("CLAUDE_MERGE_REVIEW_EXEMPT_REPOSITORIES", "acme/other")
    reason = _deny_reason(_bash_in(folder, command))
    assert f"acme/tools has no clean review for head {head}" in reason
    assert "--repo owner/name" in reason


def test_should_allow_a_create_that_names_an_exempt_repository_with_its_own_repo_flag(
    branch_checkout: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, _head = branch_checkout
    monkeypatch.setenv("CLAUDE_MERGE_REVIEW_EXEMPT_REPOSITORIES", "acme/other")
    assert _reason(_bash_in(folder, "gh pr create --head feature --repo acme/other")) is None


def _failing_git_on_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bin_folder = tmp_path / "fake-bin"
    bin_folder.mkdir()
    fake_git = bin_folder / "git"
    fake_git.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    fake_git.chmod(0o755)
    (bin_folder / "git.cmd").write_text("@exit /b 1\r\n", encoding="utf-8", newline="\n")
    monkeypatch.setenv("PATH", f"{bin_folder}{os.pathsep}{os.environ['PATH']}")


def _git_on_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, python_body: str) -> None:
    bin_folder = tmp_path / "fake-bin"
    bin_folder.mkdir()
    fake_git_script = bin_folder / "fake_git.py"
    fake_git_script.write_text(python_body + "\n", encoding="utf-8")
    fake_git = bin_folder / "git"
    fake_git.write_text(
        f'#!/bin/sh\nexec "{sys.executable}" -S "{fake_git_script}" "$@"\n', encoding="utf-8"
    )
    fake_git.chmod(0o755)
    (bin_folder / "git.cmd").write_text(
        f'@"{sys.executable}" -S "{fake_git_script}" %*\r\n', encoding="utf-8", newline="\n"
    )
    monkeypatch.setenv("PATH", f"{bin_folder}{os.pathsep}{os.environ['PATH']}")


def test_should_say_a_second_run_may_pass_when_a_git_read_hits_its_own_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _git_on_path(tmp_path, monkeypatch, "import time\ntime.sleep(30)")
    monkeypatch.setattr(open_request, "GIT_TIMEOUT_SECONDS", 0.3)
    payload = _bash_in(tmp_path, "gh pr create --repo acme/tools --head feature --fill")
    assert _reason(payload) == UNKNOWN_OPEN_TARGET_REASON + READS_RAN_OUT_SENTENCE


def test_should_not_say_a_second_run_may_pass_when_git_fails_fast(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _failing_git_on_path(tmp_path, monkeypatch)
    monkeypatch.setattr(open_request, "GIT_TIMEOUT_SECONDS", 3.0)
    payload = _bash_in(tmp_path, "gh pr create --repo acme/tools --head feature --fill")
    assert _reason(payload) == UNKNOWN_OPEN_TARGET_REASON


def test_should_say_a_second_run_may_pass_when_the_tool_head_lookup_hits_its_own_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _git_on_path(
        tmp_path,
        monkeypatch,
        "import sys, time\nif sys.argv[1:2] == ['ls-remote']:\n    time.sleep(30)\nsys.exit(1)",
    )
    monkeypatch.setattr(open_request, "REMOTE_LOOKUP_TIMEOUT_SECONDS", 0.3)
    reason = _reason(_create_tool(tmp_path))
    assert reason is not None
    assert reason.endswith(READS_RAN_OUT_SENTENCE)


def _is_running(process_id: int) -> bool:
    if sys.platform == "win32":
        tasklist = subprocess.run(
            ["tasklist", "/FI", f"PID eq {process_id}", "/NH"], capture_output=True, text=True, check=False
        )
        return str(process_id) in tasklist.stdout
    try:
        os.kill(process_id, 0)
    except ProcessLookupError:
        return False
    status_file = Path(f"/proc/{process_id}/stat")
    if not status_file.exists():
        return True
    return status_file.read_text(encoding="utf-8").rsplit(")", 1)[1].split()[0] != "Z"


def test_should_leave_no_process_behind_when_the_tool_head_lookup_times_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    process_id_file, part_file = tmp_path / "grandchild.pid", tmp_path / "grandchild.pid.part"
    _git_on_path(
        tmp_path,
        monkeypatch,
        "import os, subprocess, sys, time\n"
        "if sys.argv[1:2] == ['ls-remote']:\n"
        "    grandchild = subprocess.Popen([sys.executable, '-S', '-c', 'import time; time.sleep(30)'], "
        "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        f"    open({str(part_file)!r}, 'w', encoding='ascii').write(str(grandchild.pid))\n"
        f"    os.replace({str(part_file)!r}, {str(process_id_file)!r})\n"
        "    time.sleep(30)\n"
        "sys.exit(1)",
    )
    monkeypatch.setattr(open_request, "REMOTE_LOOKUP_TIMEOUT_SECONDS", 1.5)
    reason = _reason(_create_tool(tmp_path))
    assert reason is not None
    assert reason.endswith(READS_RAN_OUT_SENTENCE)
    assert not _is_running(int(process_id_file.read_text(encoding="utf-8")))


def test_should_not_say_a_second_run_may_pass_when_the_tool_head_lookup_fails_fast(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _failing_git_on_path(tmp_path, monkeypatch)
    monkeypatch.setattr(open_request, "REMOTE_LOOKUP_TIMEOUT_SECONDS", 3.0)
    reason = _reason(_create_tool(tmp_path))
    assert reason is not None
    assert READS_RAN_OUT_SENTENCE not in reason


@pytest.mark.parametrize(
    "command",
    [
        "cat <<'BODY' | bash\ngh pr create --head second\nBODY",
        "cat > x.sh <<'BODY'\ngh pr create --head second\nBODY\nbash x.sh",
        ". /dev/stdin <<'BODY'\ngh pr create --head second\nBODY",
        "eval \"$(cat <<'BODY'\ngh pr create --head second\nBODY\n)\"",
        "echo gh pr create --head second | bash; x=`gh pr create --head feature`",
        "echo gh pr create --head second | bash; bash -c 'gh pr create --head feature'",
        "echo gh pr create --head second | bash; eval 'gh pr create --head feature'",
    ],
)
def test_should_deny_an_unreviewed_first_create_a_shell_reads_from_its_input(
    two_branch_checkout: tuple[Path, str, str], command: str
) -> None:
    folder, first_head, second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    assert _reason(_bash_in(folder, "gh pr create --head feature")) is None
    reason = _deny_reason(_bash_in(folder, command))
    assert f"no clean review for head {second_head}" in reason or "run the create on its own" in reason


def test_should_not_read_a_create_in_the_sibling_a_piped_brace_group_moves_to(
    reviewed_sibling: tuple[Path, str],
) -> None:
    folder, _second_head = reviewed_sibling
    assert _reason(_bash_in(folder, "cd ../sibling; gh pr create --fill")) is None
    assert _reason(_bash_in(folder, "{ cd ../sibling; } | true; gh pr create --fill")) is not None


@pytest.mark.parametrize(
    "command",
    [
        "gh pr create -Hsecond",
        "gh pr create --head feature --head second",
        "gh pr create --head=feature -H second",
    ],
)
def test_should_deny_a_create_when_any_head_it_names_is_unreviewed(
    two_branch_checkout: tuple[Path, str, str], command: str
) -> None:
    folder, first_head, second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    assert f"no clean review for head {second_head}" in _deny_reason(_bash_in(folder, command))


@pytest.mark.parametrize(
    "command",
    [
        "gh pr create --head feature",
        "gh pr create --head feature && gh pr create --head=feature --fill",
    ],
)
def test_should_open_reviewed_single_and_chained_creates(
    two_branch_checkout: tuple[Path, str, str], command: str
) -> None:
    folder, first_head, _second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    assert _reason(_bash_in(folder, command)) is None
    assert _reason(_create_tool(folder)) is None


def test_should_deny_a_tool_merge_whose_number_overflows() -> None:
    payload = _merge_tool(CLEAN_HEAD)
    payload["tool_input"]["pullNumber"] = float("1e999")
    assert "OverflowError" in _deny_reason(payload)


def _raise_value_error(_all_payload_fields: dict[str, object]) -> None:
    raise ValueError("parse broke")


@pytest.mark.parametrize(
    "payload",
    [
        _bash("gh pr create --fill"),
        _bash("python3 scripts/pull_request.py create"),
        _bash("gh pr merge 12"),
        _bash("gh api -X PUT repos/acme/tools/pulls/12/merge"),
        _bash("gh pr new --fill"),
        _bash("gh -R o/r pr create --fill"),
        _bash("gh --repo o/r pr merge 5"),
        _bash("cd sub && gh.exe pr create --fill"),
        _bash("env GH_REPO=o/r gh pr merge 5"),
        _bash("python3 scripts/pull_request.py  create --fill"),
        {"tool_name": "mcp__github__create_pull_request", "tool_input": {}},
        {"tool_name": "mcp__github__enable_pr_auto_merge", "tool_input": {}},
    ],
)
def test_should_deny_an_open_or_merge_whose_payload_read_raises(
    monkeypatch: pytest.MonkeyPatch, payload: dict[str, object]
) -> None:
    monkeypatch.setattr(gate, "open_calls_from", _raise_value_error)
    all_escaped_errors: list[ValueError] = []
    try:
        reason = _reason(payload)
    except ValueError as error:
        all_escaped_errors.append(error)
        reason = None
    assert all_escaped_errors == []
    assert reason is not None and "ValueError" in reason


@pytest.mark.parametrize("command", ["git status", "ls -la", "git log --oneline", "echo new"])
def test_should_pass_a_payload_read_fault_on_other_commands_to_the_shared_helper(
    monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    monkeypatch.setattr(gate, "open_calls_from", _raise_value_error)
    with pytest.raises(ValueError):
        gate.decision_for(_bash(command))


ALL_ESCAPED_QUOTE_VALUES = [
    'gh pr create --head feature --body "say \\"x\\" ; gh pr create --head second"',
    'gh pr create --head feature --label "say \\"x\\" gh pr create --head second"',
    'gh pr create --head feature --body "see \\"x\\" --head second"',
    "gh pr create --head feature --body 'say \\\"x\\\" ; gh pr create --head second'",
]


@pytest.mark.parametrize("command", ALL_ESCAPED_QUOTE_VALUES)
def test_should_read_no_create_or_head_inside_a_quoted_value_with_an_escaped_quote(
    two_branch_checkout: tuple[Path, str, str], command: str
) -> None:
    folder, first_head, _second_head = two_branch_checkout
    assert f"no clean review for head {first_head}" in _deny_reason(_bash_in(folder, command))
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    assert _reason(_bash_in(folder, command)) is None


def test_should_read_a_create_after_a_value_an_escaped_quote_does_not_close(
    two_branch_checkout: tuple[Path, str, str],
) -> None:
    folder, first_head, second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    command = 'gh pr create --head feature --body "a \\" b" ; gh pr create --head second'
    assert f"no clean review for head {second_head}" in _deny_reason(_bash_in(folder, command))


def test_should_check_the_checkout_head_too_when_a_create_joins_its_head_to_dash_h(
    two_branch_checkout: tuple[Path, str, str],
) -> None:
    folder, first_head, second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    assert _reason(_bash_in(folder, "gh pr create --head feature")) is None
    assert f"no clean review for head {second_head}" in _deny_reason(
        _bash_in(folder, "gh pr create -Hfeature")
    )


ALL_LATER_CREATES_BASH_RUNS = [
    "gh pr create --head feature --body $'it\\'s' ; gh pr create --head second",
    "gh pr create --head feature --body $'it\\'s' && gh pr create --head second",
    "gh pr create --head feature --body $'it\\'s' | gh pr create --head second",
    "gh pr create --head feature --body $'it\\'s' & gh pr create --head second",
    "gh pr create --head feature --body $'\\'' ; gh pr create --head second",
    'gh pr create --head feature && bash -c "true\ngh pr create --head second"',
    "gh pr create --head feature && sh -c 'true\ngh pr create --head second'",
    'gh pr create --head feature && eval "true\ngh pr create --head second"',
    "gh pr create --head feature ; eval 'ls\nenv gh pr create -Hsecond --repo acme/tools'",
    'gh pr create --head feature ; bash -c "if true; then X=1\n\n'
    'gh pr create --head feature --head second; fi"',
    "gh pr create --head feature --body \"$(echo '\"')\" ; gh pr create --head second",
    "gh pr create --head feature ; bash -c -- 'gh pr create --head second'",
    "gh pr create --head feature ; eval 'gh pr create --head second --body \"a b\"'",
    "gh pr create --head feature ; eval \"gh pr create --head second --body 'a b'\"",
    "gh pr create --head feature ; case x in x) eval 'gh pr create --head second';; esac",
    "gh pr create --head feature ; case x in (x) bash -c 'gh pr create --head second';; esac",
    "gh pr create --head feature ; (gh pr create --head second) > log",
    "gh pr create --head feature ; (bash -c 'gh pr create --head second') 2>&1 | tee log",
    "gh pr create --head feature ; case x in x) (gh pr create --head second) > log;; esac",
]


@pytest.mark.parametrize("command", ALL_LATER_CREATES_BASH_RUNS)
def test_should_deny_a_later_create_bash_runs_on_an_unreviewed_head(
    two_branch_checkout: tuple[Path, str, str], command: str
) -> None:
    folder, first_head, second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    reason = _deny_reason(_bash_in(folder, command))
    assert f"no clean review for head {second_head}" in reason or "run the create on its own" in reason


def test_should_check_a_create_after_a_line_break_in_bash_c_in_the_folder_before_it(
    two_branch_checkout: tuple[Path, str, str],
) -> None:
    folder, first_head, second_head = two_branch_checkout
    _git(folder, "checkout", "--quiet", "feature")
    _git(folder, "worktree", "add", "--quiet", str(folder.parent / "usub"), "second")
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    command = 'gh pr create ; cd ../usub && bash -c "true\ngh pr create"'
    assert f"no clean review for head {second_head}" in _deny_reason(_bash_in(folder, command))


def test_should_allow_a_later_create_inside_a_quoted_value_after_a_line_break(
    two_branch_checkout: tuple[Path, str, str],
) -> None:
    folder, first_head, _second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    command = 'gh pr create --head feature --body "a\ngh pr create --head second"'
    assert _reason(_bash_in(folder, command)) is None


def test_should_allow_a_reviewed_create_in_a_substitution_whose_body_holds_a_line_break(
    branch_checkout: tuple[Path, str],
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    command = "x=$(gh pr create --head feature --body 'a\nb'\nls '')"
    assert _reason(_bash_in(folder, command)) is None


def test_should_read_the_reviewed_create_after_an_eval_script_bash_cannot_parse(
    branch_checkout: tuple[Path, str],
) -> None:
    folder, head = branch_checkout
    merge_review_receipt.record_open_review("acme/tools", head, 0)
    command = "bash -c \"eval 'gh pr create --title 'a b' --body \"x; gh pr create --head feature --body \"y\""
    assert f"acme/tools has a clean review for head {head}" in _deny_reason(_bash_in(folder, command))


def test_should_allow_a_reviewed_create_a_wrapped_script_runs_before_another_line(
    two_branch_checkout: tuple[Path, str, str],
) -> None:
    folder, first_head, _second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    command = "gh pr create --head feature && bash -c 'gh pr create --head feature\nls'"
    assert _reason(_bash_in(folder, command)) is None


def test_should_allow_a_body_a_heredoc_substitution_writes_with_quotes_inside(
    two_branch_checkout: tuple[Path, str, str],
) -> None:
    folder, first_head, _second_head = two_branch_checkout
    merge_review_receipt.record_open_review("acme/tools", first_head, 0)
    command = (
        "gh pr create --head feature --body \"$(cat <<'BODY'\n"
        'see "q" ; gh pr create --head second\nBODY\n)"'
    )
    assert _reason(_bash_in(folder, command)) is None


RULINGS_LINK = "https://github.com/acme/tools/pull/12#issuecomment-9"


@pytest.fixture
def rounds(
    branch_checkout: tuple[Path, str],
    github_repository: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> list[str]:
    folder, first_head = branch_checkout
    _git(folder, "fetch", "--quiet", "origin")
    all_heads = [first_head]
    for each_round in range(2, 6):
        (folder / "feature.txt").write_text(f"feature work {each_round}\n", encoding="utf-8")
        _git(folder, "add", "feature.txt")
        all_heads.append(_commit_and_push(folder, github_repository, f"round {each_round}"))
    all_answers: dict[str, object] = {
        "repos/acme/tools/issues/40": {
            "html_url": FOLLOW_UP_LINK,
            "state": "open",
            "pull_request": {"merged_at": None},
            "body": "Follow-up to #12",
        },
        "repos/acme/tools/issues/41": {"html_url": "https://github.com/acme/tools/issues/41"},
        "repos/acme/tools/issues/comments/9": {
            "html_url": "https://github.com/acme/tools/pull/12#issuecomment-9",
            "body": f"<!-- codex-pr-review-late-notes:v1 -->\nThe notes need no reply.\n\nReviewed commit: {all_heads[3]}",
        },
    }
    all_answers["repos/acme/tools/pulls/12/commits?per_page=100&page=1"] = [
        {"sha": each_head} for each_head in all_heads
    ]
    monkeypatch.setattr(
        merge_review_receipt, "_github_answer", lambda api_path, *_all_limits: all_answers.get(api_path)
    )
    return all_heads


def _record(target: str, head: str, findings: int, *all_options: str) -> str:
    verdict_stream = io.StringIO()
    merge_review_receipt.main(["acme/tools", target, head, str(findings), *all_options], verdict_stream)
    return verdict_stream.getvalue()


def _filing(all_heads: list[str], target: str = "12") -> tuple[str, ...]:
    all_names = ("--rounds", ",".join(all_heads))
    return all_names if target == "open" else ("--filed", FOLLOW_UP_LINK, *all_names)


def test_should_open_and_merge_a_fifth_round_head_whose_finding_goes_to_a_follow_up(
    rounds: list[str], branch_checkout: tuple[Path, str]
) -> None:
    folder, _head = branch_checkout
    head = rounds[4]
    _record("open", head, 1)
    assert "follow-up pull request" in _deny_reason(_create_tool(folder))
    for each_head in rounds[:3]:
        _record("open", each_head, 1)

    all_filing = ("--filed", FOLLOW_UP_LINK, "--rounds", ",".join(rounds[:3]))
    assert _record("open", head, 1, *all_filing[2:]).startswith("DEFERRED")
    assert _reason(_create_tool(folder)) is None
    assert _record("12", head, 1, *all_filing).startswith("FILED")
    assert _reason(_merge_tool(head)) is None


@pytest.mark.parametrize("target", ["open", "12"])
def test_should_refuse_a_fifth_round_until_the_fourth_is_filed(target: str, rounds: list[str]) -> None:
    for each_head in rounds[:4]:
        _record(target, each_head, 2)
    with pytest.raises(SystemExit):
        _record(target, rounds[4], 0)
    if target == "open":
        _record("open", rounds[3], 2, "--rounds", ",".join(rounds[:3]))
        with pytest.raises(SystemExit):
            _record("open", rounds[4], 0)
        return
    _record("12", rounds[3], 2, "--filed", FOLLOW_UP_LINK)
    assert _record("12", rounds[4], 0).startswith("CLEAN")


@pytest.mark.parametrize("target", ["open", "12"])
def test_should_take_a_fifth_round_after_a_security_finding_and_never_file_one(
    target: str, rounds: list[str]
) -> None:
    for each_head in rounds[:3]:
        _record(target, each_head, 2)
    with pytest.raises(SystemExit):
        _record(target, rounds[3], 2, "--security", "1", "--filed", FOLLOW_UP_LINK)
    assert "--filed" not in _record(target, rounds[3], 2, "--security", "1")
    for all_options in ([], ["--filed", FOLLOW_UP_LINK]):
        with pytest.raises(SystemExit):
            _record(target, rounds[3], 2, *all_options)
    for each_name in (rounds[3], rounds[3][:7]):
        with pytest.raises(SystemExit):
            _record("12", each_name, 2, "--filed", FOLLOW_UP_LINK)
    assert _record(target, rounds[4], 0).startswith("CLEAN")


def test_should_review_a_rewritten_branch_as_a_new_one(
    rounds: list[str], branch_checkout: tuple[Path, str]
) -> None:
    folder, _head = branch_checkout
    for each_head in rounds[:4]:
        _record("open", each_head, 1)
    _git(folder, "reset", "--quiet", "--hard", rounds[0])
    _git(folder, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "--quiet", "--amend", "-m", "x")
    assert _record("open", _git(folder, "rev-parse", "HEAD"), 0).startswith("CLEAN")


@pytest.mark.parametrize("target", ["open", "12"])
@pytest.mark.parametrize("is_named", [True, False])
def test_should_not_file_a_first_round_of_new_work_on_the_strength_of_older_work(
    target: str,
    is_named: bool,
    rounds: list[str],
    branch_checkout: tuple[Path, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder, _head = branch_checkout
    for each_head in rounds[:3]:
        _record("open", each_head, 1)
    head = rounds[4]
    all_filing: tuple[str, ...] = ("--filed", FOLLOW_UP_LINK)
    if is_named:
        _git(folder, "checkout", "--quiet", "-B", "feature", "main")
        (folder / "own.txt").write_text("own\n", encoding="utf-8")
        _git(folder, "add", "own.txt")
        _git(folder, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "--quiet", "-m", "own")
        head = _git(folder, "rev-parse", "HEAD")
        all_filing = _filing(rounds[:3], target)
    with pytest.raises(SystemExit):
        _record(target, head, 5, *all_filing)
    unnamed_reason = "cannot take --filed" if target == "open" else "pass 1"
    assert ("--rounds takes full commits" if is_named else unnamed_reason) in capsys.readouterr().err


@pytest.mark.parametrize("target", ["open", "12"])
def test_should_take_only_three_distinct_recorded_earlier_commits_as_rounds(
    target: str, rounds: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    for each_head in (*rounds[:2], rounds[4]):
        _record("open", each_head, 1, "--security", "1")
    for each_third in (rounds[2], rounds[4], rounds[0][:7], "f" * 40):
        with pytest.raises(SystemExit):
            _record(target, rounds[3], 1, *_filing([rounds[0], rounds[1], each_third], target))
        assert "--rounds takes full commits" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        _record(target, rounds[3], 1, *_filing([rounds[0], rounds[1], rounds[1]], target))
    assert "pass 3" in capsys.readouterr().err


@pytest.mark.parametrize("target", ["open", "12"])
@pytest.mark.parametrize("other_work", ["branch", "owner"])
def test_should_not_take_rounds_of_another_branch_or_owner(
    target: str,
    other_work: str,
    rounds: list[str],
    branch_checkout: tuple[Path, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder, _head = branch_checkout
    slug = "other/tools" if other_work == "owner" else "acme/tools"
    for each_head in rounds[:3]:
        merge_review_receipt.main([slug, "open", each_head, "1"], io.StringIO())
    if other_work == "branch":
        _git(folder, "checkout", "--quiet", "-b", "child")
    with pytest.raises(SystemExit):
        _record(target, rounds[4], 1, *_filing(rounds[:3], target))
    assert "--rounds takes full commits" in capsys.readouterr().err


def test_should_stop_numbered_rounds_that_follow_three_open_rounds(
    rounds: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    for each_head in rounds[:3]:
        _record("open", each_head, 1)
    _record("12", rounds[3], 1)
    with pytest.raises(SystemExit):
        _record("12", rounds[4], 1)
    assert "used up" in capsys.readouterr().err
    assert _record(
        "12", rounds[3], 1, "--filed", FOLLOW_UP_LINK, "--rounds", ",".join(rounds[:3])
    ).startswith("FILED")


def test_should_take_the_last_round_from_history_when_it_was_recorded_first(rounds: list[str]) -> None:
    _record("open", rounds[3], 0)
    for each_head in rounds[:3]:
        _record("open", each_head, 1)
    assert _record("open", rounds[4], 0).startswith("CLEAN")


def test_should_leave_a_preset_repository_uncapped(
    rounds: list[str], branch_checkout: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(receipts, "ALL_PRESET_REPOSITORY_DIGESTS", {receipts.name_digest("acme/tools")})
    assert "follow-up pull request" not in _deny_reason(_create_tool(branch_checkout[0]))
    assert "follow-up pull request" not in _deny_reason(_merge_tool(rounds[4]))
    for each_target in ("open", "12"):
        for each_head in rounds:
            assert "follow-up pull request" not in _record(each_target, each_head, 1)
        with pytest.raises(SystemExit):
            _record(
                each_target, rounds[4], 1, "--filed", FOLLOW_UP_LINK, "--rounds", ",".join(rounds[:3])
            )


def test_should_refuse_a_numbered_round_past_four_open_rounds(
    rounds: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    for each_head in rounds[:4]:
        _record("open", each_head, 1)
    with pytest.raises(SystemExit):
        _record("12", rounds[4], 0)
    assert "used up" in capsys.readouterr().err


@pytest.mark.parametrize(("target", "rulings"), [("open", "feature.txt:1"), ("12", RULINGS_LINK)])
def test_should_take_a_fifth_round_after_a_fourth_ruled_out_in_full(
    target: str, rulings: str, rounds: list[str]
) -> None:
    for each_head in rounds[:3]:
        _record(target, each_head, 1)
    assert _record(target, rounds[3], 1, "--ruled-out", "1", "--rulings", rulings).startswith("CLEAN")
    assert _record(target, rounds[4], 0).startswith("CLEAN")


def test_should_clear_a_security_finding_only_with_a_new_ruling(rounds: list[str]) -> None:
    all_rulings = ("--rulings", RULINGS_LINK)
    _record("12", rounds[0], 3, "--security", "1", "--ruled-out", "1", *all_rulings)
    with pytest.raises(SystemExit):
        _record("12", rounds[0], 3, "--ruled-out", "1", *all_rulings)
    assert _record("12", rounds[0], 3, "--ruled-out", "3", *all_rulings).startswith("CLEAN")


def test_should_refuse_more_security_findings_than_findings(rounds: list[str]) -> None:
    with pytest.raises(SystemExit):
        _record("12", rounds[0], 2, "--security", "3")


def test_should_count_open_rounds_for_a_numbered_head_github_does_not_list_yet(
    rounds: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for each_head in rounds[:4]:
        _record("open", each_head, 1)
    monkeypatch.setattr(merge_review_receipt, "_commits_before_head", lambda *_all_arguments: None)
    with pytest.raises(SystemExit):
        _record("12", rounds[4], 0)
    assert "used up" in capsys.readouterr().err


def test_should_hold_a_security_finding_after_the_repository_changes_owner(rounds: list[str]) -> None:
    merge_review_receipt.main(["old/tools", "open", rounds[4], "1", "--security", "1"], io.StringIO())
    with pytest.raises(SystemExit):
        _record("12", rounds[4], 0)


def test_should_not_file_over_a_security_finding_that_landed_during_the_record(
    rounds: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for each_head in rounds[:3]:
        _record("12", each_head, 1)

    def record_security_meanwhile(*_all_arguments: str) -> bool:
        _record("12", rounds[3], 1, "--security", "1")
        return True

    monkeypatch.setattr(merge_review_receipt, "_is_served_filing", record_security_meanwhile)
    with pytest.raises(SystemExit):
        _record("12", rounds[3], 1, "--filed", FOLLOW_UP_LINK)
    assert "open security finding" in capsys.readouterr().err


@pytest.mark.parametrize("ruling_target", ["open", "12"])
def test_should_keep_a_security_finding_until_every_finding_is_ruled_out(
    ruling_target: str, rounds: list[str]
) -> None:
    _record(ruling_target, rounds[0], 1, "--security", "1")
    all_rulings = ["feature.txt:9"] if ruling_target == "open" else ["see-thread"]
    with pytest.raises(SystemExit):
        _record(ruling_target, rounds[0], 1, "--ruled-out", "1", "--rulings", *all_rulings)
    with pytest.raises(SystemExit):
        _record("12", rounds[0], 1)


@pytest.mark.parametrize("bad_head", ["", "abc", "*", "../../x", "g" * 40, "a" * 41])
def test_should_refuse_a_numbered_head_that_is_no_commit_name(
    bad_head: str, receipt_folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        _record("12", bad_head, 0)
    assert "7 to 40 hexadecimal" in capsys.readouterr().err
    assert not (receipt_folder / "acme__tools__12.json").exists()


def test_should_ask_for_the_earlier_rounds_when_an_open_fourth_round_leaves_findings(rounds: list[str]) -> None:
    assert "fix them in new commits" in _record("open", rounds[0], 1)
    for each_head in rounds[1:3]:
        _record("open", each_head, 1)
    assert "--rounds <the 3 earlier" in _record("open", rounds[3], 1)
    assert "fix them in new commits" in _record("open", rounds[3], 1, "--security", "1")


@pytest.mark.parametrize("open_count", [1, 2, 3])
def test_should_add_rounds_before_and_after_the_open(
    open_count: int, rounds: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    for each_head in rounds[:open_count]:
        _record("open", each_head, 1)
    for each_head in rounds[open_count:3]:
        assert "--filed" not in _record("12", each_head, 1)
    assert "--filed <follow-up pull request url>" in _record("12", rounds[3], 1)
    with pytest.raises(SystemExit):
        _record("12", rounds[4], 0)
    assert "used up" in capsys.readouterr().err
    assert _record("12", rounds[3], 1, *_filing(rounds[:open_count])).startswith("FILED")


def test_should_not_count_a_round_twice_when_it_has_both_records(
    rounds: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    for each_head in rounds[:2]:
        _record("open", each_head, 1)
        _record("12", each_head, 1)
    with pytest.raises(SystemExit):
        _record("12", rounds[2], 1, *_filing(rounds[:2]))
    assert "pass 3" in capsys.readouterr().err


@pytest.mark.parametrize("open_count", [0, 1, 3])
def test_should_refuse_an_open_round_the_pull_request_has_no_room_for(
    open_count: int, rounds: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    for each_head in rounds[:open_count]:
        _record("open", each_head, 1)
    for each_head in rounds[open_count:4]:
        _record("12", each_head, 1)
    with pytest.raises(SystemExit):
        _record("open", rounds[4], 0)
    assert "used up" in capsys.readouterr().err
    all_filing = _filing(rounds[:open_count]) if open_count else ("--filed", FOLLOW_UP_LINK)
    _record("12", rounds[3], 1, *all_filing)
    assert _record("open", rounds[4], 0).startswith("CLEAN")


def test_should_name_the_fetch_when_the_default_branch_is_missing(
    rounds: list[str], branch_checkout: tuple[Path, str], capsys: pytest.CaptureFixture[str]
) -> None:
    folder, _head = branch_checkout
    for each_head in rounds[:3]:
        _record("open", each_head, 1)
    _git(folder, "update-ref", "-d", "refs/remotes/origin/main")
    with pytest.raises(SystemExit):
        _record("open", rounds[3], 1, *_filing(rounds[:3], "open"))
    assert "git remote set-head origin --auto" in capsys.readouterr().err
    assert "rounds were not counted" in _record("open", rounds[3], 1)


def test_should_not_name_rounds_to_a_preset_repository(
    rounds: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(receipts, "ALL_PRESET_REPOSITORY_DIGESTS", {receipts.name_digest("acme/tools")})
    for each_head in rounds[:3]:
        _record("12", each_head, 1)
    verdict = _record("12", rounds[3], 1)
    assert "--filed <link to that comment>" in verdict
    assert "issue" not in verdict
    with pytest.raises(SystemExit):
        _record("open", rounds[4], 1, "--filed", FOLLOW_UP_LINK)
    assert "--rounds" not in verdict + capsys.readouterr().err.partition("error:")[2]


def test_should_keep_the_branch_of_a_head_the_local_branch_does_not_have_yet(
    rounds: list[str], branch_checkout: tuple[Path, str]
) -> None:
    folder, _head = branch_checkout
    _git(folder, "reset", "--quiet", "--hard", rounds[0])
    _git(folder, "update-ref", "-d", "refs/remotes/origin/feature")
    assert "recorded with no branch" not in _record("open", rounds[1], 1)
    _git(folder, "branch", "--quiet", "-D", "main")
    _git(folder, "checkout", "--quiet", "-b", "main", "refs/remotes/origin/main")
    _git(folder, "branch", "--quiet", "-D", "feature")
    assert "recorded with no branch" in _record("open", rounds[2], 1)


def test_should_say_that_a_clean_pass_on_a_detached_checkout_has_no_branch(
    rounds: list[str], branch_checkout: tuple[Path, str]
) -> None:
    assert "no branch" not in _record("open", rounds[0], 0)
    _git(branch_checkout[0], "checkout", "--quiet", "--detach")
    assert "no branch" in _record("open", rounds[0], 0)


@pytest.mark.parametrize("filing_target", ["12", "13"])
def test_should_hold_a_security_finding_after_another_head_is_recorded(
    filing_target: str,
    rounds: list[str],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(merge_review_receipt, "_is_served_filing", lambda *_all_arguments: True)
    for each_head in rounds[:3]:
        _record("open", each_head, 1)
    _record("12", rounds[3], 1, "--security", "1")
    _record("12", rounds[4], 0)
    with pytest.raises(SystemExit):
        _record(filing_target, rounds[3], 1, *_filing(rounds[:3]))
    assert "open security finding" in capsys.readouterr().err
    _record("12", rounds[3], 1, "--ruled-out", "1", "--rulings", RULINGS_LINK)
    assert _record(filing_target, rounds[3], 1, *_filing(rounds[:3])).startswith("FILED")


@pytest.mark.parametrize("all_last_options", [("0",), ("1", "--security", "1")])
def test_should_judge_the_newest_round_when_open_rounds_follow_numbered_ones(
    all_last_options: tuple[str, ...], rounds: list[str]
) -> None:
    for each_head in rounds[:2]:
        _record("12", each_head, 1)
    _record("open", rounds[2], 1)
    _record("open", rounds[3], int(all_last_options[0]), *all_last_options[1:])
    assert _record("12", rounds[4], 0).startswith("CLEAN")


@pytest.mark.parametrize("used_target", ["open", "12"])
def test_should_give_new_work_on_a_used_up_branch_a_way_on(
    used_target: str, rounds: list[str], branch_checkout: tuple[Path, str], capsys: pytest.CaptureFixture[str]
) -> None:
    for each_head in rounds[:4]:
        _record(used_target, each_head, 1)
    with pytest.raises(SystemExit):
        _record("open", rounds[4], 0)
    assert "new branch name" in capsys.readouterr().err
    _git(branch_checkout[0], "checkout", "--quiet", "-b", "new-work")
    assert _record("open", rounds[4], 0).startswith("CLEAN")


@pytest.mark.parametrize("open_count", [1, 2, 3])
def test_should_refuse_an_open_round_after_split_pre_and_post_open_rounds(
    open_count: int, rounds: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    for each_head in rounds[:open_count]:
        _record("open", each_head, 1)
    for each_head in rounds[open_count:4]:
        _record("12", each_head, 1)
    with pytest.raises(SystemExit):
        _record("open", rounds[4], 0)
    assert "used up" in capsys.readouterr().err


def test_should_not_stamp_a_branch_on_an_unrelated_commit_or_default_branch(
    rounds: list[str], branch_checkout: tuple[Path, str]
) -> None:
    folder, _head = branch_checkout
    _git(folder, "checkout", "--quiet", "-b", "other", "origin/main")
    _git(folder, "commit", "--quiet", "--allow-empty", "-m", "other")
    other_head = _git(folder, "rev-parse", "HEAD")
    _git(folder, "checkout", "--quiet", "feature")
    assert "recorded with no branch" in _record("open", other_head, 1)
    _git(folder, "checkout", "--quiet", "main")
    assert "recorded with no branch" in _record("open", other_head, 1)


def _amended(folder: Path) -> str:
    _git(folder, "commit", "--quiet", "--allow-empty", "--amend", "-m", f"amend of {_git(folder, 'rev-parse', 'HEAD')}")
    return _git(folder, "rev-parse", "HEAD")


@pytest.fixture
def amending_checkout(rounds: list[str], branch_checkout: tuple[Path, str]) -> Path:
    folder, _head = branch_checkout
    _git(folder, "config", "user.name", "t")
    _git(folder, "config", "user.email", "t@example.com")
    _git(folder, "reset", "--quiet", "--hard", rounds[3])
    return folder


def test_should_review_a_security_fix_that_amends_the_last_round(
    rounds: list[str], amending_checkout: Path
) -> None:
    _record("open", rounds[0], 1)
    for each_head in rounds[1:3]:
        _record("12", each_head, 1)
    _record("12", rounds[3], 1, "--security", "1")
    assert _record("12", _amended(amending_checkout), 0).startswith("CLEAN")


@pytest.mark.parametrize("first_findings", [0, 1])
def test_should_hold_the_cap_through_an_amend_on_a_pull_request(
    first_findings: int, rounds: list[str], amending_checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _record("open", rounds[0], first_findings)
    for each_head in rounds[1:4]:
        _record("12", each_head, 1)
    amended_head = _amended(amending_checkout)
    with pytest.raises(SystemExit):
        _record("12", amended_head, 1)
    with pytest.raises(SystemExit):
        _record("open", amended_head, 0)
    assert "used up" in capsys.readouterr().err


@pytest.mark.parametrize("open_count", [0, 1, 2, 3])
def test_should_not_file_an_earlier_head_in_place_of_the_last_round(
    open_count: int, rounds: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    for each_head in rounds[:open_count]:
        _record("open", each_head, 1)
    for each_head in rounds[open_count:4]:
        _record("12", each_head, 1)
    all_names = _filing(rounds[: min(open_count, 2)]) if open_count else ("--filed", FOLLOW_UP_LINK)
    with pytest.raises(SystemExit):
        _record("12", rounds[2], 1, *all_names)
    assert "used up" in capsys.readouterr().err
    all_names = _filing(rounds[:open_count]) if open_count else ("--filed", FOLLOW_UP_LINK)
    assert _record("12", rounds[3], 1, *all_names).startswith("FILED")


@pytest.mark.parametrize("default_name", ["main", "master"])
def test_should_not_stamp_a_branch_with_no_work_of_its_own(
    default_name: str, rounds: list[str], branch_checkout: tuple[Path, str]
) -> None:
    folder, _head = branch_checkout
    _git(folder, "checkout", "--quiet", "-B", "fresh" if default_name == "main" else "master", "main")
    if default_name == "master":
        _git(folder, "branch", "--quiet", "-D", "main")
        _git(folder, "update-ref", "-d", "refs/remotes/origin/main")
    assert "recorded with no branch" in _record("open", rounds[1], 1)


def test_should_name_the_pull_request_when_an_open_fourth_round_must_be_filed(
    rounds: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    for each_head in rounds[:2]:
        _record("12", each_head, 1)
    _record("open", rounds[2], 1)
    verdict = _record("open", rounds[3], 1)
    assert "--filed <follow-up pull request url>" in verdict
    assert "under number 12" in verdict
    with pytest.raises(SystemExit):
        _record("open", rounds[4], 0)
    assert "under number 12" in capsys.readouterr().err
    assert _record("12", rounds[3], 1, *_filing([rounds[2]])).startswith("FILED")
    assert _record("open", rounds[4], 0).startswith("CLEAN")


@pytest.mark.parametrize(
    ("round_three_head", "round_three_args"),
    [(None, (0,)), (None, (1, "--security", "1")), ("a" * 40, (0,))],
)
def test_should_not_mask_an_unfiled_open_round_after_an_amended_numbered_round(
    round_three_head: str | None,
    round_three_args: tuple[object, ...],
    rounds: list[str],
    amending_checkout: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _git(amending_checkout, "reset", "--quiet", "--hard", rounds[2])
    for each_head in rounds[:2]:
        _record("12", each_head, 1)
    _record("12", round_three_head or rounds[2], round_three_args[0], *round_three_args[1:])
    _record("open", _amended(amending_checkout), 1)
    _git(amending_checkout, "commit", "--quiet", "--allow-empty", "-m", "round 5")
    with pytest.raises(SystemExit):
        _record("12", _git(amending_checkout, "rev-parse", "HEAD"), 0)
    assert "used up" in capsys.readouterr().err


def test_should_refuse_an_open_round_after_branchless_numbered_rounds(
    rounds: list[str], amending_checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _git(amending_checkout, "checkout", "--quiet", "--detach")
    for each_head in rounds[:4]:
        _record("12", each_head, 1)
    with pytest.raises(SystemExit):
        _record("open", rounds[4], 0)
    assert "used up" in capsys.readouterr().err
    _git(amending_checkout, "checkout", "--quiet", "feature")
    with pytest.raises(SystemExit):
        _record("open", rounds[4], 0)
    assert "used up" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        _record("open", _amended(amending_checkout), 0)
    assert "used up" in capsys.readouterr().err


def test_should_refuse_an_open_round_when_origin_default_is_missing(
    rounds: list[str], branch_checkout: tuple[Path, str], capsys: pytest.CaptureFixture[str]
) -> None:
    for each_head in rounds[:4]:
        _record("12", each_head, 1)
    _git(branch_checkout[0], "update-ref", "-d", "refs/remotes/origin/main")
    with pytest.raises(SystemExit):
        _record("open", rounds[4], 0)
    assert "used up" in capsys.readouterr().err


def test_should_not_let_a_diverged_clean_open_round_clear_unfiled_numbered_rounds(
    rounds: list[str], amending_checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _git(amending_checkout, "reset", "--quiet", "--hard", rounds[0])
    _record("open", rounds[0], 0)
    _record("12", _amended(amending_checkout), 1)
    for each_index in range(3):
        _git(amending_checkout, "commit", "--quiet", "--allow-empty", "-m", f"alt {each_index}")
        _record("12", _git(amending_checkout, "rev-parse", "HEAD"), 1)
    _git(amending_checkout, "reset", "--quiet", "--hard", rounds[0])
    _git(amending_checkout, "commit", "--quiet", "--allow-empty", "-m", "round 5")
    with pytest.raises(SystemExit):
        _record("12", _git(amending_checkout, "rev-parse", "HEAD"), 0)
    assert "used up" in capsys.readouterr().err


@pytest.mark.parametrize("all_options", [("1", "--security", "1"), ("0",)])
def test_should_fail_closed_when_an_open_round_diverges_from_an_unfiled_numbered_round(
    all_options: tuple[str, ...],
    rounds: list[str],
    amending_checkout: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for each_head in rounds[1:4]:
        _record("12", each_head, 1)
    _record("open", _amended(amending_checkout), int(all_options[0]), *all_options[1:])
    _git(amending_checkout, "commit", "--quiet", "--allow-empty", "-m", "fix")
    with pytest.raises(SystemExit):
        _record("12", _git(amending_checkout, "rev-parse", "HEAD"), 0)
    assert "used up" in capsys.readouterr().err


@pytest.mark.parametrize("held_by", ["child", "main"])
def test_should_not_stamp_the_branch_below_a_stacked_one(held_by: str, amending_checkout: Path) -> None:
    _git(amending_checkout, "checkout", "--quiet", "-B", held_by, *(["main"] if held_by == "main" else []))
    _git(amending_checkout, "commit", "--quiet", "--allow-empty", "-m", "unpushed")
    if held_by == "main":
        _git(amending_checkout, "checkout", "--quiet", "-B", "fresh")
        _git(amending_checkout, "checkout", "--quiet", "--detach")
        _git(amending_checkout, "commit", "--quiet", "--allow-empty", "-m", "above")
    head = _git(amending_checkout, "rev-parse", "HEAD")
    _git(amending_checkout, "checkout", "--quiet", "feature" if held_by == "child" else "fresh")
    assert "recorded with no branch" in _record("open", head, 1)


def test_should_not_file_the_commit_an_amended_fourth_round_replaced(
    rounds: list[str], amending_checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _git(amending_checkout, "reset", "--quiet", "--hard", rounds[2])
    for each_head in rounds[:2]:
        _record("open", each_head, 1)
    _record("12", rounds[2], 1)
    _record("12", _amended(amending_checkout), 1)
    _git(amending_checkout, "reset", "--quiet", "--hard", rounds[2])
    with pytest.raises(SystemExit):
        _record("12", rounds[2], 1, *_filing(rounds[:2]))
    assert "used up" in capsys.readouterr().err


@pytest.mark.parametrize("open_count", [0, 3])
def test_should_not_clear_an_unfiled_fourth_round_with_a_clean_open_round(
    open_count: int, rounds: list[str], amending_checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for each_index, each_head in enumerate(rounds[:4]):
        _record("open" if each_index < open_count else "12", each_head, 0 if each_index == 2 else 1)
    with pytest.raises(SystemExit):
        _record("open", _amended(amending_checkout), 0)
    assert "used up" in capsys.readouterr().err
    if open_count == 3:
        _record("open", rounds[2], 0)
    _git(amending_checkout, "commit", "--quiet", "--allow-empty", "-m", "more")
    with pytest.raises(SystemExit):
        _record("12", _git(amending_checkout, "rev-parse", "HEAD"), 1)
    assert "used up" in capsys.readouterr().err


def test_should_not_stamp_the_branch_below_one_that_only_origin_holds(
    rounds: list[str], amending_checkout: Path
) -> None:
    _git(amending_checkout, "reset", "--quiet", "--hard", rounds[1])
    _git(amending_checkout, "update-ref", "refs/remotes/origin/child", rounds[2])
    _git(amending_checkout, "update-ref", "-d", "refs/remotes/origin/feature")
    assert "recorded with no branch" in _record("open", rounds[2], 1)


@pytest.mark.parametrize("round_four_args", [(0,), (1, "--security", "1")])
def test_should_refuse_round_six_after_a_newer_unfiled_open_round_five(
    round_four_args: tuple[object, ...],
    rounds: list[str],
    branch_checkout: tuple[Path, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder, _head = branch_checkout
    for each_head in rounds[:3]:
        _record("12", each_head, 1)
    _record("12", rounds[3], round_four_args[0], *round_four_args[1:])
    _record("open", rounds[4], 1)
    _git(folder, "commit", "--quiet", "--allow-empty", "-m", "round 6")
    with pytest.raises(SystemExit):
        _record("12", _git(folder, "rev-parse", "HEAD"), 0)
    assert "used up" in capsys.readouterr().err


def test_should_keep_stored_round_cap_across_branch_rename_and_detached_rerecord(
    rounds: list[str], branch_checkout: tuple[Path, str], capsys: pytest.CaptureFixture[str]
) -> None:
    folder, _head = branch_checkout
    for each_head in rounds[:3]:
        _record("open", each_head, 1)
    _record("12", rounds[3], 1)
    _git(folder, "checkout", "--quiet", "--detach")
    _record("12", rounds[3], 1)
    _git(folder, "checkout", "--quiet", "-b", "feature-renamed")
    with pytest.raises(SystemExit):
        _record("12", rounds[4], 0)
    assert "used up" in capsys.readouterr().err


@pytest.mark.parametrize("mode", ["rename", "detach"])
def test_should_advance_stored_round_on_new_head_after_rename_or_detach(
    mode: str, rounds: list[str], branch_checkout: tuple[Path, str], capsys: pytest.CaptureFixture[str]
) -> None:
    folder, _head = branch_checkout
    for each_head in rounds[:2]:
        _record("open", each_head, 1)
    _record("12", rounds[2], 1)
    _git(folder, "checkout", "--quiet", *(["-b", "renamed"] if mode == "rename" else ["--detach"]))
    _record("12", rounds[3], 1)
    with pytest.raises(SystemExit):
        _record("12", rounds[4], 0)
    assert "used up" in capsys.readouterr().err


def test_should_not_let_rerecorded_diverged_open_pass_clear_three_unfiled_pr_rounds(
    rounds: list[str], amending_checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _git(amending_checkout, "reset", "--quiet", "--hard", rounds[0])
    _record("open", rounds[0], 0)
    _record("12", _amended(amending_checkout), 1)
    for each_index in range(2):
        _git(amending_checkout, "commit", "--quiet", "--allow-empty", "-m", f"alt {each_index}")
        _record("12", _git(amending_checkout, "rev-parse", "HEAD"), 1)
    _git(amending_checkout, "reset", "--quiet", "--hard", rounds[0])
    _record("open", rounds[0], 0)
    _git(amending_checkout, "commit", "--quiet", "--allow-empty", "-m", "round 5")
    with pytest.raises(SystemExit):
        _record("12", _git(amending_checkout, "rev-parse", "HEAD"), 0)
    assert "used up" in capsys.readouterr().err


@pytest.mark.parametrize(
    "all_changed_fields",
    [
        {"body": "Follow-up to #13"},
        {"body": None},
        {"state": "closed"},
        {"pull_request": None, "html_url": "https://github.com/acme/tools/issues/40"},
    ],
)
def test_should_take_only_an_open_or_merged_follow_up_that_names_its_parent(
    all_changed_fields: dict[str, object],
    rounds: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    all_page_fields: dict[str, object] = {
        "html_url": FOLLOW_UP_LINK,
        "state": "closed",
        "pull_request": {"merged_at": "2026-01-01T00:00:00Z"},
        "body": "Follow-up to #12",
    }
    monkeypatch.setattr(
        merge_review_receipt,
        "_github_answer",
        lambda api_path, *_all_limits: all_page_fields if api_path.endswith("issues/40") else None,
    )
    for each_head in rounds[:3]:
        _record("12", each_head, 1)
    assert _record("12", rounds[3], 1, "--filed", FOLLOW_UP_LINK).startswith("FILED")
    all_page_fields.update({"pull_request": {"merged_at": None}, "state": "open"} | all_changed_fields)
    with pytest.raises(SystemExit):
        _record("12", rounds[3], 1, "--filed", FOLLOW_UP_LINK)
    assert "Follow-up to #12" in capsys.readouterr().err


def test_should_take_a_findings_comment_only_in_a_preset_repository(
    rounds: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    issue_link = "https://github.com/acme/tools/issues/41"
    comment_link = "https://github.com/acme/tools/pull/12#issuecomment-9"
    inline_link = "https://github.com/acme/tools/pull/12#discussion_r9"
    for each_head in rounds[:3]:
        _record("12", each_head, 1)
    for each_link in (issue_link, comment_link):
        with pytest.raises(SystemExit):
            _record("12", rounds[3], 1, "--filed", each_link)
        assert "needs the link of a follow-up pull request" in capsys.readouterr().err
    monkeypatch.setattr(receipts, "ALL_PRESET_REPOSITORY_DIGESTS", {receipts.name_digest("acme/tools")})
    assert "list every other finding in one conversation comment" in _record("12", rounds[3], 1)
    for each_link in (issue_link, FOLLOW_UP_LINK, inline_link, f"{FOLLOW_UP_LINK}#issuecomment-9"):
        with pytest.raises(SystemExit):
            _record("12", rounds[3], 1, "--filed", each_link)
        assert "needs the link of a findings comment on acme/tools#12" in capsys.readouterr().err
    assert "list every other finding in one conversation comment" in _deny_reason(_merge_tool(rounds[3]))
    assert _record("12", rounds[3], 1, "--filed", comment_link).startswith("FILED")
    assert _reason(_merge_tool(rounds[3])) is None


def test_should_open_past_the_cap_but_ask_for_the_follow_up_at_the_merge(
    rounds: list[str], branch_checkout: tuple[Path, str]
) -> None:
    for each_head in rounds[:3]:
        _record("open", each_head, 1)
    all_names = ("--rounds", ",".join(rounds[:3]))
    verdict = _record("open", rounds[4], 1, *all_names)
    assert verdict.startswith("DEFERRED")
    assert "Follow-up to #<its number>" in verdict
    assert _reason(_create_tool(branch_checkout[0])) is None
    assert "`Follow-up to #12`" in _deny_reason(_merge_tool(rounds[4]))
    _record("12", rounds[4], 1, "--filed", FOLLOW_UP_LINK, *all_names)
    assert _reason(_merge_tool(rounds[4])) is None
    with pytest.raises(SystemExit):
        _record("open", rounds[4], 1, "--security", "1", *all_names)


def test_should_take_a_follow_up_that_names_several_parents(
    rounds: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    all_page_fields = {
        "html_url": FOLLOW_UP_LINK,
        "state": "open",
        "pull_request": {"merged_at": None},
        "body": "Follow-up to #5\nFollow-up to #12",
    }
    monkeypatch.setattr(
        merge_review_receipt,
        "_github_answer",
        lambda api_path, *_all_limits: all_page_fields if api_path.endswith("issues/40") else None,
    )
    for each_head in rounds[:3]:
        _record("12", each_head, 1)
    assert _record("12", rounds[3], 1, "--filed", FOLLOW_UP_LINK).startswith("FILED")


def test_should_say_the_way_on_for_a_fixed_or_clean_fourth_round(
    rounds: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    for each_head in rounds[:3]:
        _record("open", each_head, 1)
    with pytest.raises(SystemExit):
        _record("open", rounds[3], 0, "--rounds", ",".join(rounds[:3]))
    assert "record this clean pass without it" in capsys.readouterr().err
    _record("12", rounds[3], 1)
    with pytest.raises(SystemExit):
        _record("12", rounds[4], 0)
    assert "revert it here and put it in the follow-up" in capsys.readouterr().err


def _run_gate(payload: dict[str, object]) -> tuple[str, str]:
    completed = subprocess.run(
        [sys.executable, str(HOOKS_DIRECTORY / "blocking" / "merge_review_gate.py")],
        input=json.dumps(payload).encode("utf-8"),
        capture_output=True,
        check=True,
    )
    return completed.stdout.decode("utf-8"), completed.stderr.decode("utf-8")


PLAIN_CREATE = "gh pr create --fill --base main --head feature"
FLAGGED_CREATE = f"CLAUDE_REVIEW_GATE_BYPASS=1 {PLAIN_CREATE}"


@pytest.mark.parametrize("is_tool_call", [True, False])
def test_should_let_the_same_open_through_on_its_second_try_and_refuse_a_new_commit(
    branch_checkout: tuple[Path, str], github_repository: Path, receipt_folder: Path, is_tool_call: bool
) -> None:
    folder, head = branch_checkout
    payload = _create_tool(folder) if is_tool_call else _bash_in(folder, PLAIN_CREATE)
    refusal, _ = _run_gate(payload)
    assert f"no clean review for head {head}" in refusal
    assert "make the same open again, or put `CLAUDE_REVIEW_GATE_BYPASS=1` in front" in refusal
    assert not (receipt_folder / "unreviewed.log").exists()
    decision, notice = _run_gate(payload)
    assert decision == ""
    assert f"opens a pull request at {head} without a clean review (second try)" in notice
    logged = (receipt_folder / "unreviewed.log").read_text(encoding="utf-8")
    assert f"second try: acme/tools {head} from feature into main" in logged
    new_head = _commit_and_push(folder, github_repository, "more work")
    assert f"no clean review for head {new_head}" in _run_gate(payload)[0]


def test_should_let_a_first_open_through_with_the_bypass_flag_in_front(
    branch_checkout: tuple[Path, str], receipt_folder: Path
) -> None:
    folder, head = branch_checkout
    assert _run_gate(_bash_in(folder, FLAGGED_CREATE))[0] == ""
    assert f"bypass flag: acme/tools {head}" in (receipt_folder / "unreviewed.log").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "command",
    [
        f"export CLAUDE_REVIEW_GATE_BYPASS=1; {PLAIN_CREATE}",
        f"CLAUDE_REVIEW_GATE_BYPASS=false {PLAIN_CREATE}",
        "gh pr create --title CLAUDE_REVIEW_GATE_BYPASS=1 --body x --base main --head feature",
        f"{FLAGGED_CREATE}; {PLAIN_CREATE}",
        f"ssh host {PLAIN_CREATE}; {FLAGGED_CREATE}",
        f"ssh host gh pr create --fill --base release --head feature; {FLAGGED_CREATE}",
    ],
)
def test_should_refuse_an_open_whose_own_command_carries_no_bypass_flag(
    branch_checkout: tuple[Path, str], monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    folder, _head = branch_checkout
    monkeypatch.setenv("CLAUDE_REVIEW_GATE_BYPASS", "1")
    assert "no clean review" in _run_gate(_bash_in(folder, command))[0]


def test_should_refuse_a_second_try_for_another_branch_base_or_repository(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, _head = branch_checkout
    _git(folder, "push", "--quiet", str(github_repository), "feature:renamed", "feature:release")
    _git(github_repository.parent, "clone", "--quiet", "--bare", str(github_repository), "other.git")
    _deny_reason(_create_tool(folder))
    for each_change in ({"head": "renamed"}, {"base": "release"}, {"repo": "other"}):
        payload = _create_tool(folder)
        payload["tool_input"] |= each_change
        assert "no clean review" in _deny_reason(payload)
    baseless_payload = _bash_in(folder, "gh pr create --fill --head feature")
    _deny_reason(baseless_payload)
    _git(folder, "config", "branch.feature.gh-merge-base", "stack")
    assert "no clean review" in _deny_reason(baseless_payload)
    assert _reason(baseless_payload) is None


@pytest.mark.parametrize(
    ("command", "host"),
    [
        (f"git push origin feature && {PLAIN_CREATE}", ""),
        (f"{PLAIN_CREATE} -R ghe.example.com/acme/tools", ""),
        (PLAIN_CREATE, "ghe.example.com"),
    ],
)
def test_should_refuse_every_try_of_an_open_that_may_go_elsewhere(
    branch_checkout: tuple[Path, str], monkeypatch: pytest.MonkeyPatch, command: str, host: str
) -> None:
    folder, _head = branch_checkout
    _deny_reason(_bash_in(folder, PLAIN_CREATE))
    monkeypatch.setenv("GH_HOST", host)
    assert "a second try is refused too" in _deny_reason(_bash_in(folder, command))


def test_should_refuse_a_second_try_whose_repository_or_head_read_is_in_doubt(
    branch_checkout: tuple[Path, str], github_repository: Path
) -> None:
    folder, _head = branch_checkout
    payload = _bash_in(folder, f"cd . && {PLAIN_CREATE}")
    assert "make the same open again" in _deny_reason(payload)
    assert _deny_reason(_bash_in(folder, f'{FLAGGED_CREATE} --base "$BASE"'))
    _git(folder, "config", "branch.feature.merge", "refs/heads/other")
    unnamed_head = _bash_in(folder, "gh pr create --fill --base main")
    assert "a second try is refused too" in _deny_reason(unnamed_head)
    _git(folder, "remote", "add", "upstream", "https://github.com/upstream/tools.git")
    assert "a second try is refused too" in _deny_reason(payload)
    _git(folder, "remote", "remove", "upstream")
    github_repository.rename(github_repository.with_name("away.git"))
    assert "a second try is refused too" in _deny_reason(payload)
    _git(folder, "remote", "remove", "origin")
    assert _deny_reason(_bash_in(folder, FLAGGED_CREATE)) == UNKNOWN_OPEN_TARGET_REASON
