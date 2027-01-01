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

import pytest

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
    if seconds:
        marker = f"{refusal.rstrip().rpartition(' <')[0]} {_run_git(repo_dir, 'rev-parse', 'HEAD^{tree}')}"
        subprocess.run(
            [sys.executable, str(_HOOKS_DIR / "lifecycle" / "push_review_record.py")],
            input=json.dumps({"last_assistant_message": f"{marker}**\r\n```\r\n"}), text=True, check=True,
            env={**os.environ, "HOME": str(fake_home), "USERPROFILE": str(fake_home)},
        )


def _lean_refusal(repo_dir: Path, fake_home: Path) -> str:
    assert _write_record(repo_dir, fake_home, *_FULL_RECORD).returncode == 0
    denied = _run_hook("git push", repo_dir, fake_home)
    return denied["hookSpecificOutput"]["permissionDecisionReason"] if denied else ""


def _walk_lean_passes(repo_dir: Path, fake_home: Path, all_steps: tuple[tuple[int, str, str], ...]) -> None:
    refusal = ""
    for line_count, seconds, expected in all_steps:
        _commit_pass(repo_dir, fake_home, line_count, refusal, seconds)
        refusal = _lean_refusal(repo_dir, fake_home)
        assert expected in refusal and bool(expected) == bool(refusal), (line_count, refusal)


def _squash(repo_dir: Path, message: str) -> None:
    _run_git(repo_dir, "reset", "--quiet", "--soft", "origin/main")
    _run_git(repo_dir, "commit", "--quiet", "-m", message)


@pytest.fixture
def repo_dir(tmp_path: Path) -> Path:
    return _repo_with_lines(_create_base_template(tmp_path / "template"), tmp_path / "large", 1)


def test_large_push_needs_lean_passes_until_little_is_left_to_cut(repo_dir: Path, tmp_path: Path) -> None:
    _walk_lean_passes(repo_dir, tmp_path, (
        (5000, "", "adds 5000 functional lines. No agent other than the author"),
        (5600, "4.0/2.0", "made it longer, from 5000 to 5600 lines"),
        (2001, "4.0s / 2.0s", "from 5600 to 2001 lines"),
        (300, ".5/.4", ""),
        (330, "", ""),
        (900, "", "grown from 300 to 900 lines"),
        (440, "2.0/1.0", "from 900 to 440 lines"),
        (435, "2.0/3.0", "slower, from 2.0 s to 3.0 s"),
        (430, "3.0/2.0", ""),
        (900, "", "grown from 430 to 900 lines"),
        (890, "0.04/0.09", ""),
    ))


def test_a_finished_attempt_does_not_vouch_for_another_from_the_same_start(repo_dir: Path, tmp_path: Path) -> None:
    _commit_pass(repo_dir, tmp_path, 300, "", "")
    refusal = _lean_refusal(repo_dir, tmp_path)
    _commit_pass(repo_dir, tmp_path, 290, refusal, "none")
    pass_message = _run_git(repo_dir, "log", "-1", "--format=%B")
    assert not _lean_refusal(repo_dir, tmp_path)
    _run_git(repo_dir, "commit", "--quiet", "--amend", "-m", f"reworded\n\n{pass_message}")
    assert not _lean_refusal(repo_dir, tmp_path)
    _run_git(repo_dir, "reset", "--quiet", "--hard", "HEAD~1")
    (repo_dir / "feature.py").write_text("".join(f"other_{each} = {each}\n" for each in range(290)), encoding="utf-8")
    _run_git(repo_dir, "commit", "--quiet", "-am", pass_message)
    assert "No agent" in _lean_refusal(repo_dir, tmp_path)
    _commit_pass(repo_dir, tmp_path, 285, refusal, "none")
    assert not _lean_refusal(repo_dir, tmp_path)


