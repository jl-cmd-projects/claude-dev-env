"""Tests for the reviewer-subagent push gate and its SubagentStop recorder."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import cleanup_push_gate
import push_review_gate

_GIT_HOOKS_DIRECTORY = Path(__file__).resolve().parent
_GATE_SCRIPT = _GIT_HOOKS_DIRECTORY / "cleanup_push_gate.py"
_RECORDER_SCRIPT = _GIT_HOOKS_DIRECTORY.parent / "lifecycle" / "push_review_record.py"
_CLAIM_REF = "refs/heads/claude/pre-pr-claim/abc-def"
_RECORD_REF = "refs/heads/claude/pre-pr-record/" + "a" * 40
_RECORD_NAME = "pre-pr-record.json"


def _git(repo: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ["git", *arguments], cwd=repo, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def _commit(repo: Path, name: str) -> str:
    (repo / name).write_text(f"{name}\n", encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "commit", "--quiet", "-m", name)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.delenv("CLOUD_CI_SESSION", raising=False)
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "--quiet", str(remote)], check=True)
    work = tmp_path / "work"
    subprocess.run(["git", "init", "--quiet", "-b", "main", str(work)], check=True)
    _git(work, "config", "user.email", "test@example.invalid")
    _git(work, "config", "user.name", "Test")
    _git(work, "config", "core.hooksPath", str(work / ".git" / "hooks"))
    _git(work, "remote", "add", "origin", str(remote))
    _commit(work, "base.txt")
    _git(work, "push", "--quiet", "origin", "main")
    fake_ssh = tmp_path / "fake-ssh.sh"
    fake_ssh.write_text('#!/bin/sh\nexec sh -c "$2"\n', encoding="utf-8", newline="\n")
    _git(work, "config", "core.sshCommand", f"sh '{fake_ssh.as_posix()}'")
    _git(work, "config", "ssh.variant", "simple")
    _git(work, "remote", "set-url", "origin", f"example.invalid:{remote.as_posix()}")
    _git(work, "checkout", "--quiet", "-b", "feat/work")
    hook = work / ".git" / "hooks" / "pre-push"
    hook.write_text(
        f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "{_GATE_SCRIPT.as_posix()}" '
        'check --stdin --remote="$1"\n',
        encoding="utf-8",
        newline="\n",
    )
    hook.chmod(0o755)
    return work


def _push(repo: Path, remote: str = "origin") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "push", remote, "feat/work"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )


def _marker(push_stderr: str, blocking: int) -> str:
    found = re.search(r"REVIEW-VERDICT \w+ \w+ blocking=", push_stderr)
    assert found, push_stderr
    return f"{found.group()}{blocking}"


def _subagent_stops(report: str) -> None:
    payload = {"hook_event_name": "SubagentStop", "last_assistant_message": report}
    subprocess.run(
        [sys.executable, str(_RECORDER_SCRIPT)],
        input=json.dumps(payload).encode("utf-8"),
        env=os.environ.copy(),
        check=True,
    )


def test_agent_push_is_refused_until_a_reviewer_passes_that_commit(repo: Path) -> None:
    first_commit = _commit(repo, "one.txt")
    refused = _push(repo)
    assert refused.returncode != 0
    assert first_commit in refused.stderr
    assert "reviewer subagent" in refused.stderr

    _subagent_stops(f"No problems.\n{_marker(refused.stderr, 0)}")
    _commit(repo, "two.txt")
    later = _push(repo)
    assert later.returncode != 0

    _subagent_stops(f"No problems.\n`{_marker(later.stderr, 0)}`")
    assert _push(repo).returncode == 0


def test_three_blocking_rounds_allow_the_push_and_name_the_leftovers(repo: Path) -> None:
    for each_round in range(1, 4):
        _commit(repo, f"round{each_round}.txt")
        refused = _push(repo)
        assert refused.returncode != 0
        _subagent_stops(f"leftover-{each_round}\n{_marker(refused.stderr, 2)}")
        repeated = _push(repo)
        if each_round < 3:
            assert f"leftover-{each_round}" in repeated.stderr
            assert repeated.returncode != 0

    assert repeated.returncode == 0
    assert "leftover-3" in repeated.stderr
    assert _push(repo).returncode == 0
    _commit(repo, "after-the-limit.txt")
    later = _push(repo)
    assert later.returncode != 0
    assert "leftover" not in later.stderr


def test_human_terminal_push_is_not_blocked(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _commit(repo, "one.txt")
    monkeypatch.delenv("CLAUDECODE")
    assert _push(repo).returncode == 0


def test_push_to_a_scratch_remote_on_this_machine_is_not_blocked(repo: Path) -> None:
    _commit(repo, "one.txt")
    mirror = repo.parent / "mirror.git"
    subprocess.run(["git", "init", "--bare", "--quiet", str(mirror)], check=True)
    _git(repo, "remote", "add", "mirror", str(mirror))
    assert _push(repo, "mirror").returncode == 0
    assert _push(repo, mirror.as_uri()).returncode == 0


def test_push_from_a_bare_repository_names_the_reviewer_prompt(repo: Path) -> None:
    _commit(repo, "one.txt")
    bare = repo.parent / "bare.git"
    subprocess.run(["git", "clone", "--bare", "--quiet", str(repo), str(bare)], check=True)
    for each_key in ("core.hooksPath", "core.sshCommand", "ssh.variant", "remote.origin.url"):
        _git(bare, "config", each_key, _git(repo, "config", "--get", each_key))
    _git(bare, "update-ref", "refs/remotes/origin/main", "main")
    refused = _push(bare)
    assert "REVIEW-VERDICT" in refused.stderr, refused.stderr
    assert "Traceback" not in refused.stderr


def test_a_fenced_verdict_counts_and_a_passed_commit_holds_under_another_name(repo: Path) -> None:
    _commit(repo, "one.txt")
    refused = _push(repo)
    _subagent_stops(f"No problems.\n```\n{_marker(refused.stderr, 0)}\n```")
    assert _push(repo).returncode == 0
    renamed = subprocess.run(
        ["git", "push", "origin", "feat/work:feat/renamed"], cwd=repo, capture_output=True, check=False
    )
    assert renamed.returncode == 0


def test_any_network_push_address_gets_the_gate(repo: Path) -> None:
    _commit(repo, "one.txt")
    mirror = repo.parent / "mirror.git"
    subprocess.run(["git", "init", "--bare", "--quiet", str(mirror)], check=True)
    network_address = _git(repo, "remote", "get-url", "origin")
    _git(repo, "remote", "set-url", "--push", "origin", str(mirror))
    _git(repo, "remote", "set-url", "--add", "--push", "origin", network_address)
    assert _push(repo).returncode != 0


def test_a_push_with_no_base_branch_still_needs_a_review(repo: Path) -> None:
    head = _commit(repo, "one.txt")
    _git(repo, "branch", "-D", "main")
    _git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    refused = _push(repo)
    assert refused.returncode != 0, refused.stderr
    assert f"git log -p {head} --not --remotes=origin" in refused.stderr


def test_a_late_pass_for_an_older_commit_keeps_newer_findings(repo: Path) -> None:
    _commit(repo, "one.txt")
    older = _marker(_push(repo).stderr, 0)
    _commit(repo, "two.txt")
    _subagent_stops(f"newer-finding\n{_marker(_push(repo).stderr, 1)}")
    _subagent_stops(older)
    assert "newer-finding" in _push(repo).stderr


def test_an_unpushed_local_main_does_not_count_as_reviewed(repo: Path) -> None:
    _git(repo, "checkout", "--quiet", "main")
    head = _commit(repo, "on-main.txt")
    _git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    _git(repo, "checkout", "--quiet", "-B", "feat/work")
    refused = _push(repo)
    assert refused.returncode != 0, refused.stderr
    assert f"git log -p {head} --not --remotes=origin" in refused.stderr


def test_a_commit_held_only_by_a_scratch_remote_is_not_reviewed(repo: Path) -> None:
    mirror = repo.parent / "mirror.git"
    subprocess.run(["git", "init", "--bare", "--quiet", str(mirror)], check=True)
    _git(repo, "remote", "add", "backup", str(mirror))
    head = _commit(repo, "one.txt")
    _git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    _git(repo, "branch", "-f", "main", "HEAD")
    assert _push(repo, "backup").returncode == 0
    _git(repo, "fetch", "--quiet", "backup")
    refused = _push(repo)
    assert refused.returncode != 0, refused.stderr
    assert f"git log -p {head} --not --remotes=origin" in refused.stderr


def test_tracking_refs_of_a_remote_fetched_from_this_machine_are_not_reviewed(repo: Path) -> None:
    head = _commit(repo, "one.txt")
    mirror = repo.parent / "mirror.git"
    subprocess.run(["git", "init", "--bare", "--quiet", str(mirror)], check=True)
    network_address = _git(repo, "remote", "get-url", "origin")
    _git(repo, "remote", "set-url", "origin", str(mirror))
    _git(repo, "remote", "set-url", "--push", "origin", network_address)
    _git(repo, "update-ref", "refs/remotes/origin/main", head)
    _git(repo, "branch", "-f", "main", "HEAD")
    assert _push(repo).returncode != 0


def test_tracking_refs_moved_by_a_push_to_this_machine_are_not_reviewed(repo: Path) -> None:
    head = _commit(repo, "one.txt")
    mirror = repo.parent / "mirror.git"
    subprocess.run(["git", "init", "--bare", "--quiet", str(mirror)], check=True)
    _git(repo, "remote", "add", "split", _git(repo, "remote", "get-url", "origin"))
    _git(repo, "remote", "set-url", "--push", "split", str(mirror))
    _git(repo, "branch", "-f", "main", "HEAD")
    _git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    assert _push(repo, "split").returncode == 0
    refused = _push(repo)
    assert refused.returncode != 0, refused.stderr
    assert f"git log -p {head} --not --remotes=origin" in refused.stderr


def test_a_remote_that_also_pushes_to_a_server_keeps_its_history(repo: Path) -> None:
    mirror = repo.parent / "mirror.git"
    subprocess.run(["git", "init", "--bare", "--quiet", str(mirror)], check=True)
    network_address = _git(repo, "remote", "get-url", "origin")
    _git(repo, "remote", "set-url", "--push", "origin", network_address)
    _git(repo, "remote", "set-url", "--add", "--push", "origin", str(mirror))
    pushed = _push(repo)
    assert pushed.returncode == 0, pushed.stderr


def test_a_deleted_local_push_folder_still_counts_as_local(repo: Path) -> None:
    _commit(repo, "one.txt")
    _git(repo, "remote", "add", "split", _git(repo, "remote", "get-url", "origin"))
    _git(repo, "remote", "set-url", "--push", "split", str(repo.parent / "gone.git"))
    _git(repo, "update-ref", "refs/remotes/split/main", "HEAD")
    _git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    _git(repo, "branch", "-f", "main", "HEAD")
    assert _push(repo).returncode != 0


def test_a_deleted_single_segment_local_push_folder_still_counts_as_local(repo: Path) -> None:
    _commit(repo, "one.txt")
    mirror = repo / "mirror.git"
    subprocess.run(["git", "init", "--bare", "--quiet", str(mirror)], check=True)
    _git(repo, "remote", "add", "split", _git(repo, "remote", "get-url", "origin"))
    _git(repo, "remote", "set-url", "--push", "split", "mirror.git")
    _git(repo, "branch", "-f", "main", "HEAD")
    _git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    assert _push(repo, "split").returncode == 0
    shutil.rmtree(mirror, onexc=lambda action, path, _: (os.chmod(path, 0o700), action(path)))
    assert _push(repo).returncode != 0


def test_a_local_repo_named_like_a_disabled_push_sentinel_still_needs_a_review(repo: Path) -> None:
    head = _commit(repo, "one.txt")
    sentinel_repo = repo / "no_push"
    subprocess.run(["git", "init", "--bare", "--quiet", str(sentinel_repo)], check=True)
    _git(repo, "remote", "add", "split", _git(repo, "remote", "get-url", "origin"))
    _git(repo, "remote", "set-url", "--push", "split", "no_push")
    assert _push(repo, "split").returncode != 0
    _git(repo, "update-ref", "refs/remotes/split/main", head)
    _git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    _git(repo, "branch", "-f", "main", "HEAD")
    assert _push(repo).returncode != 0


@pytest.mark.parametrize("disabled_push_address", ["no_push", "DISABLED"])
def test_history_fetched_over_the_network_counts_without_a_push_address(
    repo: Path, disabled_push_address: str
) -> None:
    head = _commit(repo, "one.txt")
    _git(repo, "remote", "add", "upstream", "https://example.invalid/upstream.git")
    _git(repo, "remote", "set-url", "--push", "upstream", disabled_push_address)
    _git(repo, "update-ref", "refs/remotes/upstream/main", head)
    _git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    _git(repo, "branch", "-f", "main", "HEAD")
    _git(repo, "config", "branch.main.remote", "upstream")
    _git(repo, "config", "branch.main.merge", "refs/heads/main")
    pushed = _push(repo)
    assert pushed.returncode == 0, pushed.stderr


def test_a_dash_prefixed_network_remote_is_still_reviewed(repo: Path) -> None:
    _commit(repo, "one.txt")
    network_address = _git(repo, "remote", "get-url", "origin")
    _git(repo, "remote", "add", "--", "-foo", network_address)
    refused = subprocess.run(
        ["git", "push", "--", "-foo", "feat/work"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert refused.returncode != 0, refused.stderr
    assert "REVIEW-VERDICT" in refused.stderr, refused.stderr


@pytest.mark.parametrize(
    ("address", "is_reviewed"),
    [
        ("[::2]:/path/to/remote.git", True),
        ("git@[::ffff:192.0.2.1]:/path/to/remote.git", True),
        ("//nas.invalid/share/repo.git", True),
        ("\\\\nas.invalid\\share\\repo.git", True),
        ("/\\nas.invalid/share/repo.git", True),
        ("\\/nas.invalid/share/repo.git", True),
        ("file://nas.invalid/share/repo.git", True),
        ("file:////nas.invalid/share/repo.git", True),
        ("file://\\nas.invalid\\share\\repo.git", True),
        ("file:///\\nas.invalid/share/repo.git", True),
        ("file:///\\nas.invalid\\share\\repo.git", True),
        ("file://C:/scratch/repo.git", False),
        ("file:///C:/scratch/repo.git", False),
        ("file:////localhost/C$/scratch/repo.git", False),
        ("file://\\localhost\\C$\\scratch\\repo.git", False),
        ("file:///\\localhost/C$/scratch/repo.git", False),
        ("//localhost/C$/scratch/repo.git", False),
        ("\\\\localhost\\C$\\scratch\\repo.git", False),
        ("\\\\localhost/C$/scratch/repo.git", False),
        ("/\\localhost\\C$\\scratch\\repo.git", False),
        ("//127.0.0.1/C$/scratch/repo.git", False),
        ("//LOCALHOST/C$/scratch/repo.git", False),
        ("//[::1]/C$/scratch/repo.git", False),
        ("\\\\[::1]\\C$\\scratch\\repo.git", False),
        ("file://LocalHost/C$/scratch/repo.git", False),
        ("file://127.0.0.1/C$/scratch/repo.git", False),
        ("file:////127.0.0.1/C$/scratch/repo.git", False),
        ("file://[::1]/C$/scratch/repo.git", False),
        ("file:////[::1]/C$/scratch/repo.git", False),
    ],
)
def test_only_a_file_address_on_another_machine_is_reviewed(
    repo: Path, address: str, is_reviewed: bool
) -> None:
    head = _commit(repo, "one.txt")
    line = f"refs/heads/feat/work {head} refs/heads/feat/work {'0' * 40}\n"
    checked = subprocess.run(
        [sys.executable, str(_GATE_SCRIPT), "check", "--stdin", "--remote", address],
        cwd=repo,
        input=line,
        capture_output=True,
        text=True,
        check=False,
    )
    assert (checked.returncode != 0) is is_reviewed, checked.stderr


@pytest.mark.parametrize(
    "report",
    [
        None,
        "looks fine",
        "REVIEW-VERDICT 0123456789abcdef " + "a" * 40 + " blocking=<count>",
        "REVIEW-VERDICT 0123456789abcdef " + "a" * 40 + " blocking=0\nstill reading",
    ],
)
def test_only_a_closing_marker_line_is_recorded(
    report: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    push_review_gate.record_review_report(report)
    assert not (tmp_path / ".claude").exists()


def _empty_tree(repo: Path) -> str:
    completed = subprocess.run(
        ["git", "hash-object", "-w", "-t", "tree", "--stdin"],
        cwd=repo,
        input="",
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout.strip()


def _claim(repo: Path, *parents: str, message: str = "claim") -> str:
    return _git(repo, "commit-tree", _empty_tree(repo), *parents, "-m", message)


def _is_pushed(repo: Path, source: str, target: str, *options: str) -> bool:
    completed = subprocess.run(
        ["git", "push", *options, "origin", f"{source}:{target}"],
        cwd=repo,
        capture_output=True,
        check=False,
    )
    return completed.returncode == 0


def test_an_empty_claim_and_its_renewal_are_allowed(repo: Path) -> None:
    first = _claim(repo)
    assert _is_pushed(repo, first, _CLAIM_REF)
    renewal = _claim(repo, message="renewed")
    assert _is_pushed(repo, renewal, _CLAIM_REF, f"--force-with-lease={_CLAIM_REF}:{first}")


def test_a_claim_with_a_parent_or_a_file_is_refused(repo: Path) -> None:
    assert not _is_pushed(repo, _claim(repo, "-p", "HEAD"), _CLAIM_REF)
    message = f"tree {_empty_tree(repo)}\nauthor nobody"
    with_file = _git(repo, "commit-tree", "HEAD^{tree}", "-m", message)
    assert not _is_pushed(repo, with_file, _CLAIM_REF)


@pytest.mark.parametrize(
    "target",
    ["refs/heads/main", "refs/heads/feat/other", "refs/tags/v1", "refs/heads/claude/pre-pr-claims/x"],
)
def test_an_empty_commit_elsewhere_is_refused(repo: Path, target: str) -> None:
    assert not _is_pushed(repo, _claim(repo), target, "--force")


def test_a_replace_ref_cannot_dress_a_commit_as_empty(repo: Path) -> None:
    commit = _commit(repo, "secret.txt")
    _git(repo, "replace", commit, _claim(repo))
    assert not _is_pushed(repo, commit, _CLAIM_REF)


def test_a_graft_cannot_send_files_behind_an_empty_claim(repo: Path) -> None:
    secret_commit = _commit(repo, "secret.txt")
    claim = _claim(repo)
    grafts = repo / ".git" / "info" / "grafts"
    grafts.write_text(f"{claim} {secret_commit}\n", encoding="utf-8", newline="\n")
    assert not _is_pushed(repo, claim, _CLAIM_REF)


def test_a_shallow_file_cannot_hide_the_parent_of_a_claim(repo: Path) -> None:
    claim = _claim(repo, "-p", _commit(repo, "secret.txt"))
    (repo / ".git" / "shallow").write_text(f"{claim}\n", encoding="utf-8", newline="\n")
    assert not _is_pushed(repo, claim, _CLAIM_REF)


def test_an_annotated_tag_of_a_claim_is_refused(repo: Path) -> None:
    _git(repo, "tag", "--annotate", "--message", "notes", "claim-tag", _claim(repo))
    head = _git(repo, "rev-parse", "claim-tag")
    line = f"refs/tags/claim-tag {head} {_CLAIM_REF} {'0' * 40}\n"
    checked = subprocess.run(
        [sys.executable, str(_GATE_SCRIPT), "check", "--stdin", "--remote", "origin"],
        cwd=repo,
        input=line,
        capture_output=True,
        text=True,
        check=False,
    )
    assert checked.returncode != 0, checked.stderr


def _result_commit(repo: Path, text_by_name: dict[str, str], *parents: str, message: str = "result") -> str:
    all_entries = []
    for each_name, each_text in text_by_name.items():
        scratch = repo.parent / "result.scratch"
        scratch.write_text(each_text, encoding="utf-8", newline="\n")
        blob = _git(repo, "hash-object", "-w", str(scratch))
        all_entries.append(f"100644 blob {blob}\t{each_name}\n")
    made_tree = subprocess.run(
        ["git", "mktree"], cwd=repo, input="".join(all_entries).encode(), capture_output=True, check=True
    )
    return _git(repo, "commit-tree", made_tree.stdout.decode().strip(), *parents, "-m", message)


def _is_allowed_by_stdin_check(repo: Path, commit: str, target: str) -> bool:
    checked = subprocess.run(
        [sys.executable, str(_GATE_SCRIPT), "check", "--stdin", "--remote", "origin"],
        cwd=repo,
        input=f"HEAD {commit} {target} {'0' * 40}\n",
        capture_output=True,
        text=True,
        check=False,
    )
    return checked.returncode == 0


@pytest.mark.parametrize(
    ("name", "target"),
    [(_RECORD_NAME, _RECORD_REF), ("findings.md", "refs/heads/claude/pre-pr-findings/fix-x")],
)
def test_a_review_result_and_its_rerun_need_no_review(repo: Path, name: str, target: str) -> None:
    first = _result_commit(repo, {name: "one\n"})
    assert _is_pushed(repo, first, target)
    rerun = _result_commit(repo, {name: "two\n"}, "-p", first)
    assert _is_pushed(repo, rerun, target)
    assert not (repo.parent / "home" / ".claude" / "push-review").exists()


def test_only_a_lone_review_result_skips_the_cleanup_record(repo: Path) -> None:
    long_result = {_RECORD_NAME: "line\n" * 500}
    first = _result_commit(repo, long_result)
    rerun = _result_commit(repo, {_RECORD_NAME: "other\n" * 500}, "-p", first)
    with_work = _result_commit(repo, long_result, "-p", "main")
    all_codes = [
        subprocess.run(
            [sys.executable, str(_GATE_SCRIPT), "check", "--base", base]
            + ["--commit", commit, "--remote-ref", target],
            cwd=repo,
            capture_output=True,
            check=False,
        ).returncode
        for commit, base, target in (
            (rerun, first, _RECORD_REF),
            (rerun, first, "refs/heads/feat/other"),
            (with_work, "main", _RECORD_REF),
        )
    ]
    assert all_codes == [0, 1, 1]


@pytest.mark.parametrize(
    "text_by_name",
    [{_RECORD_NAME: "one\n", "work.py": "work\n"}, {"findings.md": "one\n"}, {f"{_RECORD_NAME} ": "one\n"}],
)
def test_other_files_on_a_record_branch_are_refused(repo: Path, text_by_name: dict[str, str]) -> None:
    assert not _is_pushed(repo, _result_commit(repo, text_by_name), _RECORD_REF)


@pytest.mark.parametrize("target", ["refs/heads/main", "refs/heads/feat/other", "refs/heads/claude/pre-pr-records/x"])
def test_a_review_result_sent_elsewhere_is_refused(repo: Path, target: str) -> None:
    assert not _is_pushed(repo, _result_commit(repo, {_RECORD_NAME: "one\n"}), target, "--force")


@pytest.mark.parametrize("hiding_file", ["", "shallow", "info/grafts"])
def test_older_files_cannot_ride_along_with_a_review_result(repo: Path, hiding_file: str) -> None:
    older = _commit(repo, "secret.txt")
    all_parents = () if hiding_file == "info/grafts" else ("-p", older)
    result = _result_commit(repo, {_RECORD_NAME: "one\n"}, *all_parents)
    if hiding_file:
        line = f"{result} {older}\n" if hiding_file == "info/grafts" else f"{result}\n"
        (repo / ".git" / hiding_file).write_text(line, encoding="utf-8", newline="\n")
    assert not _is_allowed_by_stdin_check(repo, result, _RECORD_REF)


def test_a_message_cannot_name_the_hidden_parent_of_a_review_result(repo: Path) -> None:
    older = _commit(repo, "secret.txt")
    result = _result_commit(repo, {_RECORD_NAME: "one\n"}, "-p", older, message=f"result\rcommit {older}")
    (repo / ".git" / "shallow").write_text(f"{result}\n", encoding="utf-8", newline="\n")
    assert not _is_allowed_by_stdin_check(repo, result, _RECORD_REF)


@pytest.mark.parametrize("encoding", ["UTF-16LE", "UTF-16", "IBM037"])
def test_a_commit_encoding_cannot_hide_other_files(repo: Path, encoding: str) -> None:
    plain = _result_commit(repo, {"work.py": "work\n"})
    header, message = _git(repo, "cat-file", "commit", plain).split("\n\n", 1)
    encoded = subprocess.run(
        ["git", "hash-object", "-t", "commit", "-w", "--stdin"],
        cwd=repo,
        input=f"{header}\nencoding {encoding}\n\n{message}\n".encode(),
        capture_output=True,
        check=True,
    )
    assert not _is_allowed_by_stdin_check(repo, encoded.stdout.decode().strip(), _RECORD_REF)


def _unreviewed_log(repo: Path) -> str:
    return (repo.parent / "home" / ".claude" / "push-review" / "unreviewed.log").read_text(encoding="utf-8")


def test_the_same_push_goes_through_on_its_second_try_and_a_new_commit_starts_over(repo: Path) -> None:
    commit = _commit(repo, "one.txt")
    refused = _push(repo)
    assert refused.returncode != 0
    assert "run the same push again" in refused.stderr
    assert f"CLAUDE_REVIEW_GATE_BYPASS={commit} git push" in refused.stderr
    repeated = _push(repo)
    assert repeated.returncode == 0, repeated.stderr
    assert "without a passing review (second try)" in repeated.stderr
    assert f"second try: {commit} to origin refs/heads/feat/work" in _unreviewed_log(repo)
    _commit(repo, "two.txt")
    assert _push(repo).returncode != 0


def test_a_first_push_goes_through_only_when_the_flag_names_its_commit(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commit = _commit(repo, "one.txt")
    monkeypatch.setenv("CLAUDE_REVIEW_GATE_BYPASS", commit[:12])
    flagged = _push(repo)
    assert flagged.returncode == 0, flagged.stderr
    assert f"bypass flag: {commit}" in _unreviewed_log(repo)
    _commit(repo, "two.txt")
    assert _push(repo).returncode != 0
    monkeypatch.setenv("CLAUDE_REVIEW_GATE_BYPASS", _commit(repo, "three.txt")[:6])
    assert _push(repo).returncode != 0


def test_a_second_try_for_another_branch_or_remote_is_refused(repo: Path) -> None:
    _commit(repo, "one.txt")
    other = repo.parent / "other.git"
    subprocess.run(["git", "init", "--bare", "--quiet", str(other)], check=True)
    _git(repo, "remote", "add", "other", f"example.invalid:{other.as_posix()}")
    assert _push(repo).returncode != 0
    assert _push(repo, "other").returncode != 0
    assert not _is_pushed(repo, "feat/work", "feat/renamed")
    assert _push(repo).returncode == 0


def test_one_push_to_two_addresses_does_not_count_as_two_tries(repo: Path) -> None:
    _commit(repo, "one.txt")
    second = repo.parent / "second.git"
    subprocess.run(["git", "init", "--bare", "--quiet", str(second)], check=True)
    first_address = _git(repo, "remote", "get-url", "origin")
    for each_address in (first_address, f"example.invalid:{second.as_posix()}"):
        _git(repo, "remote", "set-url", "--add", "--push", "origin", each_address)
    assert _push(repo).returncode != 0
    assert _push(repo).returncode != 0
    assert _git(second, "for-each-ref") == ""


def test_blocking_findings_are_shown_once_before_a_second_try_passes(repo: Path) -> None:
    _commit(repo, "one.txt")
    refused = _push(repo)
    _subagent_stops(f"old-finding\n{_marker(refused.stderr, 1)}")
    shown = _push(repo)
    assert shown.returncode != 0
    assert "old-finding" in shown.stderr
    assert _push(repo).returncode == 0


def test_a_login_in_a_typed_address_stays_out_of_the_log(repo: Path) -> None:
    commit = _commit(repo, "one.txt")
    address = "https://user:p@ss@host.invalid/x.git"
    checked = subprocess.run(
        [sys.executable, str(_GATE_SCRIPT), "check", "--stdin", "--remote", address],
        cwd=repo,
        env={**os.environ, "CLAUDE_REVIEW_GATE_BYPASS": commit},
        input=f"HEAD {commit} refs/heads/feat/work {'0' * 40}\n",
        capture_output=True,
        text=True,
        check=False,
    )
    assert "to https://host.invalid/x.git refs/heads/feat/work" in _unreviewed_log(repo)
    assert "ss@" not in checked.stderr


def test_git_helpers_pass_timeout_and_replace_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    all_recorded_calls: list[dict[str, object]] = []

    def _recording_run(
        command: list[str], **all_kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        all_recorded_calls.append(all_kwargs)
        return subprocess.CompletedProcess(command, 0, "ok\n", "")

    monkeypatch.setattr(push_review_gate.subprocess, "run", _recording_run)
    assert push_review_gate._git(tmp_path, "status") == "ok"
    assert push_review_gate._remote_addresses(tmp_path, "origin") == ["ok"]
    expected_timeout = push_review_gate.GIT_TIMEOUT_SECONDS
    assert all(each_call.get("timeout") == expected_timeout for each_call in all_recorded_calls)
    assert all(each_call.get("errors") == "replace" for each_call in all_recorded_calls)


@pytest.mark.parametrize(
    ("trigger_arg", "remote_arg"),
    [
        ("--git-common-dir", "origin"),
        ("get-url", "origin"),
        ("get-url", "https://user:p@ss@host.invalid/x.git"),
    ],
)
def test_review_gate_fails_closed_without_traceback_on_git_timeout(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    trigger_arg: str,
    remote_arg: str,
) -> None:
    commit = _commit(repo, "timeout.txt")
    original_run = subprocess.run

    def _timeout_on_review_git(
        command: list[str], *all_args: object, **all_kwargs: object
    ) -> object:
        if isinstance(command, list) and trigger_arg in command:
            raise subprocess.TimeoutExpired(command, 15)
        return original_run(command, *all_args, **all_kwargs)

    monkeypatch.setattr(push_review_gate.subprocess, "run", _timeout_on_review_git)
    stdin_payload = f"refs/heads/feat/work {commit} refs/heads/feat/work {'0' * 40}\n".encode()
    exit_code = cleanup_push_gate.run_pre_push_gate(
        stdin_payload, [remote_arg], repo_dir=repo, all_environment={"CLAUDECODE": "1"}
    )
    stderr = capsys.readouterr().err
    assert exit_code == 1
    assert "timed out" in stderr
    assert "Traceback" not in stderr
    assert "p@ss" not in stderr
    assert len(stderr.strip().splitlines()) == 1
