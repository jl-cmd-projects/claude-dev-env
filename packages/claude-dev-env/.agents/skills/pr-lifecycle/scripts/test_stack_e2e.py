"""Behaviour tests for the stack command against a local remote and a fake GitHub."""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

_SCRIPTS_DIRECTORY = Path(__file__).resolve().parent
if str(_SCRIPTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIRECTORY))

import stack

REPOSITORY = "octo/widgets"
BRANCH = "claude/session-abc"
POST_FLAG = "POST"
PATCH_FLAG = "PATCH"


class FakeGitHub:
    """Answers the REST calls the stack command makes, holding pull requests in memory."""

    def __init__(self) -> None:
        self.all_pull_requests: list[dict[str, object]] = []
        self.all_calls: list[list[str]] = []

    def __call__(self, all_arguments: Sequence[str]) -> str:
        call = list(all_arguments)
        self.all_calls.append(call)
        endpoint = call[1]
        if "?head=" in endpoint:
            head_branch = endpoint.split("?head=")[1].split("&")[0].split(":", 1)[1]
            head_branch = head_branch.replace("%2F", "/")
            return json.dumps([each for each in self.all_pull_requests if each["head_branch"] == head_branch])
        fields = _fields(call)
        if POST_FLAG in call:
            created = {
                "number": len(self.all_pull_requests) + 1,
                "head_branch": fields["head"],
                "base": {"ref": fields["base"]},
                "title": fields["title"],
                "body": fields["body"],
            }
            self.all_pull_requests.append(created)
            return json.dumps(created)
        number = int(endpoint.rsplit("/", 1)[1])
        pull_request = self.all_pull_requests[number - 1]
        if "base" in fields:
            pull_request["base"] = {"ref": fields["base"]}
        if "body" in fields:
            pull_request["body"] = fields["body"]
        return json.dumps(pull_request)

    def writes(self) -> list[list[str]]:
        return [each for each in self.all_calls if POST_FLAG in each or PATCH_FLAG in each]

    def by_head(self, branch: str) -> dict[str, object]:
        return next(each for each in self.all_pull_requests if each["head_branch"] == branch)


def _field_text(flag: str, raw_text: str) -> str:
    if flag == "-F" and raw_text.startswith("@"):
        return Path(raw_text[1:]).read_text(encoding="utf-8")
    return raw_text


def _fields(call: list[str]) -> dict[str, str]:
    all_fields: dict[str, str] = {}
    for each_flag, each_pair in zip(call, call[1:]):
        if each_flag in ("-f", "-F"):
            name, _, raw_text = each_pair.partition("=")
            all_fields[name] = _field_text(each_flag, raw_text)
    return all_fields


def _git(checkout: Path, *all_arguments: str) -> str:
    return subprocess.run(
        ["git", "-C", str(checkout), *all_arguments], capture_output=True, text=True, check=True
    ).stdout.strip()


def _commit(checkout: Path, file_name: str, line_count: int, message: str) -> str:
    (checkout / file_name).write_text("".join(f"line {i}\n" for i in range(line_count)), encoding="utf-8")
    _git(checkout, "add", file_name)
    _git(checkout, "commit", "--quiet", "-m", message)
    return _git(checkout, "rev-parse", "HEAD")


