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


def _commit_pass(repo_dir: Path, fake_home: Path, line_count: int, refusal: str, seconds: str) -> None:
    trailer = refusal.partition("\nLean-pass: ")[2].partition(" <seconds")[0]
    message = f"cut\n\nLean-pass: {trailer} {seconds}\n\nCo-Authored-By: Agent" if seconds else "write"
    (repo_dir / "feature.py").write_text("".join(f"item_{each} = {each}\n" for each in range(line_count)), encoding="utf-8")
    _run_git(repo_dir, "commit", "--quiet", "--allow-empty", "-am", message)
    assert _write_record(repo_dir, fake_home, *_FULL_RECORD).returncode == 0
    if seconds:
        reply = refusal.replace("<commit you leave>", _run_git(repo_dir, "rev-parse", "HEAD"))
        subprocess.run(
            [sys.executable, str(_HOOKS_DIR / "lifecycle" / "push_review_record.py")],
            input=json.dumps({"last_assistant_message": f"{reply}\n```\n"}), text=True, check=True,
            env={**os.environ, "HOME": str(fake_home), "USERPROFILE": str(fake_home)},
        )


def _lean_refusal(repo_dir: Path, fake_home: Path) -> str:
    denied = _run_hook("git push", repo_dir, fake_home)
    return denied["hookSpecificOutput"]["permissionDecisionReason"] if denied else ""


def _walk_lean_passes(repo_dir: Path, fake_home: Path, all_steps: tuple[tuple[int, str, str], ...]) -> None:
    refusal = ""
    for line_count, seconds, expected in all_steps:
        _commit_pass(repo_dir, fake_home, line_count, refusal, seconds)
        refusal = _lean_refusal(repo_dir, fake_home)
        assert expected in refusal and bool(expected) == bool(refusal), (line_count, refusal)


def test_large_push_needs_lean_passes_until_little_is_left_to_cut(tmp_path: Path) -> None:
    repo_dir = _repo_with_lines(_create_base_template(tmp_path / "template"), tmp_path / "large", 1)
    _walk_lean_passes(repo_dir, tmp_path, (
        (1000, "", "adds 1000 functional lines. No agent other than the author"),
        (1200, "4.0/2.0", "made it longer, from 1000 to 1200 lines"),
        (500, "4.0s / 2.0s", "from 1200 to 500 lines"),
        (300, ".5/.4", ""),
        (330, "", ""),
        (900, "", "grown from 300 to 900 lines"),
        (450, "none", "from 900 to 450 lines"),
        (440, "2.0/3.0", "slower, from 2.0 s to 3.0 s"),
        (430, "3.0/2.0", ""),
        (900, "", "grown from 430 to 900 lines"),
        (890, "0.04/0.09", ""),
    ))


def test_a_pass_with_no_change_ends_the_loop_and_survives_a_rebase_and_a_new_machine(tmp_path: Path) -> None:
    repo_dir = _repo_with_lines(_create_base_template(tmp_path / "template"), tmp_path / "large", 1)
    _walk_lean_passes(repo_dir, tmp_path, (
        (1000, "", "No agent"), (500, "none", "from 1000 to 500 lines"), (500, "none", ""),
    ))
    new_home = tmp_path / "new"
    _run_git(repo_dir, "rebase", "--quiet", "--force-rebase", "--keep-empty", "origin/main")
    assert _write_record(repo_dir, new_home, *_FULL_RECORD).returncode == 0
    assert "No agent" in _lean_refusal(repo_dir, new_home)
    _run_git(repo_dir, "push", "--quiet", "origin", "feat/work:claude/other")
    assert not _lean_refusal(repo_dir, new_home)
    assert _write_record(repo_dir, tmp_path, *_FULL_RECORD).returncode == 0
    _run_git(repo_dir, "checkout", "--quiet", "-b", "feat/upper")
    _walk_lean_passes(repo_dir, new_home, ((520, "", ""), (551, "", "grown from 500 to 551 lines")))


