"""User-based end-to-end tests for the global two-tier cleanup push gate."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

_HOOKS_DIR = Path(__file__).resolve().parent.parent
if str(_HOOKS_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOKS_DIR))

from blocking import cleanup_push_command_gate

_GATE_SCRIPT = _HOOKS_DIR / "git-hooks" / "cleanup_push_gate.py"
_FULL_RECORD = (
    "--mode", "full-mode", "--lanes", "speed-focused,cleanup-focused", "--pass1-summary", "speed pass",
    "--pass2-summary", "trim pass", "--parity-verified", "--mutation-verified",
)


def _run_git(repo_dir: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ["git", *arguments],
        cwd=repo_dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return completed.stdout.strip()


def _create_base_template(template_root: Path) -> Path:
    bare_dir = template_root / "remote.git"
    subprocess.run(["git", "init", "--bare", "--quiet", str(bare_dir)], check=True)
    repo_dir = template_root / "repo"
    repo_dir.mkdir()
    _run_git(repo_dir, "init", "--initial-branch=main", "--quiet")
    _run_git(repo_dir, "config", "user.email", "test@example.invalid")
    _run_git(repo_dir, "config", "user.name", "Hook Test")
    _run_git(repo_dir, "remote", "add", "origin", str(bare_dir))
    (repo_dir / "base.py").write_text("BASE = 1\n", encoding="utf-8")
    _run_git(repo_dir, "add", "base.py")
    _run_git(repo_dir, "commit", "--quiet", "-m", "base")
    _run_git(repo_dir, "push", "--quiet", "-u", "origin", "main")
    _run_git(repo_dir, "checkout", "--quiet", "-b", "feat/work")
    return template_root


def _repo_with_lines(template_root: Path, case_dir: Path, line_count: int) -> Path:
    bare_dir = case_dir / "remote.git"
    repo_dir = case_dir / "repo"
    shutil.copytree(template_root / "remote.git", bare_dir)
    shutil.copytree(template_root / "repo", repo_dir)
    config_path = repo_dir / ".git" / "config"
    config_path.write_text(
        config_path.read_text(encoding="utf-8").replace(
            str(template_root / "remote.git"), str(bare_dir)
        ),
        encoding="utf-8",
    )
    content = "".join(f"item_{index} = {index}\n" for index in range(line_count))
    (repo_dir / "feature.py").write_text(content, encoding="utf-8")
    _run_git(repo_dir, "add", "feature.py")
    _run_git(repo_dir, "commit", "--quiet", "-m", "feature")
    return repo_dir


def _run_hook(command: str, cwd: Path, fake_home: Path) -> dict[str, Any] | None:
    payload = json.dumps({"tool_name": "Bash", "cwd": str(cwd), "tool_input": {"command": command}})
    full_env = {**os.environ, "HOME": str(fake_home), "USERPROFILE": str(fake_home)}
    completed = subprocess.run(
        [sys.executable, str(Path(cleanup_push_command_gate.__file__).resolve())],
        input=payload,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=full_env,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    if not completed.stdout.strip():
        return None
    return json.loads(completed.stdout)


def _write_record(
    repo_dir: Path, fake_home: Path, *extra_args: str
) -> subprocess.CompletedProcess[str]:
    record_dir = fake_home / ".claude" / "cleanup-full-mode"
    return subprocess.run(
        [
            sys.executable,
            str(_GATE_SCRIPT),
            "write-record",
            "--repo",
            str(repo_dir),
            "--record-dir",
            str(record_dir),
            *extra_args,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _lean_refusal(repo_dir: Path, fake_home: Path) -> str:
    denied = _run_hook("git push origin feat/work", repo_dir, fake_home)
    return denied["hookSpecificOutput"]["permissionDecisionReason"] if denied else ""


def _finish_lean_pass(fake_home: Path, refusal: str, repo_dir: Path, seconds: str) -> None:
    marker = refusal.splitlines()[-1].replace("<commit you leave>", _run_git(repo_dir, "rev-parse", "HEAD"))
    subprocess.run(
        [sys.executable, str(_HOOKS_DIR / "lifecycle" / "push_review_record.py")],
        input=json.dumps({"last_assistant_message": "Cut it.\n" + marker.replace("<before>/<after>", seconds)}),
        env={**os.environ, "HOME": str(fake_home), "USERPROFILE": str(fake_home)},
        text=True, check=True,
    )


def _commit_lines(repo_dir: Path, line_count: int) -> None:
    (repo_dir / "feature.py").write_text("".join(f"item_{each} = {each}\n" for each in range(line_count)), encoding="utf-8")
    _run_git(repo_dir, "commit", "--quiet", "--allow-empty", "-am", f"{line_count} lines")


def test_large_push_needs_lean_passes_until_little_is_left_to_cut(tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    repo_dir = _repo_with_lines(_create_base_template(tmp_path / "template"), tmp_path / "large", 1000)
    assert _write_record(repo_dir, fake_home, *_FULL_RECORD).returncode == 0
    refusal = _lean_refusal(repo_dir, fake_home)
    assert "adds 1000 functional lines. No agent other than the author" in refusal
    for lines_left, seconds, expected in (
        (500, "4.0/2.0", "from 1000 to 500 lines"),
        (490, "2.0/3.0", "slower, from 2.0 s to 3.0 s"),
        (480, "3.0/2.0", ""),
    ):
        _commit_lines(repo_dir, lines_left)
        _finish_lean_pass(fake_home, refusal, repo_dir, seconds)
        refusal = _lean_refusal(repo_dir, fake_home)
        assert expected in refusal and bool(expected) == bool(refusal)
    for lines_now, expected in ((530, ""), (531, "grown from 480 to 531 lines")):
        _commit_lines(repo_dir, lines_now)
        refusal = _lean_refusal(repo_dir, fake_home)
        assert expected in refusal and bool(expected) == bool(refusal)
    _finish_lean_pass(fake_home, refusal, repo_dir, "none")
    assert not _lean_refusal(repo_dir, fake_home)


def test_a_new_machine_accepts_a_lean_pass_only_from_pushed_commits(tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    repo_dir = _repo_with_lines(_create_base_template(tmp_path / "template"), tmp_path / "large", 500)
    before = _run_git(repo_dir, "rev-parse", "HEAD")
    _commit_lines(repo_dir, 480)
    _run_git(repo_dir, "commit", "--quiet", "--amend", "-m", f"cut\n\nLean-pass-from: {before}")
    assert _write_record(repo_dir, fake_home, *_FULL_RECORD).returncode == 0
    assert "No agent other than the author" in _lean_refusal(repo_dir, fake_home)
    _run_git(repo_dir, "push", "--quiet", "origin", "feat/work")
    assert not _lean_refusal(repo_dir, fake_home)
    _commit_lines(repo_dir, 531)
    assert "grown from 480 to 531 lines" in _lean_refusal(repo_dir, fake_home)


def test_record_pass_command_is_only_for_runtimes_without_subagent_hooks(tmp_path: Path) -> None:
    marker = f"LEAN-PASS {'a' * 16} {'b' * 40} {'c' * 40} seconds=1/1"
    for agent_flag, line, exit_code in (("1", marker, 1), ("", "cut it all", 1), ("", marker, 0)):
        completed = subprocess.run(
            [sys.executable, str(_GATE_SCRIPT), "record-pass", line],
            env={**os.environ, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path), "CLAUDECODE": agent_flag},
            capture_output=True, check=False,
        )
        assert completed.returncode == exit_code
    assert [each_path.read_text(encoding="utf-8") for each_path in tmp_path.rglob("*.passes")] == [f"{marker}\n"]


def test_cleanup_push_gate_end_to_end_tiers_and_ops_app_wrapper(tmp_path: Path) -> None:
    template_root = _create_base_template(tmp_path / "template")
    fake_home = tmp_path / "home"
    fake_home.mkdir()

    small_repo = _repo_with_lines(template_root, tmp_path / "small", 100)
    assert _run_hook("git push origin feat/work", small_repo, fake_home) is None
    assert _run_hook(f'git -C "{small_repo}" push origin feat/work', tmp_path, fake_home) is None

    medium_repo = _repo_with_lines(template_root, tmp_path / "medium", 101)
    assert _run_hook("git status", medium_repo, fake_home) is None
    assert _run_hook("git push --dry-run origin feat/work", medium_repo, fake_home) is None
    denied_medium = _run_hook("git push --no-verify origin feat/work", medium_repo, fake_home)
    assert denied_medium is not None
    assert denied_medium["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "targeted-mode" in denied_medium["hookSpecificOutput"]["permissionDecisionReason"]
    denied_glued = _run_hook("git push --no-verify -on origin feat/work", medium_repo, fake_home)
    assert denied_glued is not None
    assert "targeted-mode" in denied_glued["hookSpecificOutput"]["permissionDecisionReason"]
    bad_record = _write_record(
        medium_repo,
        fake_home,
        "--mode",
        "targeted-mode",
        "--lanes",
        "cleanup-focused",
        "--pass1-summary",
        "trimmed only",
    )
    assert bad_record.returncode != 0
    ok_medium = _write_record(
        medium_repo,
        fake_home,
        "--mode",
        "targeted-mode",
        "--lanes",
        "speed-focused",
        "--pass1-summary",
        "trimmed loops",
    )
    assert ok_medium.returncode == 0, ok_medium.stderr
    assert _run_hook("git push --no-verify origin feat/work", medium_repo, fake_home) is None

    large_repo = _repo_with_lines(template_root, tmp_path / "large", 201)
    denied_workflow = _run_hook("gh workflow run push-as-app.yml", large_repo, fake_home)
    assert denied_workflow is not None
    assert denied_workflow["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "full-mode" in denied_workflow["hookSpecificOutput"]["permissionDecisionReason"]
    ops_wrapper = (
        "python .github/ci/job_listener_credentials.py run --app-id 5349794 "
        "--permission actions=write -- gh workflow run push-as-app.yml -f branch=feat/work"
    )
    denied_ops = _run_hook(ops_wrapper, large_repo, fake_home)
    assert denied_ops is not None
    assert "full-mode" in denied_ops["hookSpecificOutput"]["permissionDecisionReason"]
    denied_cd = _run_hook(f'cd "{large_repo}" && git push origin feat/work', tmp_path, fake_home)
    assert denied_cd is not None
    assert "full-mode" in denied_cd["hookSpecificOutput"]["permissionDecisionReason"]
    denied_dash_c = _run_hook(f'git -C "{large_repo}" push origin feat/work', tmp_path, fake_home)
    assert denied_dash_c is not None
    assert "full-mode" in denied_dash_c["hookSpecificOutput"]["permissionDecisionReason"]

    targeted_on_large = _write_record(
        large_repo,
        fake_home,
        "--mode",
        "targeted-mode",
        "--lanes",
        "speed-focused",
        "--pass1-summary",
        "speed only",
    )
    assert targeted_on_large.returncode == 0, targeted_on_large.stderr
    assert _run_hook(ops_wrapper, large_repo, fake_home) is not None

    ok_large = _write_record(large_repo, fake_home, *_FULL_RECORD)
    assert ok_large.returncode == 0, ok_large.stderr
    _finish_lean_pass(fake_home, _lean_refusal(large_repo, fake_home), large_repo, "none")
    assert _run_hook(f'git -C "{large_repo}" push origin feat/work', tmp_path, fake_home) is None
    assert _run_hook(ops_wrapper, large_repo, fake_home) is None

    log_path = fake_home / ".claude" / "logs" / "hook-blocks.log"
    assert log_path.is_file()
    assert "cleanup_push_command_gate.py" in log_path.read_text(encoding="utf-8")


def _run_dispatcher(tool_name: str, tool_input: dict[str, object], cwd: Path, fake_home: Path) -> dict[str, Any] | None:
    completed = subprocess.run(
        [sys.executable, str(_HOOKS_DIR / "blocking" / "bash_pre_tool_use_dispatcher.py")],
        input=json.dumps({"tool_name": tool_name, "cwd": str(cwd), "tool_input": tool_input}),
        capture_output=True, text=True, encoding="utf-8", env={**os.environ, "HOME": str(fake_home), "USERPROFILE": str(fake_home)}, check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout) if completed.stdout.strip() else None


def test_cleanup_push_gate_blocks_codex_shell_tools_via_dispatcher(tmp_path: Path) -> None:
    template_root = _create_base_template(tmp_path / "template")
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    medium_repo = _repo_with_lines(template_root, tmp_path / "medium", 101)
    push_cmd = "git push --no-verify origin feat/work"
    for tool_name, tool_input, cwd in (
        ("exec_command", {"cmd": push_cmd, "workdir": str(medium_repo)}, tmp_path),
        ("exec_command", {"cmd": push_cmd, "workdir": "medium/repo"}, tmp_path),
        ("shell_command", {"command": push_cmd}, medium_repo),
    ):
        denied = _run_dispatcher(tool_name, tool_input, cwd, fake_home)
        assert denied and denied["hookSpecificOutput"]["permissionDecision"] == "deny"
        assert "targeted-mode" in denied["hookSpecificOutput"]["permissionDecisionReason"]
    ok_medium = _write_record(medium_repo, fake_home, "--mode", "targeted-mode", "--lanes", "speed-focused", "--pass1-summary", "trimmed loops")
    assert ok_medium.returncode == 0, ok_medium.stderr
    assert _run_dispatcher("exec_command", {"cmd": push_cmd, "workdir": str(medium_repo)}, tmp_path, fake_home) is None