@pytest.fixture(autouse=True)
def isolated_git(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for each_name, each_text in (("NAME", "Stack Test"), ("EMAIL", "stack@example.com")):
        monkeypatch.setenv(f"GIT_AUTHOR_{each_name}", each_text)
        monkeypatch.setenv(f"GIT_COMMITTER_{each_name}", each_text)


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--quiet", "--bare", "-b", "main", str(remote)], check=True)
    work = tmp_path / "work"
    subprocess.run(["git", "init", "--quiet", "-b", "main", str(work)], check=True)
    _git(work, "remote", "add", "origin", str(remote))
    _commit(work, "base.txt", 1, "base")
    _git(work, "push", "--quiet", "origin", "main")
    _git(work, "fetch", "--quiet", "origin")
    _git(work, "switch", "--quiet", "-c", BRANCH)
    return work


@pytest.fixture
def three_commits(checkout: Path) -> list[str]:
    return [
        _commit(checkout, "a.txt", 10, "feat: add a\n\nWhy a exists."),
        _commit(checkout, "b.txt", 20, "feat: add b"),
        _commit(checkout, "c.txt", 30, "feat: add c"),
    ]


def _run(checkout: Path, github: FakeGitHub, *all_extra: str) -> int:
    all_arguments = ["--repo", REPOSITORY, "--branch", BRANCH, "--checkout", str(checkout), *all_extra]
    return stack.main(all_arguments, gh=github)


def _remote_tip(checkout: Path, branch: str) -> str:
    listing = _git(checkout, "ls-remote", "origin", f"refs/heads/{branch}")
    return listing.split()[0] if listing else ""


def _summary(capsys: pytest.CaptureFixture[str]) -> list[dict[str, object]]:
    return json.loads(capsys.readouterr().out)


def test_each_commit_becomes_a_level_stacked_on_the_one_below(
    checkout: Path, three_commits: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    github = FakeGitHub()
    exit_code = _run(checkout, github)
    all_levels = _summary(capsys)
    assert exit_code == 0
    assert [each["branch"] for each in all_levels] == [BRANCH, f"{BRANCH}-2", f"{BRANCH}-3"]
    assert [_remote_tip(checkout, str(each["branch"])) for each in all_levels] == three_commits
    assert [github.by_head(str(each["branch"]))["base"] for each in all_levels] == [
        {"ref": "main"},
        {"ref": BRANCH},
        {"ref": f"{BRANCH}-2"},
    ]
    assert [each["lines"] for each in all_levels] == [10, 20, 30]


def test_a_second_run_with_nothing_changed_writes_nothing(
    checkout: Path, three_commits: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    github = FakeGitHub()
    _run(checkout, github)
    capsys.readouterr()
    writes_after_first_run = len(github.writes())
    exit_code = _run(checkout, github)
    all_levels = _summary(capsys)
    assert exit_code == 0
    assert len(github.writes()) == writes_after_first_run
    assert {each["push"] for each in all_levels} == {"unchanged"}
    assert {each["pull_request_action"] for each in all_levels} == {"found"}


def test_a_cut_groups_commits_into_one_level(
    checkout: Path, three_commits: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    github = FakeGitHub()
    exit_code = _run(checkout, github, "--cut", three_commits[1])
    all_levels = _summary(capsys)
    assert exit_code == 0
    assert [(each["branch"], each["commits"], each["lines"]) for each in all_levels] == [
        (BRANCH, 2, 30),
        (f"{BRANCH}-2", 1, 30),
    ]
    assert github.by_head(BRANCH)["title"] == "feat: add a"


def test_every_body_names_the_whole_stack_once_all_levels_are_open(
    checkout: Path, three_commits: list[str]
) -> None:
    github = FakeGitHub()
    _run(checkout, github)
    first_body = str(github.by_head(BRANCH)["body"])
    assert first_body.startswith("Why a exists.")
    assert "Level 1 of 3" in first_body
    assert "| 2 | `claude/session-abc-2` | #2 | 20 |" in first_body
    assert "| 3 | `claude/session-abc-3` | #3 | 30 |" in first_body
    assert "| 1 | `claude/session-abc` | this pull request | 10 |" in first_body


def test_a_rewritten_series_is_refused_until_rewrite_is_passed(
    checkout: Path, three_commits: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    github = FakeGitHub()
    _run(checkout, github)
    capsys.readouterr()
    _git(checkout, "reset", "--quiet", "--hard", "origin/main")
    rewritten_tip = _commit(checkout, "a.txt", 12, "feat: add a, revised")
    refused_exit = _run(checkout, github)
    assert refused_exit == stack.EXIT_REFUSED
    assert _remote_tip(checkout, BRANCH) == three_commits[0]
    capsys.readouterr()
    exit_code = _run(checkout, github, "--rewrite")
    all_levels = _summary(capsys)
    assert exit_code == 0
    assert all_levels[0]["push"] == "rewritten"
    assert _remote_tip(checkout, BRANCH) == rewritten_tip


def test_an_added_commit_fast_forwards_the_top_level_and_opens_one_more(
    checkout: Path, three_commits: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    github = FakeGitHub()
    _run(checkout, github, "--cut", three_commits[0])
    capsys.readouterr()
    _commit(checkout, "d.txt", 5, "feat: add d")
    exit_code = _run(checkout, github, "--cut", three_commits[0])
    all_levels = _summary(capsys)
    assert exit_code == 0
    assert [(each["push"], each["pull_request_action"]) for each in all_levels] == [
        ("unchanged", "found"),
        ("fast-forwarded", "found"),
    ]
    assert "| 2 | `claude/session-abc-2` | this pull request | 55 |" in str(
        github.by_head(f"{BRANCH}-2")["body"]
    )


def test_an_open_pull_request_on_the_wrong_base_is_retargeted(
    checkout: Path, three_commits: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    github = FakeGitHub()
    _run(checkout, github)
    github.by_head(f"{BRANCH}-3")["base"] = {"ref": "main"}
    capsys.readouterr()
    _run(checkout, github)
    all_levels = _summary(capsys)
    assert all_levels[2]["pull_request_action"] == "retargeted"
    assert github.by_head(f"{BRANCH}-3")["base"] == {"ref": f"{BRANCH}-2"}


def test_print_open_leaves_each_open_to_the_caller_and_a_rerun_links_them(
    checkout: Path, three_commits: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    github = FakeGitHub()
    body_directory = tmp_path / "bodies"
    exit_code = _run(checkout, github, "--print-open", "--body-directory", str(body_directory))
    all_levels = _summary(capsys)
    assert exit_code == 0
    assert github.writes() == []
    assert {each["pull_request_action"] for each in all_levels} == {"printed"}
    for each_level in all_levels:
        github(shlex.split(str(each_level["open_command"]))[1:])
    _run(checkout, github, "--print-open", "--body-directory", str(body_directory))
    assert "| 3 | `claude/session-abc-3` | #3 | 30 |" in str(github.by_head(BRANCH)["body"])


def test_print_open_without_a_body_directory_is_refused(
    checkout: Path, three_commits: list[str]
) -> None:
    exit_code = _run(checkout, FakeGitHub(), "--print-open")
    assert exit_code == stack.EXIT_REFUSED


def test_a_body_file_replaces_the_commit_message_for_its_level(
    checkout: Path, three_commits: list[str], tmp_path: Path
) -> None:
    github = FakeGitHub()
    body_file = tmp_path / "level-2-body.md"
    body_file.write_text("## Request\n\nAdd b as slice 2.\n", encoding="utf-8")
    _run(checkout, github, "--body-file", f"2={body_file}")
    assert str(github.by_head(f"{BRANCH}-2")["body"]).startswith("## Request\n\nAdd b as slice 2.")


def test_dry_run_reports_the_levels_and_touches_nothing(
    checkout: Path, three_commits: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    github = FakeGitHub()
    exit_code = _run(checkout, github, "--dry-run")
    all_levels = _summary(capsys)
    assert exit_code == 0
    assert [each["lines"] for each in all_levels] == [10, 20, 30]
    assert github.all_calls == []
    assert _remote_tip(checkout, BRANCH) == ""


def test_a_merge_commit_in_the_series_is_refused(checkout: Path, three_commits: list[str]) -> None:
    _git(checkout, "switch", "--quiet", "-c", "side", "origin/main")
    _commit(checkout, "side.txt", 1, "side")
    _git(checkout, "switch", "--quiet", BRANCH)
    _git(checkout, "merge", "--quiet", "--no-edit", "side")
    exit_code = _run(checkout, FakeGitHub())
    assert exit_code == stack.EXIT_REFUSED


def test_an_empty_series_is_refused(checkout: Path) -> None:
    exit_code = _run(checkout, FakeGitHub())
    assert exit_code == stack.EXIT_REFUSED


def test_a_cut_outside_the_series_is_refused(checkout: Path, three_commits: list[str]) -> None:
    exit_code = _run(checkout, FakeGitHub(), "--cut", "origin/main")
    assert exit_code == stack.EXIT_REFUSED

