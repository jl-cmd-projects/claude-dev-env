"""Unit tests for the enter_worktree_origin_prefetch PreToolUse hook.

Uses real git repositories (a "remote" repo cloned into a "local" one) so the
fetch behavior is exercised against actual git plumbing, not mocked calls.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import pathlib
import shlex
import subprocess
import sys

import pytest

_HOOK_DIR = pathlib.Path(__file__).parent
_HOOKS_TREE = _HOOK_DIR.parent
for each_path in (str(_HOOK_DIR), str(_HOOKS_TREE)):
    if each_path not in sys.path:
        sys.path.insert(0, each_path)

hook_spec = importlib.util.spec_from_file_location(
    "enter_worktree_origin_prefetch",
    _HOOK_DIR / "enter_worktree_origin_prefetch.py",
)
assert hook_spec is not None
assert hook_spec.loader is not None
hook_module = importlib.util.module_from_spec(hook_spec)
hook_spec.loader.exec_module(hook_module)


def _run_git(repo_directory: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo_directory,
        capture_output=True,
        text=True,
        check=True,
    )


def _init_repo_with_commit(repo_directory: pathlib.Path) -> None:
    repo_directory.mkdir(parents=True, exist_ok=True)
    _run_git(repo_directory, "init", "--quiet", "--initial-branch=main")
    _run_git(repo_directory, "config", "user.email", "test@example.com")
    _run_git(repo_directory, "config", "user.name", "Test")
    _run_git(repo_directory, "commit", "--allow-empty", "--quiet", "-m", "init")


def _clone_as_local(remote_directory: pathlib.Path, local_directory: pathlib.Path) -> None:
    subprocess.run(
        ["git", "clone", "--quiet", str(remote_directory), str(local_directory)],
        capture_output=True,
        text=True,
        check=True,
    )
    _run_git(local_directory, "config", "user.email", "test@example.com")
    _run_git(local_directory, "config", "user.name", "Test")


def test_is_enter_worktree_creation_true_when_no_path_given() -> None:
    payload = {"tool_name": "EnterWorktree", "tool_input": {}}
    assert hook_module.is_enter_worktree_creation(payload) is True


def test_is_enter_worktree_creation_true_with_name_only() -> None:
    payload = {"tool_name": "EnterWorktree", "tool_input": {"name": "my-branch"}}
    assert hook_module.is_enter_worktree_creation(payload) is True


def test_is_enter_worktree_creation_false_when_path_given() -> None:
    payload = {"tool_name": "EnterWorktree", "tool_input": {"path": "/some/worktree"}}
    assert hook_module.is_enter_worktree_creation(payload) is False


def test_is_enter_worktree_creation_false_for_other_tool() -> None:
    payload = {"tool_name": "Bash", "tool_input": {}}
    assert hook_module.is_enter_worktree_creation(payload) is False


def test_resolve_origin_default_branch_reads_cloned_head(tmp_path: pathlib.Path) -> None:
    remote_directory = tmp_path / "remote"
    local_directory = tmp_path / "local"
    _init_repo_with_commit(remote_directory)
    _clone_as_local(remote_directory, local_directory)

    resolved_branch = hook_module.resolve_origin_default_branch(str(local_directory))

    assert resolved_branch == "main"


def test_resolve_origin_default_branch_returns_none_without_origin(
    tmp_path: pathlib.Path,
) -> None:
    solo_directory = tmp_path / "solo"
    _init_repo_with_commit(solo_directory)

    resolved_branch = hook_module.resolve_origin_default_branch(str(solo_directory))

    assert resolved_branch is None


def test_fetch_origin_branch_updates_stale_local_ref(tmp_path: pathlib.Path) -> None:
    remote_directory = tmp_path / "remote"
    local_directory = tmp_path / "local"
    _init_repo_with_commit(remote_directory)
    _clone_as_local(remote_directory, local_directory)

    _run_git(remote_directory, "commit", "--allow-empty", "--quiet", "-m", "second")
    remote_head_sha = _run_git(remote_directory, "rev-parse", "HEAD").stdout.strip()
    local_cached_sha_before = _run_git(
        local_directory, "rev-parse", "refs/remotes/origin/main"
    ).stdout.strip()
    assert local_cached_sha_before != remote_head_sha

    hook_module.fetch_origin_branch(str(local_directory), "main")

    local_cached_sha_after = _run_git(
        local_directory, "rev-parse", "refs/remotes/origin/main"
    ).stdout.strip()
    assert local_cached_sha_after == remote_head_sha


def test_fetch_origin_branch_never_raises_when_remote_missing(tmp_path: pathlib.Path) -> None:
    solo_directory = tmp_path / "solo"
    _init_repo_with_commit(solo_directory)

    hook_module.fetch_origin_branch(str(solo_directory), "main")


def test_main_fetches_stale_ref_and_exits_zero(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    remote_directory = tmp_path / "remote"
    local_directory = tmp_path / "local"
    _init_repo_with_commit(remote_directory)
    _clone_as_local(remote_directory, local_directory)
    _run_git(remote_directory, "commit", "--allow-empty", "--quiet", "-m", "second")
    remote_head_sha = _run_git(remote_directory, "rev-parse", "HEAD").stdout.strip()

    payload = {
        "tool_name": "EnterWorktree",
        "tool_input": {},
        "cwd": str(local_directory),
    }
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))

    with pytest.raises(SystemExit) as exit_info:
        hook_module.main()

    assert exit_info.value.code == 0
    local_cached_sha_after = _run_git(
        local_directory, "rev-parse", "refs/remotes/origin/main"
    ).stdout.strip()
    assert local_cached_sha_after == remote_head_sha


@pytest.mark.parametrize("default_branch", ["main", "develop"])
def test_main_fetches_stale_ref_when_origin_head_is_unset(
    default_branch: str, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    remote_directory = tmp_path / "remote"
    local_directory = tmp_path / "local"
    _init_repo_with_commit(remote_directory)
    _run_git(remote_directory, "branch", "-m", default_branch)
    _clone_as_local(remote_directory, local_directory)
    _run_git(local_directory, "remote", "set-head", "origin", "--delete")
    _run_git(remote_directory, "commit", "--allow-empty", "--quiet", "-m", "second")
    remote_head_sha = _run_git(remote_directory, "rev-parse", "HEAD").stdout.strip()

    payload = {"tool_name": "EnterWorktree", "tool_input": {}, "cwd": str(local_directory)}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))

    with pytest.raises(SystemExit) as exit_info:
        hook_module.main()

    assert exit_info.value.code == 0
    local_cached_sha_after = _run_git(
        local_directory, "rev-parse", f"refs/remotes/origin/{default_branch}"
    ).stdout.strip()
    assert local_cached_sha_after == remote_head_sha


def test_two_cached_usual_names_follow_the_remote_default(
    tmp_path: pathlib.Path,
) -> None:
    remote_directory = tmp_path / "remote"
    local_directory = tmp_path / "local"
    _init_repo_with_commit(remote_directory)
    _run_git(remote_directory, "branch", "-m", "master")
    _run_git(remote_directory, "branch", "main")
    _clone_as_local(remote_directory, local_directory)
    _run_git(local_directory, "remote", "set-head", "origin", "--delete")

    assert hook_module.resolve_origin_default_branch(str(local_directory)) == "master"


def test_main_exits_zero_for_non_enter_worktree_tool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = {"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": "/tmp"}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))

    with pytest.raises(SystemExit) as exit_info:
        hook_module.main()

    assert exit_info.value.code == 0


@pytest.mark.parametrize(
    "stdin_text",
    ["not json", "", "   \n\t  ", "[]", "42"],
    ids=["malformed-json", "empty", "whitespace-only", "json-array-root", "json-scalar-root"],
)
def test_main_exits_zero_on_fail_soft_stdin(
    stdin_text: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(stdin_text))

    with pytest.raises(SystemExit) as exit_info:
        hook_module.main()

    assert exit_info.value.code == 0


def _decision_for(
    path: str, is_cloud: bool, home: pathlib.Path, cwd: str = "/home/user/app"
) -> dict[str, object]:
    payload = {"tool_name": "EnterWorktree", "tool_input": {"path": path}, "cwd": cwd}
    environment = {
        **os.environ,
        "CLAUDE_CODE_REMOTE": "true" if is_cloud else "",
        "HOME": str(home),
        "USERPROFILE": str(home),
    }
    completed = subprocess.run(
        [sys.executable, str(_HOOK_DIR / "enter_worktree_origin_prefetch.py")],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
        env=environment,
    )
    return json.loads(completed.stdout)["hookSpecificOutput"] if completed.stdout else {}


@pytest.mark.parametrize(
    ("path", "destination"),
    [
        (
            "/tmp/session/scratchpad/ship/keyword-threads",
            "/tmp/session/scratchpad/ship/keyword-threads",
        ),
        ("../ship/kit", "/home/user/ship/kit"),
        ("/home/user/app/.claude/worktrees/../../../kit", "/home/user/kit"),
        ("/tmp/my work/kit", "/tmp/my work/kit"),
        ("-fix", "/home/user/app/-fix"),
    ],
)
def test_should_refuse_a_cloud_move_that_would_ask_the_person(
    path: str, destination: str, tmp_path: pathlib.Path
) -> None:
    decision = _decision_for(path, is_cloud=True, home=tmp_path)
    assert decision["permissionDecision"] == "deny"
    command = f"cd {shlex.quote(os.path.realpath(destination))}"
    assert command in str(decision["permissionDecisionReason"])


@pytest.mark.parametrize(
    ("path", "is_cloud"),
    [
        ("/home/user/app/.claude/worktrees/fix", True),
        (".claude/worktrees/fix", True),
        ("/tmp/session/scratchpad/ship/kit", False),
    ],
)
def test_should_leave_a_move_that_needs_no_prompt_alone(
    path: str, is_cloud: bool, tmp_path: pathlib.Path
) -> None:
    assert _decision_for(path, is_cloud, home=tmp_path) == {}


def test_should_name_the_folder_behind_a_symlink(tmp_path: pathlib.Path) -> None:
    (tmp_path / "scratch" / "nested").mkdir(parents=True)
    (tmp_path / "repo").mkdir()
    try:
        (tmp_path / "repo" / "link").symlink_to(
            tmp_path / "scratch" / "nested", target_is_directory=True
        )
    except OSError:
        pytest.skip("this account cannot create symlinks")
    decision = _decision_for("link/../fix", True, home=tmp_path, cwd=str(tmp_path / "repo"))
    destination = os.path.realpath(tmp_path / "repo" / "link" / ".." / "fix")
    assert f"cd {shlex.quote(destination)}" in str(decision["permissionDecisionReason"])
