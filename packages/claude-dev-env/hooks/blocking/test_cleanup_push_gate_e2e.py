"""User-based end-to-end tests for the global two-tier cleanup push gate."""

from __future__ import annotations

import json
import os
import re
import shlex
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


def _commit_text(repo_dir: Path, name: str, text: str, message: str) -> None:
    (repo_dir / name).write_text(text, encoding="utf-8")
    _run_git(repo_dir, "add", name)
    _run_git(repo_dir, "commit", "--allow-empty", "-m", message)


def _commit_lines(repo_dir: Path, name: str, count: str, prefix: str = "item", message: str = "write") -> None:
    _commit_text(repo_dir, name, "".join(f"{prefix}_{each} = {each}  \n" for each in range(int(count))), message)


def _refusal(repo_dir: Path, fake_home: Path) -> str:
    denied = _run_hook("git push", repo_dir, fake_home)
    return denied["hookSpecificOutput"]["permissionDecisionReason"] if denied else ""


def _pass_message(refusal: str, seconds: str) -> str:
    trailer = refusal.partition("\nLean-pass: ")[2].partition(" <seconds")[0]
    return f"cut\n\nLean-pass: {trailer} {seconds}\n\nCo-Authored-By: Agent"


def _finish_pass(repo_dir: Path, fake_home: Path, refusal: str) -> None:
    marker = f"{refusal.rstrip().rpartition(' <')[0]} {_run_git(repo_dir, 'rev-parse', 'HEAD^{tree}')}"
    subprocess.run(
        [sys.executable, str(_HOOKS_DIR / "lifecycle" / "push_review_record.py")],
        input=json.dumps({"last_assistant_message": f"{marker}**\r\n```\r\n"}), text=True, check=True,
        env={**os.environ, "HOME": str(fake_home), "USERPROFILE": str(fake_home)},
    )


def _play(repo_dir: Path, first_home: Path, script: str) -> None:
    """Run one step a line, and compare the push refusal with the text after an arrow. No text means no refusal.

    ``->`` writes a full cleanup record before the push and ``=>`` does not.
    ``name.py 30 prefix message`` commits 30 lines, and ``home name`` moves to another machine.
    ``pass 30 none`` commits an agent's pass that answers the last refusal, or the one before it with ``again``.
    Any other step is a git command. PASS is the last pass message, ALL is every one, and GONE is a missing commit.
    """
    fake_home, refusal, answered, all_messages = first_home, "", "", [""]
    for each_line in script.strip().splitlines():
        step, arrow, expected = re.split("([-=]>|$)", each_line.strip(), maxsplit=1)
        for each_name, each_text in (("PASS", all_messages[-1]), ("ALL", "\n\n".join(all_messages)), ("GONE", "b" * 40)):
            step = step.replace(each_name, f"'{each_text}'" if "\n" in each_text else each_text)
        verb, *words = shlex.split(step)
        if verb == "home":
            fake_home = first_home / words[0]
        elif verb == "pass":
            answered = answered if "again" in words else refusal
            all_messages.append(_pass_message(answered, words[1]))
            _commit_lines(repo_dir, "feature.py", words[0], message=all_messages[-1])
            _finish_pass(repo_dir, fake_home, answered)
        elif verb.endswith(".py"):
            _commit_lines(repo_dir, verb, *words)
        else:
            _run_git(repo_dir, verb, *words)
        if arrow:
            assert arrow == "=>" or _write_record(repo_dir, fake_home, *_FULL_RECORD).returncode == 0
            found = _refusal(repo_dir, fake_home)
            assert expected.strip() in found and bool(expected.strip()) == bool(found), (each_line, found)
            assert "Lean gate" not in found or f"ends at {_run_git(repo_dir, 'rev-parse', 'HEAD')}" in found
            refusal = found or refusal


@pytest.fixture
def repo_dir(tmp_path: Path) -> Path:
    return _repo_with_lines(_create_base_template(tmp_path / "template"), tmp_path / "large", 1)


