"""End-to-end test of the pull request size and base check over a scratch repository."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

import pull_request_size
from blocking.pull_request_openings import all_openings

if TYPE_CHECKING:
    from conftest import JudgeStub

GATE_PATH = Path(__file__).resolve().parent / "pr_lifecycle_skill_gate.py"
DISPATCHER_PATH = Path(__file__).resolve().parent / "bash_pre_tool_use_dispatcher.py"


def _git(checkout: Path, *all_words: str) -> None:
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false")
    subprocess.run(["git", *identity, *all_words], cwd=checkout, check=True, capture_output=True)


def _branch(
    checkout: Path, name: str, line_count_by_path: dict[str, int], start: str = "origin/main"
) -> None:
    _git(checkout, "switch", "-c", name, start)
    for each_path, each_line_count in line_count_by_path.items():
        (checkout / each_path).write_text("line\n" * each_line_count, encoding="utf-8")
    _git(checkout, "add", ".")
    _git(checkout, "commit", "-m", name)


@pytest.fixture(scope="module")
def checkout(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("checkout")
    _git(folder, "init", "-b", "main")
    (folder / ".gitattributes").write_text("*.gen linguist-generated\n", encoding="utf-8")
    _git(folder, "add", ".")
    _git(folder, "commit", "-m", "base")
    _git(folder, "update-ref", "refs/remotes/origin/main", "HEAD")
    _branch(folder, "fits", {"a.py": 300, "test_a.py": 100, "uv.lock": 900, "b.gen": 900})
    _branch(folder, "release-please--branches--main", {"CHANGELOG.md": 900})
    _branch(folder, "stacked", {"c.py": 10})
    _git(folder, "config", "branch.stacked.gh-merge-base", "large")
    _git(folder, "config", "remote.Upstream.url", "https://github.com/Owner/Name.git")
    _git(folder, "update-ref", "refs/remotes/Upstream/main", "origin/main")
    _branch(folder, "ungenerated", {".gitattributes": 0, "c.gen": 500})
    _branch(folder, "behind", {"d.py": 500})
    _git(folder, "update-ref", "refs/remotes/origin/behind", "HEAD")
    _git(folder, "reset", "-q", "--hard", "HEAD~1")
    (folder / "d.py").write_text("line\n" * 100, encoding="utf-8")
    _git(folder, "add", ".")
    _git(folder, "commit", "-m", "behind")
    _branch(folder, "large", {"a.py": 300, "test_a.py": 101})
    _git(folder, "update-ref", "refs/remotes/origin/large", "HEAD")
    _git(folder, "update-ref", "refs/remotes/Upstream/large", "HEAD")
    (folder / "reason.md").write_text("Over 400 lines because it is one.", encoding="utf-8")
    request = {"ref": "main", "inputs": {"head": "large", "base": "main", "title": "t", "body": "b"}}
    (folder / "request.json").write_text(json.dumps(request), encoding="utf-8")
    return folder


@pytest.mark.parametrize(
    ("command", "expected_text"),
    [
        ("gh pr create --base main --head fits --title t --body b", ""),
        ("gh pr create --head release-please--branches--main --title t --body b", ""),
        ("gh pr create --title t --body b", "changes 401 lines"),
        ("gh pr create --title t --body 'Over 400 lines because `one.py` is whole.'", ""),
        ("gh pr create --title t --body 'Over 400 lines because' && git checkout main", "changes 401 lines"),
        ("git switch -q fits 2>&1; gh pr create --title t --body b", "in a call of its own"),
        ("gh pr checkout fits && gh pr ready", "in a call of its own"),
        ("git push; gh pr create -H fits -t t -b 'Ran:\ngit checkout main'", ""),
        ('gh pr create --title t --body "$(cat reason.md)"', ""),
        ("gh pr create --base large --head fits --title t --body b", "targets large"),
        ("gh pr create -B large -H fits -t t -b 'Base is not main because it is a backport.'", ""),
        ("gh workflow run open.yml -f head=large -f base=main -f title=t", "changes 401 lines"),
        (
            "gh api -X POST repos/owner/name/actions/workflows/open-pr-as-app.yml/dispatches"
            " --input request.json",
            "changes 401 lines",
        ),
        ("gh pr create --title 'Over 400 lines because it is one' --body b", "changes 401 lines"),
        ("cat reason.md; gh pr create --title t --body b", "changes 401 lines"),
        ("gh pr create --head stacked --title t --body b", "targets large"),
        ("gh pr create --repo owner/name --title t --body b", "changes 401 lines"),
        ("git merge fits --no-edit && gh pr create --title t --body b", "in a call of its own"),
        ("git reset --hard fits && gh pr create --title t --body b", "in a call of its own"),
        ("git merge-base HEAD main && gh pr create --title t --body b", "changes 401 lines"),
        ("gh pr create --repo other/fork --title t --body b", "could not measure"),
        ("gh pr create -R other/fork -t t -b 'Over 400 lines because it is one.'", ""),
        ("gh pr create -R owner/name -R other/fork -H fits -t t -b b", "could not measure"),
        ("gh pr create -R other/fork -R owner/name -H fits -t t -b b", ""),
        ("gh -R other/fork pr create -R owner/name -H fits -t t -b b", ""),
        ("gh -R owner/name -R other/fork pr create -H fits -t t -b b", "could not measure"),
        ("gh -R other/fork pr create --title '--repo=x/y' -H fits -b b", "could not measure"),
        ("GH_REPO=other/fork gh pr create --title '--repo=x/y' -H fits -b b", "could not measure"),
        ("gh -R other/fork pr create --title '-R' -H fits -b b", "could not measure"),
        ("gh pr create -Rother/fork -H fits -t t -b b", "could not measure"),
        ("GH_REPO=other/fork gh pr create -Rowner/name -H fits -t t -b b", ""),
        ("gh pr create -B large -B main -H large -H fits -t t -b b", ""),
        ("export GH_REPO=other/fork && gh pr create -H fits -t t -b b", "could not measure"),
        ("export GH_REPO=other/fork; cd . && gh pr create -H fits -t t -b b", "could not measure"),
        ("if true; then export GH_REPO=other/fork; fi; gh pr create -H fits -t t -b b", "could not measure"),
        ("export GH_REPO=other/fork && gh pr create -R owner/name -H fits -t t -b b", ""),
        ("export GH_REPO=other/fork && GH_REPO=owner/name gh pr create -H fits -t t -b b", ""),
        ("(export GH_REPO=other/fork); gh pr create -H fits -t t -b b", ""),
        ("export GH_REPO=other/fork; unset GH_REPO; gh pr create -H fits -t t -b b", ""),
        ("gh workflow run open.yml -f head=behind -f base=main -f title=t", "changes 500 lines"),
        ("gh workflow run open.yml -f head=fits -f base=main -f title=t", "could not measure"),
        ("gh pr create --head ungenerated --title t --body b", "changes 501 lines"),
        ("gh pr create -H fits -t t -b 'Slice 1 of 1 of #7'", ""),
        ("gh pr create -H fits -t t -b '```\n- Slice 1 of 2\n```'", ""),
        ("gh pr create -H fits -t t -b '<details>\n- Slice 1 of 2\n</details>'", ""),
        ("gh pr create -H fits -t t -b '```\n<details>\n```\n**Slice 1 of 12**'", "one of 12 pull requests"),
    ],
)
def test_gate_refuses_until_the_body_states_a_reason(
    checkout: Path, command: str, expected_text: str
) -> None:
    gate_stdout = _gate_stdout(checkout, command, None)
    assert expected_text in gate_stdout
    assert bool(gate_stdout.strip()) == bool(expected_text), gate_stdout


def test_a_stack_opens_only_after_its_combined_cleanup(
    checkout: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    clone = tmp_path / "clone"
    _git(tmp_path, "clone", "--bare", str(checkout), "hosted")
    _git(tmp_path, "clone", "--single-branch", "--branch", "main", str(tmp_path / "hosted"), str(clone))
    _branch(clone, "reader", {"reader.py": 10})
    _git(clone, "push", "origin", "reader")
    _branch(clone, "writer", {"writer.py": 10})
    _git(clone, "switch", "-c", "combined")
    _git(clone, "merge", "--no-edit", "reader")
    (tmp_path / "body.md").write_text("## Request\n\n- Slice 1 of 2 of #7: the reader.\n", encoding="utf-8")
    all_opens = (
        f"gh pr create --head reader --base main --title t --body-file {tmp_path.as_posix()}/body.md",
        f"gh workflow run open.yml -f head=reader -f title=t -F body=@{tmp_path.as_posix()}/body.md",
    )
    for each_open in all_opens:
        assert "no combined cleanup covers it" in _gate_stdout(clone, each_open, None)
    all_mode_words = ("--mode", "targeted-mode", "--lanes", "speed-focused", "--pass1-summary", "none")
    for each_words in (
        ("cleanup_push_gate.py", "write-record", *all_mode_words),
        ("stack_cleanup.py", "record", "--combined", "combined", "reader", "writer"),
    ):
        script = GATE_PATH.parent.parent / "git-hooks" / each_words[0]
        subprocess.run([sys.executable, str(script), *each_words[1:]], cwd=clone, check=True)
    assert _gate_stdout(clone, all_opens[0], None).strip() == ""
    _git(clone, "fetch", "origin", "+refs/heads/reader:refs/remotes/origin/reader")
    assert _gate_stdout(clone, all_opens[1], None).strip() == ""
    _git(clone, "switch", "reader")
    unread_head = all_opens[0].replace("reader", '"$NEXT"')
    assert "cannot read a head" in _gate_stdout(clone, unread_head, None)
    _branch(clone, "older-push", {"reader.py": 20})
    _git(clone, "update-ref", "refs/remotes/origin/reader", "HEAD")
    for each_open in all_opens:
        assert "no combined cleanup covers it" in _gate_stdout(clone, each_open, None)


@pytest.fixture(scope="module")
def outside_folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("home")
    linked_folder = tmp_path_factory.mktemp("linked")
    clone = folder / "app"
    clone.mkdir()
    _git(clone, "init", "-b", "main")
    _git(clone, "remote", "add", "origin", "git@github.com:Team/app.git")
    (clone / "a.py").write_text("line\n", encoding="utf-8")
    _git(clone, "add", ".")
    _git(clone, "commit", "-m", "base")
    _git(clone, "update-ref", "refs/remotes/origin/main", "HEAD")
    for each_branch, each_line_count in (("fits-x", 30), ("large-x", 450)):
        worktree = linked_folder / each_branch
        _git(clone, "worktree", "add", "-b", each_branch, str(worktree), "origin/main")
        (worktree / "b.py").write_text("line\n" * each_line_count, encoding="utf-8")
        _git(worktree, "add", ".")
        _git(worktree, "commit", "-m", each_branch)
        _git(worktree, "update-ref", f"refs/remotes/origin/{each_branch}", "HEAD")
    fork = folder / "fork"
    fork.mkdir()
    _git(fork, "init", "-b", "main")
    _git(fork, "remote", "add", "origin", "https://github.com/someone/app.git")
    upstream_url = "https://github.com/Team/app.git"
    _git(fork, "remote", "add", "upstream", upstream_url)
    (fork / "a.py").write_text("line\n", encoding="utf-8")
    _git(fork, "add", ".")
    _git(fork, "commit", "-m", "base")
    _git(fork, "update-ref", "refs/remotes/upstream/main", "HEAD")
    _branch(fork, "fork-only", {"b.py": 30}, "upstream/main")
    _git(fork, "update-ref", "refs/remotes/upstream/fork-only", "HEAD")
    return folder


@pytest.mark.parametrize(
    ("repository", "head", "expected_text"),
    [
        ("Team/app", "fits-x", ""),
        ("github.com/Team/app", "fits-x", ""),
        ("someone/app --repo Team/app", "fits-x", ""),
        ("Team/app", "large-x", "changes 450 lines"),
        ("Team/app", "unknown-x", "could not measure"),
        ("Team/app", "fork-only", "could not measure"),
        ("Team/app", "someone:fits-x", "could not measure"),
    ],
)
def test_dispatch_outside_a_checkout_measures_the_worktree_of_the_named_repository(
    outside_folder: Path, repository: str, head: str, expected_text: str
) -> None:
    command = (
        f"gh workflow run open-pr-as-app.yml --repo {repository} --ref main"
        f" -f head={head} -f base=main -f title=t -f execution_route=hosted"
    )
    gate_stdout = _gate_stdout(outside_folder, command, None)
    assert expected_text in gate_stdout
    assert bool(gate_stdout.strip()) == bool(expected_text), gate_stdout


@pytest.mark.parametrize("repository", ["Team/app", "github.com/Team/app"])
def test_create_outside_a_checkout_measures_the_worktree_of_the_named_repository(
    outside_folder: Path, repository: str
) -> None:
    command = f"gh pr create -R {repository} --head large-x --base main --title t --body b"
    assert "changes 450 lines" in _gate_stdout(outside_folder, command, None)


@pytest.mark.parametrize(
    ("head", "expected_exit", "expected_text"),
    [("fits-x", 0, ""), ("large-x", 1, "changes 450 lines")],
)
def test_size_script_outside_a_checkout_measures_the_worktree_of_the_named_repository(
    outside_folder: Path, head: str, expected_exit: int, expected_text: str
) -> None:
    size_script = Path(pull_request_size.__file__)
    all_create_words = ["--repo", "Team/app", "--head", head, "--base", "main", "--title", "t", "--body", "b"]
    completed = subprocess.run(
        [sys.executable, str(size_script), "gh", "pr", "create", *all_create_words],
        cwd=outside_folder,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == expected_exit, completed.stderr
    assert expected_text in completed.stderr


@pytest.fixture
def path_before_stub() -> str:
    return os.environ["PATH"]


def test_dispatch_outside_a_checkout_passes_every_bash_gate(
    outside_folder: Path, path_before_stub: str, judge_stub: JudgeStub
) -> None:
    command = (
        "gh workflow run open-pr-as-app.yml --repo Team/app --ref main"
        " -f head=fits-x -f base=main -f title=t -f body=b -f execution_route=hosted"
    )
    payload = {"tool_name": "Bash", "cwd": str(outside_folder), "tool_input": {"command": command}}
    stub_first_path = os.environ["PATH"] + os.pathsep + path_before_stub
    dispatcher = subprocess.run(
        [sys.executable, str(DISPATCHER_PATH)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env={**os.environ, "PATH": stub_first_path},
    )
    assert dispatcher.stdout.strip() == "", dispatcher.stdout
    assert judge_stub.calls()


def test_dispatch_outside_a_checkout_passes_over_a_folder_it_cannot_open(
    outside_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    locked_link = outside_folder / "aa-locked"
    locked_link.symlink_to(outside_folder / "no-such-target")
    original_is_dir = Path.is_dir

    def is_dir_refusing_the_locked_link(self: Path, *all_arguments: object, **all_options: object) -> bool:
        if self.name == locked_link.name:
            raise PermissionError(13, "Permission denied", str(self))
        return original_is_dir(self, *all_arguments, **all_options)

    monkeypatch.setattr(Path, "is_dir", is_dir_refusing_the_locked_link)
    command = (
        "gh workflow run open-pr-as-app.yml --repo Team/app --ref main"
        " -f head=fits-x -f base=main -f title=t -f execution_route=hosted"
    )
    payload = {"tool_name": "Bash", "cwd": str(outside_folder), "tool_input": {"command": command}}
    try:
        assert pull_request_size.oversize_or_base_reason(payload) is None
    finally:
        locked_link.unlink()


def _gate_stdout(checkout: Path, command: str, environment: dict[str, str] | None) -> str:
    payload = {"tool_name": "Bash", "cwd": str(checkout), "tool_input": {"command": command}}
    gate = subprocess.run(
        [sys.executable, str(GATE_PATH)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=environment,
    )
    return gate.stdout


def test_ready_reads_the_same_selector_again_in_another_checkout(
    checkout: Path, tmp_path: Path
) -> None:
    (checkout / "other").mkdir(exist_ok=True)
    fake_view = tmp_path / "fake_gh.py"
    fake_view.write_text(
        "import json, os\n"
        "count = 500 if os.path.basename(os.getcwd()) == 'other' else 10\n"
        "print(json.dumps({'url': 'https://github.com/owner/name/pull/7', 'baseRefName': 'main',"
        " 'headRefName': 'h', 'body': 'b', 'files': [{'path': 'e.py', 'additions': count,"
        " 'deletions': 0}], 'additions': count, 'deletions': 0}))\n",
        encoding="utf-8",
    )
    fake_gh = tmp_path / "bin" / "gh"
    fake_gh.parent.mkdir()
    fake_gh.write_text(f'#!/bin/sh\nexec "{sys.executable}" -S "{fake_view}" "$@"\n', encoding="utf-8")
    fake_gh.chmod(0o755)
    (fake_gh.parent / "gh.cmd").write_text(
        f'@"{sys.executable}" -S "{fake_view}" %*\r\n', encoding="utf-8", newline="\n"
    )
    environment = {**os.environ, "PATH": f"{fake_gh.parent}{os.pathsep}{os.environ['PATH']}"}
    command = "gh pr ready 7 && cd other && gh pr ready 7"
    assert "changes 500 lines" in _gate_stdout(checkout, command, environment)


@pytest.mark.parametrize(
    ("command", "expected_repository"),
    [
        ("gh pr create -R github.com/Team/app --head h --title t --body b", "Team/app"),
        ("gh pr create -R ghe.corp/Team/app --head h --title t --body b", "ghe.corp/Team/app"),
        (
            "gh workflow run open-pr-as-app.yml -R ghe.corp/Team/app -f head=h -f title=t",
            "ghe.corp/Team/app",
        ),
    ],
)
def test_opening_keeps_a_host_other_than_github_com(
    tmp_path: Path, command: str, expected_repository: str
) -> None:
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(tmp_path)}
    assert [each.repository for each in all_openings(payload)] == [expected_repository]


def test_create_on_an_enterprise_host_measures_against_its_ssh_remote(tmp_path: Path) -> None:
    clone = tmp_path / "app"
    clone.mkdir()
    _git(clone, "init", "-b", "main")
    _git(clone, "remote", "add", "origin", "git@ghe.corp:Team/app.git")
    (clone / "a.py").write_text("line\n", encoding="utf-8")
    _git(clone, "add", ".")
    _git(clone, "commit", "-m", "base")
    _git(clone, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(clone, "checkout", "-b", "large-x")
    (clone / "b.py").write_text("line\n" * 450, encoding="utf-8")
    _git(clone, "add", ".")
    _git(clone, "commit", "-m", "large-x")
    _git(clone, "update-ref", "refs/remotes/origin/large-x", "HEAD")
    command = "gh pr create -R ghe.corp/Team/app --head large-x --base main --title t --body b"
    assert "changes 450 lines" in _gate_stdout(clone, command, None)