def test_squashed_passes_count_and_merged_ones_do_not(tmp_path: Path) -> None:
    repo_dir = _repo_with_lines(_create_base_template(tmp_path / "template"), tmp_path / "large", 1)
    _walk_lean_passes(repo_dir, tmp_path, (
        (1000, "", "No agent"), (850, "none", "to 850 lines"), (700, "none", "to 700 lines"), (600, "none", ""),
    ))
    all_messages = _run_git(repo_dir, "log", "--reverse", "--format=%B", "origin/main..")
    cleaned = _run_git(repo_dir, "rev-parse", "HEAD")
    _run_git(repo_dir, "reset", "--quiet", "--soft", "origin/main")
    _run_git(repo_dir, "commit", "--quiet", "-m", all_messages)
    assert _write_record(repo_dir, tmp_path, *_FULL_RECORD).returncode == 0
    assert not _lean_refusal(repo_dir, tmp_path)
    finished_path = tmp_path / ".claude" / "cleanup-full-mode" / "finished-lean-passes"
    finished = finished_path.read_text(encoding="utf-8")
    all_starts = [each_line.split()[0] for each_line in finished.splitlines()]
    finished_path.write_text("".join(f"{each_start} {'f' * 40}\n" for each_start in all_starts), encoding="utf-8")
    assert not _lean_refusal(repo_dir, tmp_path)
    finished_path.write_text(finished, encoding="utf-8")
    _commit_pass(repo_dir, tmp_path, 700, "", "")
    _run_git(repo_dir, "reset", "--quiet", "--soft", "origin/main")
    _run_git(repo_dir, "commit", "--quiet", "-m", all_messages)
    assert _write_record(repo_dir, tmp_path, *_FULL_RECORD).returncode == 0
    assert "grown from 600 to 700 lines" in _lean_refusal(repo_dir, tmp_path)
    _run_git(repo_dir, "reset", "--quiet", "--hard", cleaned)
    squashed = _run_git(repo_dir, "commit-tree", "HEAD^{tree}", "-p", "origin/main", "-m", "squash merged")
    _run_git(repo_dir, "push", "--quiet", "origin", f"{squashed}:main")
    _run_git(repo_dir, "merge", "--quiet", "--no-edit", "origin/main")
    _walk_lean_passes(repo_dir, tmp_path, ((1140, "", "grown from 0 to 540 lines"),))


def test_a_typed_pass_line_needs_an_agent_and_three_longer_passes_end(tmp_path: Path) -> None:
    repo_dir = _repo_with_lines(_create_base_template(tmp_path / "template"), tmp_path / "large", 800)
    _run_git(repo_dir, "commit", "--quiet", "--amend", "-m", f"write\n\nLean-pass: {'a' * 40} 800 none")
    _run_git(repo_dir, "push", "--quiet", "origin", "HEAD:refs/heads/claude/cloud-ci-x")
    _walk_lean_passes(repo_dir, tmp_path, (
        (1000, "", "No agent"), (1200, "none", "longer"), (1400, "none", "longer"), (1600, "none", ""),
    ))


def test_record_pass_command_is_only_for_runtimes_without_subagent_hooks(tmp_path: Path) -> None:
    marker = f"LEAN-PASS {'b' * 40} {'c' * 40}"
    for agent_flag, line, exit_code in (("1", marker, 1), ("", "cut it all", 1), ("", marker, 0)):
        completed = subprocess.run(
            [sys.executable, str(_GATE_SCRIPT), "record-pass", line], capture_output=True, check=False,
            env={**os.environ, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path), "CLAUDECODE": agent_flag},
        )
        assert completed.returncode == exit_code
    finished_path = tmp_path / ".claude" / "cleanup-full-mode" / "finished-lean-passes"
    assert finished_path.read_text(encoding="utf-8") == f"{'b' * 40} {'c' * 40}\n"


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

    _walk_lean_passes(large_repo, fake_home, ((201, "", "No agent"), (201, "none", "")))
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