_SCRIPTS = {
    "a large push needs passes until little is left to cut": """
        feature.py 5000 -> adds 5000 functional lines. No agent other than the author
        pass 5600 4.0/2.0 -> made it longer, from 5000 to 5600 lines
        pass 2001 "4.0s / 2.0s" -> from 5600 to 2001 lines
        pass 300 .5/.4 ->
        feature.py 330 ->
        feature.py 900 -> grown from 300 to 900 lines
        pass 440 2.0/1.0 -> from 900 to 440 lines
        pass 435 2.0/3.0 -> slower, from 2.0 s to 3.0 s
        pass 430 3.0/1.0 ->
        feature.py 900 -> grown from 430 to 900 lines
        pass 890 0.04/0.09 ->""",
    "a main command over a second gets speed steps until one saves under a tenth": """
        feature.py 5000 -> No agent
        pass 2600 4/2 -> to 2600 lines
        pass 2500 2/1.1 => Speed step: the last lean pass left the main command at 1.1 s.
        pass 2510 "2/1.5 speed" => Speed step: the last lean pass left the main command at 1.5 s.
        pass 2520 "1.5/1.45 speed" => Run full-mode
        reset --soft origin/main
        commit -m ALL ->
        feature.py 2800 -> grown from 2520 to 2800 lines
        pass 2790 3/2 ->""",
    "the speed step runs after the third pass and a new machine keeps it": """
        feature.py 5000 -> No agent
        pass 4000 9/8 -> to 4000
        pass 3000 8/7 -> to 3000
        pass 2000 7/6 -> Speed step
        pass 2000 "6/6 speed" ->
        push origin feat/work:claude/other
        home new ->""",
    "a speed step that adds too many lines needs a lean pass before the next speed step": """
        feature.py 300 -> No agent
        pass 290 9/8 -> Add 50 functional lines or fewer, counting ten words and symbols as a line
        pass 341 "8/2 speed" -> longer, from 290 to 341
        pass 300 2/2 -> from 341 to 300
        pass 250 2/2 -> Speed step
        pass 250 "2/1.9 speed" ->""",
    "the pass limit hides neither a speed step that adds too many lines nor a finished one": """
        feature.py 500 -> No agent
        pass 400 9/8 -> to 400
        pass 340 8/7 -> to 340
        pass 330 7/6 -> Speed step
        pass 385 "6/3 speed" -> longer, from 330 to 385
        pass 330 3/3 -> Speed step
        pass 330 "3/3 speed" ->
        feature.py 600 -> grown from 330 to 600
        pass 590 3/3 ->
        feature.py 900 -> grown from 590 to 900
        pass 890 3/3 ->""",
    "a slow command that already merged asks for no speed step": """
        feature.py 300 -> No agent
        pass 290 9/8 -> Speed step
        checkout main
        merge --squash feat/work
        commit -m squashed
        push --no-verify origin main
        checkout feat/work ->""",
    "a finished attempt does not vouch for another from the same start": """
        feature.py 300 => Give it this prompt
        pass 290 none ->
        commit --amend -m reworded -m PASS ->
        reset --hard HEAD~1
        feature.py 290 other PASS -> No agent
        pass 285 none again ->""",
    "copies of one pass line count once": """
        feature.py 5000 -> No agent
        pass 2600 none -> to 2600 lines
        reset --soft origin/main
        commit -m PASS -m PASS -m PASS -> to 2600 lines
        commit --allow-empty -m PASS -> to 2600 lines""",
    "only a record from the pass or later covers the rewrite": """
        feature.py 300 -> No agent
        pass 280 none => Run full-mode
        checkout -b side HEAD~1
        side.py 1 side -> No agent
        checkout feat/work
        merge --no-edit side => Run full-mode
        status ->""",
    "the loop goes on below the size that starts it": """
        feature.py 90 ->
        feature.py 150 ->
        feature.py 300 -> No agent
        pass 190 none -> from 300 to 190 lines
        pass 90 none -> from 190 to 90 lines
        feature.py 160 -> from 190 to 90 lines
        pass 88 none -> from 160 to 88 lines
        pass 87 none ->
        feature.py 150 ->
        feature.py 210 -> grown from 87 to 210 lines
        pass 0 none ->""",
    "a pass with no change ends the loop and survives a rebase and a new machine": """
        feature.py 5000 -> No agent
        pass 2500 none -> from 5000 to 2500 lines
        pass 2500 none ->
        rebase --force-rebase --keep-empty origin/main
        home new -> No agent
        push origin feat/work:claude/other ->
        checkout -b feat/upper
        feature.py 2520 ->
        feature.py 2751 -> adds 251 functional lines""",
    "squashed passes count and merged ones do not": """
        feature.py 5000 -> No agent
        pass 2600 none -> to 2600 lines
        pass 2500 none ->
        checkout -b squashed
        reset --soft origin/main
        commit -m ALL ->
        checkout --detach origin/main
        merge --squash feat/work
        commit -m landed
        feature.py 2499
        push origin HEAD:main
        checkout feat/work
        merge --no-edit -X theirs origin/main
        feature.py 2501 ->
        feature.py 3040 -> grown from 1 to 541 lines""",
    "a landed pass does not cover new work after the base deletes a file": """
        checkout main
        unrelated.py 500 unrelated
        push origin main
        checkout feat/work
        merge --no-edit main
        feature.py 500 -> No agent
        pass 480 none ->
        checkout main
        merge --squash feat/work
        commit -m landed
        rm unrelated.py
        commit -m delete
        push origin main
        checkout feat/work
        merge --no-edit main
        fresh.py 250 fresh -> grown from 0 to 250 lines""",
    "landed lines count as none before the branch takes the base in": """
        feature.py 500 -> No agent
        pass 480 none ->
        checkout main
        merge --squash feat/work
        commit -m landed
        push origin main
        checkout feat/work
        fresh.py 60 fresh
        home other =>
        home . ->
        more.py 190 more -> grown from 0 to 250 lines""",
    "spaces after the last line do not hide it once the base moves": """
        feature.py 101
        checkout main
        later.py 1 later
        push origin main
        checkout feat/work => add 101 functional lines""",
    "editing a file the base deleted counts only the edit": """
        checkout main
        café.py 250 old
        push origin main
        checkout feat/work
        merge --no-edit main
        café.py 251 old
        landed.py 250 landed
        checkout main
        rm café.py
        landed.py 250 landed
        push origin main
        checkout feat/work =>""",
    "a later commit that quotes a pass keeps the record of that pass": """
        feature.py 300 -> No agent
        pass 290 none ->
        small.py 1 small PASS =>""",
    "a stacked branch keeps its pass when the lower branch changes and merges": """
        low.py 3000 low
        checkout -b feat/upper
        feature.py 2600 -> No agent
        pass 2550 none ->
        checkout feat/work -> No agent
        commit --allow-empty -m cut -m "Lean-pass: GONE 3000 none"
        push origin HEAD:refs/heads/feat/low ->
        checkout feat/upper
        merge --no-edit feat/work ->
        checkout --detach origin/main
        merge --no-ff --no-edit feat/work
        push origin HEAD:main
        checkout feat/upper
        merge --no-edit origin/main ->
        checkout --detach origin/main
        low.py 0
        push origin HEAD:main
        checkout feat/upper
        merge --no-edit origin/main
        high.py 300 high -> grown from 2550 to 2850 lines""",
    "a stacked branch counts only its own lines once the branch below is lean": """
        low.py 900 low -> No agent
        push origin HEAD:refs/heads/feat/low
        checkout -b feat/upper
        high.py 150 high => adds 1051 functional lines
        checkout feat/work
        low.py 901 low => adds 902 functional lines
        pass 1 none ->
        push origin HEAD:refs/heads/feat/low HEAD:refs/heads/feat/copy
        checkout -b feat/second
        high.py 90 high =>
        checkout main
        later.py 300 later
        push origin main
        checkout feat/second
        merge --no-edit main =>
        high.py 300 high => adds 300 functional lines""",
    "a backup of the pushed branch is no branch below": """
        high.py 300 high -> No agent
        pass 2 none ->
        push origin HEAD:refs/heads/feat/work HEAD:refs/heads/feat/backup
        high.py 390 high -> grown from 302 to 392 lines""",
    "an older pass is measured against the lower branch it contains": """
        low.py 900 low -> No agent
        pass 2 none ->
        push origin HEAD:refs/heads/feat/low
        checkout -b feat/upper
        high.py 310 high -> No agent
        pass 10 none ->
        checkout feat/work
        low.py 700 low ->
        push origin HEAD:refs/heads/feat/low
        checkout feat/upper
        merge --no-edit feat/work ->
        high.py 390 high -> grown from 318 to 398 lines""",
    "a merged side branch is no branch below": """
        high.py 91 high =>
        checkout -b feat/side origin/main
        side.py 95 side
        push origin HEAD:refs/heads/feat/side
        checkout feat/work
        merge --no-edit feat/side => add 187 functional lines
        checkout -b feat/fork
        fork.py 5 fork
        push origin HEAD:refs/heads/feat/fork
        checkout feat/work
        late.py 3 late
        merge --no-edit feat/fork => add 195 functional lines""",
    "a typed pass line needs an agent and three longer passes end": """
        commit --amend -m write -m "Lean-pass: GONE 800 none"
        push origin HEAD:refs/heads/claude/cloud-ci-x
        feature.py 1000 -> No agent
        pass 1200 none -> longer
        pass 1400 none -> longer
        pass 1600 none ->""",
}


