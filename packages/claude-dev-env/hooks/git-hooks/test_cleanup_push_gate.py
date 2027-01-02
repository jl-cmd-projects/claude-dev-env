"""Unit and git integration tests for cleanup_push_gate."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import cleanup_push_gate
import pytest
from test_native_hook_support import (
    create_bare_repository,
    run_git,
)


_TEMPLATE_STATE: dict[str, Path] = {}


def _ensure_template_repo(template_root: Path) -> tuple[Path, Path]:
    bare_path = create_bare_repository(template_root)
    repo_path = template_root / "repo"
    repo_path.mkdir()
    run_git(repo_path, "init", "--initial-branch=main", "--quiet")
    run_git(repo_path, "config", "user.email", "test@example.invalid")
    run_git(repo_path, "config", "user.name", "Gate Test")
    run_git(repo_path, "remote", "add", "origin", str(bare_path))
    (repo_path / "base.py").write_text("BASE = 1\n", encoding="utf-8")
    run_git(repo_path, "add", "base.py")
    run_git(repo_path, "commit", "--quiet", "-m", "base")
    run_git(repo_path, "push", "--quiet", "-u", "origin", "main")
    run_git(repo_path, "checkout", "--quiet", "-b", "feat/work")
    return bare_path, repo_path


@pytest.fixture(scope="module", autouse=True)
def _base_repo_template(tmp_path_factory: pytest.TempPathFactory) -> None:
    bare_path, repo_path = _ensure_template_repo(tmp_path_factory.mktemp("cleanup_gate_tpl"))
    _TEMPLATE_STATE["bare"] = bare_path
    _TEMPLATE_STATE["repo"] = repo_path


def _create_repo_with_origin_main(tmp_path: Path) -> tuple[Path, Path, str]:
    template_bare = _TEMPLATE_STATE["bare"]
    bare_path = tmp_path / template_bare.name
    repo_path = tmp_path / "repo"
    shutil.copytree(template_bare, bare_path)
    shutil.copytree(_TEMPLATE_STATE["repo"], repo_path)
    config_path = repo_path / ".git" / "config"
    config_text = config_path.read_text(encoding="utf-8")
    config_path.write_text(config_text.replace(str(template_bare), str(bare_path)), encoding="utf-8")
    base_commit = (repo_path / ".git" / "refs" / "heads" / "main").read_text(encoding="utf-8").strip()
    return repo_path, tmp_path / "records", base_commit


def _commit_python_lines(
    repo_path: Path, filename: str, count: int, prefix: str = "value", passed_at: int = 0
) -> tuple[str, str]:
    """Commit ``count`` lines; ``passed_at`` records a pushed lean pass that started from that many."""
    body = "".join(f"{prefix}_{index} = {index}\n" for index in range(count))
    (repo_path / filename).write_text(body, encoding="utf-8")
    run_git(repo_path, "add", filename)
    trailer = f"\n\nLean-pass: {'f' * 40} {passed_at}" if passed_at else ""
    run_git(repo_path, "commit", "--quiet", "-m", f"add {count} lines{trailer}")
    if passed_at:
        run_git(repo_path, "update-ref", "refs/remotes/origin/feat/work", "HEAD")
    commit_sha = run_git(repo_path, "rev-parse", "HEAD").stdout.strip()
    tree_sha = run_git(repo_path, "rev-parse", "HEAD^{tree}").stdout.strip()
    return commit_sha, tree_sha


def _write_json_record(record_dir: Path, tree_sha: str, payload: dict[str, object]) -> Path:
    record_dir.mkdir(parents=True, exist_ok=True)
    record_path = record_dir / f"{tree_sha}.json"
    record_path.write_text(json.dumps(payload), encoding="utf-8")
    return record_path


def _full_payload(tree_sha: str, base_commit: str) -> dict[str, object]:
    return {
        "schema_version": 1,
        "mode": "full-mode",
        "lanes": ["speed-focused", "cleanup-focused"],
        "pass1_summary": "Removed duplicate path",
        "pass2_summary": "Trimmed unused branches",
        "parity_verified": True,
        "mutation_verified": True,
        "base_commit": base_commit,
        "tree": tree_sha,
        "recorded_at": "2026-12-21T13:00:00Z",
    }


def _targeted_payload(
    tree_sha: str, base_commit: str, lane: str = "speed-focused"
) -> dict[str, object]:
    return {
        "schema_version": 1,
        "mode": "targeted-mode",
        "lanes": [lane],
        "pass1_summary": "Collapsed repeated calls",
        "base_commit": base_commit,
        "tree": tree_sha,
        "recorded_at": "2026-12-21T13:00:00Z",
    }


def test_100_lines_passes_without_record(tmp_path: Path) -> None:
    repo_path, record_dir, _ = _create_repo_with_origin_main(tmp_path)
    commit_sha, _ = _commit_python_lines(repo_path, "mod.py", 100)
    result = cleanup_push_gate.evaluate_commit(repo_path, commit_sha, record_directory=record_dir)
    assert result.allowed is True
    assert result.functional_added_lines == 100


def test_101_lines_blocks_without_record_and_names_remediation(tmp_path: Path) -> None:
    repo_path, record_dir, _ = _create_repo_with_origin_main(tmp_path)
    commit_sha, _ = _commit_python_lines(repo_path, "mod.py", 101)
    result = cleanup_push_gate.evaluate_commit(repo_path, commit_sha, record_directory=record_dir)
    assert result.allowed is False
    assert result.functional_added_lines == 101
    assert "targeted-mode" in result.reason
    assert "speed-focused" in result.reason
    assert "full-mode" in result.reason
    assert "write-record" in result.reason


def test_101_lines_blocks_targeted_cleanup_focused_lane(tmp_path: Path) -> None:
    repo_path, record_dir, base_commit = _create_repo_with_origin_main(tmp_path)
    commit_sha, tree_sha = _commit_python_lines(repo_path, "mod.py", 101)
    _write_json_record(
        record_dir, tree_sha, _targeted_payload(tree_sha, base_commit, lane="cleanup-focused")
    )
    result = cleanup_push_gate.evaluate_commit(repo_path, commit_sha, record_directory=record_dir)
    assert result.allowed is False
    assert "cleanup-focused satisfies neither tier" in result.reason


def test_101_and_200_lines_pass_with_targeted_speed_focused(tmp_path: Path) -> None:
    for line_count in (101, 200):
        case_dir = tmp_path / f"case_{line_count}"
        case_dir.mkdir()
        repo_path, record_dir, base_commit = _create_repo_with_origin_main(case_dir)
        commit_sha, tree_sha = _commit_python_lines(repo_path, "mod.py", line_count)
        _write_json_record(record_dir, tree_sha, _targeted_payload(tree_sha, base_commit))
        result = cleanup_push_gate.evaluate_commit(
            repo_path, commit_sha, record_directory=record_dir
        )
        assert result.allowed is True
        assert result.functional_added_lines == line_count


def test_150_lines_passes_with_full_mode(tmp_path: Path) -> None:
    repo_path, record_dir, base_commit = _create_repo_with_origin_main(tmp_path)
    commit_sha, tree_sha = _commit_python_lines(repo_path, "mod.py", 150)
    _write_json_record(record_dir, tree_sha, _full_payload(tree_sha, base_commit))
    result = cleanup_push_gate.evaluate_commit(repo_path, commit_sha, record_directory=record_dir)
    assert result.allowed is True


def test_201_lines_blocks_targeted_and_passes_full_mode(tmp_path: Path) -> None:
    repo_path, record_dir, base_commit = _create_repo_with_origin_main(tmp_path)
    commit_sha, tree_sha = _commit_python_lines(repo_path, "mod.py", 201, passed_at=201)
    _write_json_record(record_dir, tree_sha, _targeted_payload(tree_sha, base_commit))
    blocked = cleanup_push_gate.evaluate_commit(repo_path, commit_sha, record_directory=record_dir)
    assert blocked.allowed is False
    assert "require full-mode" in blocked.reason

    _write_json_record(record_dir, tree_sha, _full_payload(tree_sha, base_commit))
    allowed = cleanup_push_gate.evaluate_commit(repo_path, commit_sha, record_directory=record_dir)
    assert allowed.allowed is True


def test_ancestor_tree_record_allows_followup_fix_commit(tmp_path: Path) -> None:
    repo_path, record_dir, base_commit = _create_repo_with_origin_main(tmp_path)
    _, cleaned_tree = _commit_python_lines(repo_path, "mod.py", 210, passed_at=210)
    _write_json_record(record_dir, cleaned_tree, _full_payload(cleaned_tree, base_commit))
    followup_sha, _ = _commit_python_lines(repo_path, "fix.py", 3, prefix="fix")
    result = cleanup_push_gate.evaluate_commit(repo_path, followup_sha, record_directory=record_dir)
    assert result.allowed is True


def test_corrupt_and_partial_records_fail_closed(tmp_path: Path) -> None:
    repo_path, record_dir, base_commit = _create_repo_with_origin_main(tmp_path)
    commit_sha, tree_sha = _commit_python_lines(repo_path, "mod.py", 205, passed_at=205)
    record_dir.mkdir(parents=True, exist_ok=True)
    (record_dir / f"{tree_sha}.json").write_text("{not-json", encoding="utf-8")
    corrupt = cleanup_push_gate.evaluate_commit(repo_path, commit_sha, record_directory=record_dir)
    assert corrupt.allowed is False
    assert "invalid JSON" in corrupt.reason

    for field, bad_value in (
        ("schema_version", True),
        ("schema_version", 2),
        ("pass1_summary", "   "),
        ("pass2_summary", ""),
        ("parity_verified", False),
        ("mutation_verified", False),
        ("tree", "a" * 40),
        ("lanes", ["speed-focused", "speed-focused"]),
        ("recorded_at", "2026-12-21T13:00:00+02:00"),
    ):
        payload = _full_payload(tree_sha, base_commit)
        payload[field] = bad_value
        _write_json_record(record_dir, tree_sha, payload)
        result = cleanup_push_gate.evaluate_commit(
            repo_path, commit_sha, record_directory=record_dir
        )
        assert result.allowed is False, f"expected failure for {field}={bad_value!r}"


def test_blank_comment_and_generated_lines_are_ignored() -> None:
    diff_text = "\n".join(
        [
            "diff --git a/app.py b/app.py",
            "+++ b/app.py",
            "@@ -0,0 +1,5 @@",
            "+",
            "+# comment only",
            "+x = 1",
            "+   ",
            "+y = 2  # inline comment counts",
            "diff --git a/web.js b/web.js",
            "+++ b/web.js",
            "@@ -0,0 +1,4 @@",
            "+// line comment",
            "+/* block start */",
            "+ * doc continuation",
            "+export const ready = 1;",
            "diff --git a/query.sql b/query.sql",
            "+++ b/query.sql",
            "@@ -0,0 +1,2 @@",
            "+-- sql comment",
            "+SELECT 1;",
            "diff --git a/page.html b/page.html",
            "+++ b/page.html",
            "@@ -0,0 +1,2 @@",
            "+<!-- comment -->",
            "+<p>hi</p>",
            "diff --git a/package-lock.json b/package-lock.json",
            "+++ b/package-lock.json",
            "@@ -0,0 +1,120 @@",
            *(f'+  "k{index}": {index},' for index in range(120)),
            "diff --git a/static/app.min.js b/static/app.min.js",
            "+++ b/static/app.min.js",
            "@@ -0,0 +1,1 @@",
            "+var a=1;var b=2;",
            "diff --git a/dist/out.js b/dist/out.js",
            "+++ b/dist/out.js",
            "@@ -0,0 +1,1 @@",
            "+console.log(1);",
            "diff --git a/gen/schema_pb2.py b/gen/schema_pb2.py",
            "+++ b/gen/schema_pb2.py",
            "@@ -0,0 +1,1 @@",
            "+DESCRIPTOR = None",
        ]
    )
    assert len(cleanup_push_gate.functional_added_lines(diff_text)) == 5


@pytest.mark.parametrize(
    ("line", "statements"),
    [
        ("a = 1; b = 2; c = 3", 3),
        ("return total;", 1),
        (";", 1),
        ("fields = 'a;b;c;d'", 1),
        ('fields = "a;\\"b;c"; done = 1', 2),
        ("for (let i = 0; i < size(x); i++) { add(i); }", 2),
        ("x = 1  # first; second; third", 1),
        ("it's = 1; b = 2", 2),
    ],
)
def test_each_statement_on_a_line_counts(line: str, statements: int) -> None:
    assert cleanup_push_gate._count_lean_lines([("app.js", line)]) == statements


def test_skips_deletion_cloud_ci_cleanup_record_and_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_path, record_dir, _ = _create_repo_with_origin_main(tmp_path)
    commit_sha, _ = _commit_python_lines(repo_path, "big.py", 220)
    zero_sha = "0" * 40

    for line in (
        f"(delete) {zero_sha} refs/heads/old {commit_sha}\n",
        f"refs/heads/claude/cloud-ci-1 {commit_sha} refs/heads/claude/cloud-ci-1 {zero_sha}\n",
        f"refs/heads/claude/cleanup-record/abc {commit_sha} refs/heads/claude/cleanup-record/abc {zero_sha}\n",
    ):
        assert (
            cleanup_push_gate.run_pre_push_gate(
                line.encode("utf-8"),
                ["origin"],
                repo_dir=repo_path,
                record_directory=record_dir,
            )
            == 0
        )

    monkeypatch.setenv("CLOUD_CI_SESSION", "1")
    normal_line = f"refs/heads/feat/work {commit_sha} refs/heads/feat/work {zero_sha}\n"
    assert (
        cleanup_push_gate.run_pre_push_gate(
            normal_line.encode("utf-8"),
            ["origin"],
            repo_dir=repo_path,
            record_directory=record_dir,
        )
        == 0
    )

    monkeypatch.delenv("CLOUD_CI_SESSION")
    run_git(repo_path, "checkout", "--quiet", "-b", "claude/cloud-ci-current")
    assert (
        cleanup_push_gate.evaluate_commit(repo_path, "HEAD", record_directory=record_dir).allowed
        is True
    )


def test_write_record_validates_and_writes_schema(tmp_path: Path) -> None:
    repo_path, record_dir, base_commit = _create_repo_with_origin_main(tmp_path)
    commit_sha, tree_sha = _commit_python_lines(repo_path, "big.py", 205)
    script_path = Path(cleanup_push_gate.__file__).resolve()

    missing_proofs = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "write-record",
            "--repo",
            str(repo_path),
            "--record-dir",
            str(record_dir),
            "--mode",
            "full-mode",
            "--lanes",
            "speed-focused,cleanup-focused",
            "--pass1-summary",
            "first pass",
            "--pass2-summary",
            "second pass",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert missing_proofs.returncode == 1
    assert not (record_dir / f"{tree_sha}.json").exists()

    cleanup_only = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "write-record",
            "--repo",
            str(repo_path),
            "--record-dir",
            str(record_dir),
            "--mode",
            "targeted-mode",
            "--lanes",
            "cleanup-focused",
            "--pass1-summary",
            "cleanup only",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert cleanup_only.returncode == 1

    valid_write = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "write-record",
            "--repo",
            str(repo_path),
            "--record-dir",
            str(record_dir),
            "--mode",
            "full-mode",
            "--lanes",
            "speed-focused,cleanup-focused",
            "--pass1-summary",
            "first pass",
            "--pass2-summary",
            "second pass",
            "--parity-verified",
            "--mutation-verified",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert valid_write.returncode == 0, valid_write.stderr
    saved = json.loads((record_dir / f"{tree_sha}.json").read_text(encoding="utf-8"))
    assert saved["schema_version"] == 1
    assert saved["mode"] == "full-mode"
    assert saved["lanes"] == ["speed-focused", "cleanup-focused"]
    assert saved["parity_verified"] is True
    assert saved["mutation_verified"] is True
    assert saved["base_commit"] == base_commit
    assert saved["tree"] == tree_sha
    assert (
        cleanup_push_gate.evaluate_commit(
            repo_path, commit_sha, record_directory=record_dir
        ).reason.startswith("Lean gate")
    )


def test_a_failed_git_command_refuses_the_push(tmp_path: Path) -> None:
    repo_path, record_dir, _ = _create_repo_with_origin_main(tmp_path)
    commit_sha, _ = _commit_python_lines(repo_path, "mod.py", 1)
    blob_sha = run_git(repo_path, "rev-parse", "HEAD:mod.py").stdout.strip()
    blob_file = repo_path / ".git" / "objects" / blob_sha[:2] / blob_sha[2:]
    blob_file.chmod(0o600)
    blob_file.unlink()
    result = cleanup_push_gate.evaluate_commit(repo_path, commit_sha, record_directory=record_dir)
    assert "a git command failed" in result.reason


@pytest.mark.parametrize("failing", ["for-each-ref", "rev-list"])
def test_a_failed_search_for_the_branch_below_refuses_the_push(
    failing: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo_dir, record_dir, _ = _create_repo_with_origin_main(tmp_path)
    _commit_python_lines(repo_dir, "low.py", 20)
    git = ["git", "-C", str(repo_dir)]
    subprocess.run([*git, "push", "-q", "origin", "HEAD:refs/heads/feat/low"], check=True)
    _commit_python_lines(repo_dir, "high.py", 20)
    run_git = cleanup_push_gate._run_git

    def fail_one(repository: Path, all_arguments: list[str], all_git_prefix: tuple[str, ...] = ()) -> tuple[int, str]:
        if all_arguments[0] == failing:
            return 1, "git timed out after 30 seconds"
        return run_git(repository, all_arguments, all_git_prefix)

    monkeypatch.setattr(cleanup_push_gate, "_run_git", fail_one)
    evaluation = cleanup_push_gate.evaluate_commit(repo_dir, record_directory=record_dir)
    assert not evaluation.allowed
    assert "a git command failed" in evaluation.reason


@pytest.mark.parametrize("separator", ["\u00a0", "\u2028"])
def test_a_branch_below_with_a_unicode_space_in_its_name_is_found(separator: str, tmp_path: Path) -> None:
    repo_dir, record_dir, _ = _create_repo_with_origin_main(tmp_path)
    _commit_python_lines(repo_dir, "low.py", 60)
    run_git(repo_dir, "push", "-q", "origin", f"HEAD:refs/heads/feat/odd{separator}name")
    _commit_python_lines(repo_dir, "high.py", 60)
    assert cleanup_push_gate.evaluate_commit(repo_dir, record_directory=record_dir).allowed


@pytest.mark.parametrize("pushed_branch", ["zz\u00a0", "zz\u2028", "z\u00a0z", "z\u2028z"])
def test_a_pushed_branch_with_a_unicode_space_counts_all_its_lines(
    pushed_branch: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo_dir, record_dir, _ = _create_repo_with_origin_main(tmp_path)
    run_git(repo_dir, "checkout", "-q", "-b", pushed_branch)
    old_sha, _ = _commit_python_lines(repo_dir, "first.py", 60)
    run_git(repo_dir, "push", "-q", "origin", f"HEAD:refs/heads/{pushed_branch}")
    new_sha, _ = _commit_python_lines(repo_dir, "second.py", 60)
    pushed_ref = f"refs/heads/{pushed_branch}"
    stdin_bytes = f"{pushed_ref} {new_sha} {pushed_ref} {old_sha}\n".encode()
    assert cleanup_push_gate.run_pre_push_gate(stdin_bytes, ["origin"], repo_dir, record_dir) == 1
    assert "120 functional lines" in capsys.readouterr().err
    assert cleanup_push_gate.main(["check", "--repo", str(repo_dir), "--all-branches"]) == 1


def test_empty_repo_without_base_passes_gracefully(tmp_path: Path) -> None:
    empty_repo = tmp_path / "empty"
    empty_repo.mkdir()
    run_git(empty_repo, "init", "--initial-branch=main", "--quiet")
    assert (
        cleanup_push_gate.evaluate_commit(
            empty_repo, "HEAD", record_directory=tmp_path / "records"
        ).allowed
        is True
    )


def test_next_dir_and_hunk_triple_plus_lines_are_counted_accurately() -> None:
    assert cleanup_push_gate.is_generated_or_ignored_path(".next/static/app.js") is True
    diff_text = "\n".join(
        [
            "diff --git a/app.py b/app.py",
            "+++ b/app.py",
            "@@ -0,0 +1,4 @@",
            "+x = 1",
            "+++ /dev/null",
            "+y = 2",
            "+z = 3",
            "diff --git a/.next/static/chunk.js b/.next/static/chunk.js",
            "+++ b/.next/static/chunk.js",
            "@@ -0,0 +1,2 @@",
            "+console.log(1);",
            "+console.log(2);",
        ]
    )
    assert len(cleanup_push_gate.functional_added_lines(diff_text)) == 4


def test_cloud_ci_local_branch_pushed_to_main_is_not_skipped(tmp_path: Path) -> None:
    repo_path, record_dir, _ = _create_repo_with_origin_main(tmp_path)
    commit_sha, _ = _commit_python_lines(repo_path, "big.py", 120)
    zero_sha = "0" * 40
    line = f"refs/heads/claude/cloud-ci-1 {commit_sha} refs/heads/main {zero_sha}\n"
    exit_code = cleanup_push_gate.run_pre_push_gate(
        line.encode("utf-8"), ["origin"], repo_dir=repo_path, record_directory=record_dir
    )
    assert exit_code == 1


def test_ancestor_cap_50_and_targeted_ancestor_fails_over_200(tmp_path: Path) -> None:
    cap_dir = tmp_path / "cap"
    cap_dir.mkdir()
    repo_path, record_dir, base_commit = _create_repo_with_origin_main(cap_dir)
    _, cleaned_tree = _commit_python_lines(repo_path, "big.py", 600, passed_at=600)
    _write_json_record(record_dir, cleaned_tree, _full_payload(cleaned_tree, base_commit))
    for each_step in range(51):
        _commit_python_lines(repo_path, f"f_{each_step}.py", 1, prefix=f"v{each_step}")
    assert (
        cleanup_push_gate.evaluate_commit(
            repo_path, "HEAD", record_directory=record_dir
        ).reason.startswith("Cleanup push gate")
    )

    tier_dir = tmp_path / "tier"
    tier_dir.mkdir()
    tier_repo, tier_records, tier_base = _create_repo_with_origin_main(tier_dir)
    _, targeted_tree = _commit_python_lines(tier_repo, "part1.py", 120, prefix="p1")
    _write_json_record(tier_records, targeted_tree, _targeted_payload(targeted_tree, tier_base))
    tip_sha, _ = _commit_python_lines(tier_repo, "part2.py", 90, prefix="p2", passed_at=210)
    rejected = cleanup_push_gate.evaluate_commit(tier_repo, tip_sha, record_directory=tier_records)
    assert rejected.allowed is False
    assert "full-mode" in rejected.reason


def test_cli_check_stdin_all_branches_non_ascii_and_missing_repo(tmp_path: Path) -> None:
    repo_path, record_dir, _ = _create_repo_with_origin_main(tmp_path)
    run_git(repo_path, "checkout", "--quiet", "-b", "feat/café")
    commit_sha, _ = _commit_python_lines(repo_path, "café_module.py", 105)
    script_path = Path(cleanup_push_gate.__file__).resolve()
    zero_sha = "0" * 40
    stdin_payload = f"refs/heads/feat/café {commit_sha} refs/heads/feat/café {zero_sha}\n"

    stdin_run = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "check",
            "--repo",
            str(repo_path),
            "--record-dir",
            str(record_dir),
            "--stdin",
        ],
        input=stdin_payload.encode("utf-8"),
        capture_output=True,
        check=False,
    )
    assert stdin_run.returncode == 1
    assert b"targeted-mode" in stdin_run.stderr

    all_branches_run = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "check",
            "--repo",
            str(repo_path),
            "--record-dir",
            str(record_dir),
            "--all-branches",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert all_branches_run.returncode == 1

    missing_repo = tmp_path / "does-not-exist"
    assert (
        cleanup_push_gate.evaluate_commit(
            missing_repo, "HEAD", record_directory=record_dir
        ).allowed
        is True
    )
