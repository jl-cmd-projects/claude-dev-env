"""End-to-end test of the pull request size and base check over a scratch repository."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

GATE_PATH = Path(__file__).resolve().parent / "pr_lifecycle_skill_gate.py"


def _git(checkout: Path, *all_words: str) -> None:
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false")
    subprocess.run(["git", *identity, *all_words], cwd=checkout, check=True, capture_output=True)


def _branch(checkout: Path, name: str, line_count_by_path: dict[str, int]) -> None:
    _git(checkout, "switch", "-c", name, "origin/main")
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
    _branch(folder, "large", {"a.py": 300, "test_a.py": 101})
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
    ],
)
def test_gate_refuses_until_the_body_states_a_reason(
    checkout: Path, command: str, expected_text: str
) -> None:
    payload = {"tool_name": "Bash", "cwd": str(checkout), "tool_input": {"command": command}}
    gate = subprocess.run(
        [sys.executable, str(GATE_PATH)], input=json.dumps(payload), capture_output=True, text=True
    )
    assert expected_text in gate.stdout
    assert bool(gate.stdout.strip()) == bool(expected_text), gate.stdout + gate.stderr