@pytest.mark.parametrize("script", _SCRIPTS.values(), ids=_SCRIPTS)
def test_lean_passes(script: str, repo_dir: Path, tmp_path: Path) -> None:
    _play(repo_dir, tmp_path, script)


@pytest.mark.parametrize(
    ("statement", "unpacked"), [("value_{0} = compute(first={0}, second={0})", 1440), ("v{0} = {0}", 1200)]
)
def test_packing_lines_together_is_no_cut(statement: str, unpacked: int, repo_dir: Path, tmp_path: Path) -> None:
    statements = [statement.format(each) for each in range(1200)]
    _commit_text(repo_dir, "feature.py", "\n".join(statements), "write")
    refusal = _refusal(repo_dir, tmp_path)
    assert f"adds {unpacked} functional lines" in refusal
    packed = "\n".join("; ".join(statements[each : each + 12]) for each in range(0, 1200, 12))
    _commit_text(repo_dir, "feature.py", packed, _pass_message(refusal, "none"))
    _finish_pass(repo_dir, tmp_path, refusal)
    _play(repo_dir, tmp_path, "status ->")


@pytest.mark.parametrize(("lines", "minutes"), [("1500", 5), ("1501", 15)])
def test_the_prompt_lists_the_files_and_gives_time_by_size(
    lines: str, minutes: int, repo_dir: Path, tmp_path: Path
) -> None:
    _commit_lines(repo_dir, "feature.py", lines)
    refusal = _refusal(repo_dir, tmp_path)
    assert f"\n{lines}\tfeature.py\n" in refusal
    assert f"commit within {minutes} minutes." in refusal
    assert f"\nAt {minutes - 1} minutes, stop" in refusal
    command = refusal.partition("After each subagent, run ")[2].partition(". While")[0]
    for each_blank, each_value in (
        ("<commit it left>", _run_git(repo_dir, "rev-parse", "HEAD")),
        ("<remote you push to>", "origin"),
        ("<branch you push to>", "feat/work"),
    ):
        assert each_blank in command
        command = command.replace(each_blank, each_value)
    check = shlex.split(command)
    _run_git(repo_dir, "checkout", "main")
    checked = subprocess.run(
        [sys.executable, *check[1:]], capture_output=True, text=True, check=False,
        env={**os.environ, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path)},
    )
    assert checked.returncode and "Lean gate: this branch adds" in checked.stdout + checked.stderr


def test_the_count_is_what_the_merge_adds(repo_dir: Path, tmp_path: Path) -> None:
    block = "".join(f"item_{each} = {each}\n" for each in range(101))
    for each_branch, each_base in (("main", f"BASE = 1\n{block}"), ("feat/work", f"{block}BASE = 1\n")):
        _run_git(repo_dir, "checkout", each_branch)
        _commit_text(repo_dir, "base.py", each_base, "same block")
        _commit_text(repo_dir, "feature.py", f"side = '{each_branch}'\n", "conflict")
    _play(repo_dir, tmp_path, "push origin main => add 102 functional lines")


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

    _play(large_repo, fake_home, "status -> No agent\npass 201 none ->")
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