@pytest.mark.parametrize(
    ("statement", "unpacked"), [("value_{0} = compute(first={0}, second={0})", 1440), ("v{0} = {0}", 1200)]
)
def test_packing_lines_together_is_no_cut(statement: str, unpacked: int, repo_dir: Path, tmp_path: Path) -> None:
    statements = [statement.format(each) for each in range(1200)]
    refusal = ""
    for each_width, expected in ((1, f"adds {unpacked} functional lines"), (12, "")):
        rows = ["; ".join(statements[each : each + each_width]) for each in range(0, 1200, each_width)]
        (repo_dir / "feature.py").write_text("\n".join(rows), encoding="utf-8")
        trailer = refusal.partition("\nLean-pass: ")[2].partition(" <seconds")[0]
        _run_git(repo_dir, "commit", "--quiet", "-am", f"cut\n\nLean-pass: {trailer} none" if refusal else "write")
        _run_git(repo_dir, "update-ref", "refs/remotes/origin/feat/work", "HEAD")
        refusal = _lean_refusal(repo_dir, tmp_path)
        assert expected in refusal and bool(expected) == bool(refusal), refusal


def test_the_pass_prompt_comes_before_any_record(repo_dir: Path, tmp_path: Path) -> None:
    _commit_pass(repo_dir, tmp_path, 300, "", "")
    denied = _run_hook("git push", repo_dir, tmp_path)
    assert denied and "Give it this prompt" in denied["hookSpecificOutput"]["permissionDecisionReason"]


def test_copies_of_one_pass_line_count_once(repo_dir: Path, tmp_path: Path) -> None:
    _walk_lean_passes(repo_dir, tmp_path, ((5000, "", "No agent"), (2600, "none", "to 2600 lines")))
    pass_message = _run_git(repo_dir, "log", "-1", "--format=%B")
    _squash(repo_dir, "\n\n".join([pass_message] * 3))
    assert "to 2600 lines" in _lean_refusal(repo_dir, tmp_path)
    _run_git(repo_dir, "commit", "--quiet", "--allow-empty", "-m", pass_message)
    assert "to 2600 lines" in _lean_refusal(repo_dir, tmp_path)


