"""End-to-end test of the mod version check through the policy command."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_TESTS_DIRECTORY = Path(__file__).resolve().parent
if str(_TESTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIRECTORY))

from repository_policy_test_support import (
    commit_tracked_files,
    run_git,
    run_policy,
    seed_clean_repository,
    write_text,
)

_MOD = "packages/strip"
_DRAWING = "hooks/register.tsx"


def _commit_mod(repository_root: Path, version: str, all_files: dict[str, str]) -> None:
    write_text(
        repository_root / _MOD / ".claude-plugin/plugin.json",
        json.dumps({"name": "strip", "version": version}),
    )
    for each_path, each_text in all_files.items():
        write_text(repository_root / _MOD / each_path, each_text)
    commit_tracked_files(repository_root)


def _assert_reused(repository_root: Path, version: str, changed_file: str = "") -> None:
    exit_code, stdout_text, _stderr_text = run_policy(repository_root)
    assert exit_code == 1
    assert stdout_text.startswith(
        f"mod-version: {_MOD}: defect: version {version} already names other files at "
    )
    assert f"(first difference: {_MOD}/{changed_file}" in stdout_text


@pytest.fixture
def mod_repository(tmp_path: Path) -> Path:
    repository_root = seed_clean_repository(tmp_path / "repo")
    _commit_mod(repository_root, "0.6.0", {_DRAWING: "gray mark"})
    return repository_root


def test_should_refuse_new_files_under_a_used_number(mod_repository: Path) -> None:
    _commit_mod(mod_repository, "0.6.0", {_DRAWING: "green mark"})
    _assert_reused(mod_repository, "0.6.0", _DRAWING)

    _commit_mod(mod_repository, "0.6.1", {})
    assert run_policy(mod_repository) == (0, "", "")


@pytest.mark.parametrize(
    "bad_manifest",
    [
        '{"name": "strip"}',
        '{"version": "0.6.1",}',
        '{"version": " "}',
    ],
)
def test_should_name_an_unreadable_manifest_until_it_is_fixed(
    mod_repository: Path, bad_manifest: str
) -> None:
    write_text(mod_repository / _MOD / ".claude-plugin/plugin.json", bad_manifest)
    commit_tracked_files(mod_repository)
    exit_code, stdout_text, _stderr_text = run_policy(mod_repository)
    assert exit_code == 1
    assert f"mod-version: {_MOD}/.claude-plugin/plugin.json: defect: " in stdout_text

    _commit_mod(mod_repository, "0.6.1", {})
    assert run_policy(mod_repository) == (0, "", "")


def test_should_refuse_a_checkout_without_the_full_history(
    mod_repository: Path, tmp_path: Path
) -> None:
    _commit_mod(mod_repository, "0.6.0", {_DRAWING: "green mark"})
    shallow_checkout = tmp_path / "shallow"
    run_git(
        tmp_path,
        ("clone", "-q", "--depth=1", mod_repository.as_uri(), str(shallow_checkout)),
    )
    exit_code, stdout_text, _stderr_text = run_policy(shallow_checkout)
    assert exit_code == 1
    assert "defect: this checkout" in stdout_text
    assert "run git fetch --unshallow" in stdout_text


@pytest.mark.parametrize("loaded_path", ["commands/run.test.md", "skills/x/README.md"])
def test_should_refuse_a_loaded_file_with_a_test_like_name(
    mod_repository: Path, loaded_path: str
) -> None:
    _commit_mod(mod_repository, "0.6.0", {loaded_path: "new words"})
    _assert_reused(mod_repository, "0.6.0", loaded_path)


def test_should_refuse_a_return_to_an_older_number(mod_repository: Path) -> None:
    _commit_mod(mod_repository, "0.6.1", {_DRAWING: "green mark"})
    _commit_mod(mod_repository, "0.6.0", {_DRAWING: "blue mark"})
    _assert_reused(mod_repository, "0.6.0")


@pytest.mark.parametrize("merge_strategy", ["ort", "ours"])
def test_should_refuse_two_branches_that_took_one_number(
    mod_repository: Path, merge_strategy: str
) -> None:
    run_git(mod_repository, ("checkout", "-q", "-b", "other"))
    _commit_mod(mod_repository, "0.6.1", {"hooks/steps.ts": "steps"})
    run_git(mod_repository, ("checkout", "-q", "main"))
    _commit_mod(mod_repository, "0.6.1", {_DRAWING: "green mark"})
    run_git(mod_repository, ("merge", "-q", "--no-edit", "-s", merge_strategy, "other"))
    _assert_reused(mod_repository, "0.6.1")


def test_should_refuse_a_number_main_took_after_the_branch_left_it(
    mod_repository: Path, tmp_path: Path
) -> None:
    clone = tmp_path / "clone"
    run_git(tmp_path, ("clone", "-q", mod_repository.as_uri(), str(clone)))
    _commit_mod(clone, "0.6.1", {_DRAWING: "green mark"})
    _commit_mod(mod_repository, "0.6.1", {_DRAWING: "blue mark"})
    assert run_policy(clone) == (0, "", "")

    run_git(clone, ("fetch", "-q", "origin"))
    _assert_reused(clone, "0.6.1")


def test_should_judge_the_commit_and_not_an_unsaved_raise(mod_repository: Path) -> None:
    _commit_mod(mod_repository, "0.6.0", {_DRAWING: "green mark"})
    write_text(
        mod_repository / _MOD / ".claude-plugin/plugin.json",
        json.dumps({"name": "strip", "version": "0.6.1"}),
    )
    _assert_reused(mod_repository, "0.6.0")


def test_should_judge_the_commit_and_not_a_staged_removal(mod_repository: Path) -> None:
    _commit_mod(mod_repository, "0.6.0", {_DRAWING: "green mark"})
    run_git(mod_repository, ("rm", "-q", f"{_MOD}/.claude-plugin/plugin.json"))
    _assert_reused(mod_repository, "0.6.0")


def test_should_refuse_a_number_a_preview_branch_took(
    mod_repository: Path, tmp_path: Path
) -> None:
    run_git(mod_repository, ("checkout", "-q", "-b", "strip--preview"))
    _commit_mod(mod_repository, "0.6.0", {_DRAWING: "red mark"})
    _commit_mod(mod_repository, "0.6.1", {_DRAWING: "blue mark"})
    run_git(mod_repository, ("checkout", "-q", "main"))
    clone = tmp_path / "clone"
    run_git(tmp_path, ("clone", "-q", mod_repository.as_uri(), str(clone)))
    assert run_policy(clone) == (0, "", "")

    _commit_mod(clone, "0.6.1", {_DRAWING: "green mark"})
    _assert_reused(clone, "0.6.1")

    _commit_mod(clone, "0.6.2", {})
    assert run_policy(clone) == (0, "", "")


def test_should_pass_a_branch_that_left_main_before_main_raised_the_number(
    mod_repository: Path, tmp_path: Path
) -> None:
    run_git(mod_repository, ("checkout", "-q", "-b", "strip--preview"))
    _commit_mod(mod_repository, "0.6.0", {_DRAWING: "red mark"})
    run_git(mod_repository, ("checkout", "-q", "main"))
    clone = tmp_path / "clone"
    run_git(tmp_path, ("clone", "-q", mod_repository.as_uri(), str(clone)))
    _commit_mod(mod_repository, "0.6.1", {_DRAWING: "blue mark"})
    run_git(clone, ("fetch", "-q", "origin"))
    assert run_policy(clone) == (0, "", "")


def test_should_keep_reading_previews_after_main_and_the_branch_merge_each_other(
    mod_repository: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_git(mod_repository, ("checkout", "-q", "-b", "strip--preview"))
    _commit_mod(mod_repository, "0.6.1", {_DRAWING: "blue mark"})
    run_git(mod_repository, ("checkout", "-q", "-b", "topic", "main"))
    _commit_mod(mod_repository, "0.6.1", {_DRAWING: "green mark"})
    run_git(mod_repository, ("tag", "first-topic"))
    run_git(mod_repository, ("checkout", "-q", "main"))
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2099-01-01T00:00:00Z")
    _commit_mod(mod_repository, "0.6.0", {"README.md": "Later than the topic."})
    run_git(mod_repository, ("tag", "first-main"))
    run_git(mod_repository, ("merge", "-q", "--no-ff", "--no-edit", "first-topic"))
    clone = tmp_path / "clone"
    run_git(tmp_path, ("clone", "-q", mod_repository.as_uri(), str(clone)))
    run_git(clone, ("checkout", "-q", "topic"))
    run_git(clone, ("merge", "-q", "--no-ff", "--no-edit", "first-main"))
    _assert_reused(clone, "0.6.1", _DRAWING)


def test_should_judge_a_branch_that_shares_no_commit_with_main(
    mod_repository: Path, tmp_path: Path
) -> None:
    clone = tmp_path / "clone"
    run_git(tmp_path, ("clone", "-q", mod_repository.as_uri(), str(clone)))
    run_git(clone, ("checkout", "-q", "--orphan", "alone"))
    _commit_mod(clone, "0.6.1", {_DRAWING: "green mark"})
    assert run_policy(clone) == (0, "", "")

    _commit_mod(clone, "0.6.0", {})
    _assert_reused(clone, "0.6.0", _DRAWING)


@pytest.mark.parametrize(
    "unshipped_path",
    [
        "README.md",
        "e2e/states.e2e.mjs",
        "tests/inventory.json",
        "hooks/register.e2e.test.tsx",
    ],
)
def test_should_keep_the_number_for_files_a_session_never_loads(
    mod_repository: Path, unshipped_path: str
) -> None:
    _commit_mod(mod_repository, "0.6.0", {unshipped_path: "new words"})
    assert run_policy(mod_repository) == (0, "", "")