def test_only_a_record_from_the_pass_or_later_covers_the_rewrite(
    repo_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _commit_pass(repo_dir, tmp_path, 300, "", "")
    refusal = _lean_refusal(repo_dir, tmp_path)
    _commit_pass(repo_dir, tmp_path, 280, refusal, "none")
    denied_before_merge = _run_hook("git push", repo_dir, tmp_path)
    _run_git(repo_dir, "checkout", "--quiet", "-b", "side", "HEAD~1")
    (repo_dir / "side.py").write_text("SIDE = 1\n", encoding="utf-8")
    _run_git(repo_dir, "add", "side.py")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2090-01-01T00:00:00Z")
    _run_git(repo_dir, "commit", "--quiet", "-m", "side")
    assert _write_record(repo_dir, tmp_path, *_FULL_RECORD).returncode == 0
    _run_git(repo_dir, "checkout", "--quiet", "feat/work")
    _run_git(repo_dir, "merge", "--quiet", "--no-edit", "side")
    for each_denied in (denied_before_merge, _run_hook("git push", repo_dir, tmp_path)):
        assert each_denied and "Run full-mode" in each_denied["hookSpecificOutput"]["permissionDecisionReason"]
    assert not _lean_refusal(repo_dir, tmp_path)


def test_the_loop_goes_on_below_the_size_that_starts_it(repo_dir: Path, tmp_path: Path) -> None:
    _walk_lean_passes(repo_dir, tmp_path, (
        (90, "", ""), (150, "", ""), (300, "", "No agent"),
        (190, "none", "from 300 to 190 lines"), (90, "none", "from 190 to 90 lines"),
        (160, "", "from 190 to 90 lines"), (88, "none", "from 160 to 88 lines"), (87, "none", ""),
        (150, "", ""), (210, "", "grown from 87 to 210 lines"),
        (0, "none", ""),
    ))


def test_a_pass_with_no_change_ends_the_loop_and_survives_a_rebase_and_a_new_machine(repo_dir: Path, tmp_path: Path) -> None:
    _walk_lean_passes(repo_dir, tmp_path, (
        (5000, "", "No agent"), (2500, "none", "from 5000 to 2500 lines"), (2500, "none", ""),
    ))
    new_home = tmp_path / "new"
    _run_git(repo_dir, "rebase", "--quiet", "--force-rebase", "--keep-empty", "origin/main")
    assert "No agent" in _lean_refusal(repo_dir, new_home)
    _run_git(repo_dir, "push", "--quiet", "origin", "feat/work:claude/other")
    assert not _lean_refusal(repo_dir, new_home)
    _run_git(repo_dir, "checkout", "--quiet", "-b", "feat/upper")
    _walk_lean_passes(repo_dir, new_home, ((2520, "", ""), (2751, "", "grown from 2500 to 2751 lines")))


def test_squashed_passes_count_and_merged_ones_do_not(repo_dir: Path, tmp_path: Path) -> None:
    _walk_lean_passes(repo_dir, tmp_path, (
        (5000, "", "No agent"), (2600, "none", "to 2600 lines"), (2500, "none", ""),
    ))
    all_messages = _run_git(repo_dir, "log", "--reverse", "--format=%B", "origin/main..")
    cleaned = _run_git(repo_dir, "rev-parse", "HEAD")
    _squash(repo_dir, all_messages)
    assert not _lean_refusal(repo_dir, tmp_path)
    _run_git(repo_dir, "reset", "--quiet", "--hard", cleaned)
    squashed = _run_git(repo_dir, "commit-tree", "HEAD^{tree}", "-p", "origin/main", "-m", "squash merged")
    _run_git(repo_dir, "checkout", "--quiet", "--detach", squashed)
    landed = (repo_dir / "feature.py").read_text(encoding="utf-8")
    (repo_dir / "feature.py").write_text(landed.replace("item_0 = 0", "item_0 = 9"), encoding="utf-8")
    _run_git(repo_dir, "commit", "--quiet", "-am", "later edit")
    _run_git(repo_dir, "push", "--quiet", "origin", "HEAD:main")
    _run_git(repo_dir, "checkout", "--quiet", "feat/work")
    _run_git(repo_dir, "merge", "--quiet", "--no-edit", "-X", "theirs", "origin/main")
    _walk_lean_passes(repo_dir, tmp_path, ((2501, "", ""), (3040, "", "grown from 1 to 541 lines")))


def test_a_landed_pass_does_not_cover_new_work_after_the_base_deletes_a_file(repo_dir: Path, tmp_path: Path) -> None:
    _run_git(repo_dir, "checkout", "--quiet", "main")
    _add_lines(repo_dir, "unrelated.py", 500)
    _run_git(repo_dir, "push", "--quiet", "origin", "main")
    _run_git(repo_dir, "checkout", "--quiet", "feat/work")
    _run_git(repo_dir, "merge", "--quiet", "--no-edit", "main")
    _walk_lean_passes(repo_dir, tmp_path, ((500, "", "No agent"), (480, "none", "")))
    _run_git(repo_dir, "checkout", "--quiet", "main")
    _run_git(repo_dir, "merge", "--quiet", "--squash", "feat/work")
    _run_git(repo_dir, "rm", "--quiet", "unrelated.py")
    _run_git(repo_dir, "commit", "--quiet", "-m", "squash merged")
    _run_git(repo_dir, "push", "--quiet", "origin", "main")
    _run_git(repo_dir, "checkout", "--quiet", "feat/work")
    _run_git(repo_dir, "merge", "--quiet", "--no-edit", "main")
    _add_lines(repo_dir, "fresh.py", 250)
    assert "grown from 0 to 250 lines" in _lean_refusal(repo_dir, tmp_path)


def test_landed_lines_count_as_none_before_the_branch_takes_the_base_in(repo_dir: Path, tmp_path: Path) -> None:
    _walk_lean_passes(repo_dir, tmp_path, ((500, "", "No agent"), (480, "none", "")))
    _run_git(repo_dir, "checkout", "--quiet", "main")
    _run_git(repo_dir, "merge", "--quiet", "--squash", "feat/work")
    _run_git(repo_dir, "commit", "--quiet", "-m", "squash merged")
    _run_git(repo_dir, "push", "--quiet", "origin", "main")
    _run_git(repo_dir, "checkout", "--quiet", "feat/work")
    _add_lines(repo_dir, "fresh.py", 60)
    assert _run_hook("git push", repo_dir, tmp_path / "other machine") is None
    assert not _lean_refusal(repo_dir, tmp_path)
    _add_lines(repo_dir, "more.py", 190)
    assert "grown from 0 to 250 lines" in _lean_refusal(repo_dir, tmp_path)


def test_spaces_after_the_last_line_do_not_hide_it_once_the_base_moves(repo_dir: Path, tmp_path: Path) -> None:
    rows = "".join(f"item_{each} = {each}\n" for each in range(100))
    (repo_dir / "feature.py").write_text(f"{rows}last = 1  \n", encoding="utf-8")
    _run_git(repo_dir, "commit", "--quiet", "-am", "write")
    _run_git(repo_dir, "checkout", "--quiet", "main")
    _add_lines(repo_dir, "later.py", 1)
    _run_git(repo_dir, "push", "--quiet", "origin", "main")
    _run_git(repo_dir, "checkout", "--quiet", "feat/work")
    denied = _run_hook("git push", repo_dir, tmp_path)
    assert denied and "add 101 functional lines" in denied["hookSpecificOutput"]["permissionDecisionReason"]


def test_the_count_is_what_the_merge_adds(repo_dir: Path, tmp_path: Path) -> None:
    block = "".join(f"item_{each} = {each}\n" for each in range(101))
    for each_branch, each_base, each_feature in (
        ("main", f"BASE = 1\n{block}", "ours = 1\n"), ("feat/work", f"{block}BASE = 1\n", "theirs = 1\n")
    ):
        _run_git(repo_dir, "checkout", "--quiet", each_branch)
        (repo_dir / "base.py").write_text(each_base, encoding="utf-8")
        (repo_dir / "feature.py").write_text(each_feature, encoding="utf-8")
        _run_git(repo_dir, "add", "base.py", "feature.py")
        _run_git(repo_dir, "commit", "--quiet", "-m", "same block")
    _run_git(repo_dir, "push", "--quiet", "origin", "main")
    denied = _run_hook("git push", repo_dir, tmp_path)
    assert denied and "add 102 functional lines" in denied["hookSpecificOutput"]["permissionDecisionReason"]


def test_a_later_commit_that_quotes_a_pass_keeps_the_record_of_that_pass(repo_dir: Path, tmp_path: Path) -> None:
    _walk_lean_passes(repo_dir, tmp_path, ((300, "", "No agent"), (290, "none", "")))
    quoted = _run_git(repo_dir, "log", "-1", "--format=%B")
    (repo_dir / "small.py").write_text("SMALL = 1\n", encoding="utf-8")
    _run_git(repo_dir, "add", "small.py")
    _run_git(repo_dir, "commit", "--quiet", "-m", f"follow up on\n\n{quoted}")
    assert _run_hook("git push", repo_dir, tmp_path) is None


def _add_lines(repo_dir: Path, name: str, line_count: int) -> None:
    (repo_dir / name).write_text("".join(f"{name[0]}_{each} = {each}\n" for each in range(line_count)), encoding="utf-8")
    _run_git(repo_dir, "add", name)
    _run_git(repo_dir, "commit", "--quiet", "-m", name)


def test_a_stacked_branch_keeps_its_pass_when_the_lower_branch_changes_and_merges(repo_dir: Path, tmp_path: Path) -> None:
    _add_lines(repo_dir, "low.py", 3000)
    _run_git(repo_dir, "checkout", "--quiet", "-b", "feat/upper")
    _walk_lean_passes(repo_dir, tmp_path, ((2600, "", "No agent"), (2550, "none", "")))
    _run_git(repo_dir, "checkout", "--quiet", "feat/work")
    refusal = _lean_refusal(repo_dir, tmp_path)
    _run_git(repo_dir, "commit", "--quiet", "--allow-empty", "-m", f"cut\n\nLean-pass: {'b' * 40} 3000 none")
    _run_git(repo_dir, "push", "--quiet", "origin", "HEAD:refs/heads/feat/low")
    assert "No agent" in refusal and f"ends at {_run_git(repo_dir, 'rev-parse', 'HEAD~1')}" in refusal
    assert not _lean_refusal(repo_dir, tmp_path)
    _run_git(repo_dir, "checkout", "--quiet", "feat/upper")
    _run_git(repo_dir, "merge", "--quiet", "--no-edit", "feat/work")
    assert not _lean_refusal(repo_dir, tmp_path)
    merged = _run_git(repo_dir, "commit-tree", "feat/work^{tree}", "-p", "origin/main", "-p", "feat/work", "-m", "land low")
    _run_git(repo_dir, "push", "--quiet", "origin", f"{merged}:main")
    _run_git(repo_dir, "merge", "--quiet", "--no-edit", "origin/main")
    assert not _lean_refusal(repo_dir, tmp_path)
    _run_git(repo_dir, "checkout", "--quiet", "--detach", "origin/main")
    _add_lines(repo_dir, "low.py", 0)
    _run_git(repo_dir, "push", "--quiet", "origin", "HEAD:main")
    _run_git(repo_dir, "checkout", "--quiet", "feat/upper")
    _run_git(repo_dir, "merge", "--quiet", "--no-edit", "origin/main")
    _add_lines(repo_dir, "high.py", 300)
    assert "grown from 2549 to 2849 lines" in _lean_refusal(repo_dir, tmp_path)


def test_a_typed_pass_line_needs_an_agent_and_three_longer_passes_end(repo_dir: Path, tmp_path: Path) -> None:
    _run_git(repo_dir, "commit", "--quiet", "--amend", "-m", f"write\n\nLean-pass: {'a' * 40} 800 none")
    _run_git(repo_dir, "push", "--quiet", "origin", "HEAD:refs/heads/claude/cloud-ci-x")
    _walk_lean_passes(repo_dir, tmp_path, (
        (1000, "", "No agent"), (1200, "none", "longer"), (1400, "none", "longer"), (1600, "none", ""),
    ))


def test_record_pass_command_is_only_for_runtimes_without_subagent_hooks(tmp_path: Path) -> None:
    started = f"LEAN-PASS {'b' * 40}"
    marker = f"{started} {'c' * 40}"
    for agent_flag, line, exit_code in (("1", marker, 1), ("", "cut it all", 1), ("", started, 1), ("", marker, 0)):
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
    assert "Lean gate" in denied_workflow["hookSpecificOutput"]["permissionDecisionReason"]
    ops_wrapper = (
        "python .github/ci/job_listener_credentials.py run --app-id 5349794 "
        "--permission actions=write -- gh workflow run push-as-app.yml -f branch=feat/work"
    )
    denied_ops = _run_hook(ops_wrapper, large_repo, fake_home)
    assert denied_ops is not None
    assert "Lean gate" in denied_ops["hookSpecificOutput"]["permissionDecisionReason"]
    denied_cd = _run_hook(f'cd "{large_repo}" && git push origin feat/work', tmp_path, fake_home)
    assert denied_cd is not None
    assert "Lean gate" in denied_cd["hookSpecificOutput"]["permissionDecisionReason"]
    denied_dash_c = _run_hook(f'git -C "{large_repo}" push origin feat/work', tmp_path, fake_home)
    assert denied_dash_c is not None
    assert "Lean gate" in denied_dash_c["hookSpecificOutput"]["permissionDecisionReason"]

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
