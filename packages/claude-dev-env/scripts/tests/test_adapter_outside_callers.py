"""Tests for the outside-callers rule over staged changes in a git repository."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from policy_lint import registry
from policy_lint.adapter_outside_callers import outside_caller_diagnostics
from policy_lint.config import constants
from policy_lint.engine import lint
from policy_lint.model import LintRequest

_PACKAGE_ROOT = Path(__file__).resolve().parents[2]
_LISTED = "scripts/listed.py"
_TEXT = (
    'def read(path, limit=1):\n    """Read."""\n\n\n'
    'def start(parser):\n    """Start."""\n    parser.add_argument("--base")\n'
)


def _git(repository_root: Path, *all_arguments: str) -> None:
    subprocess.run(["git", *all_arguments], cwd=repository_root, check=True)


def _write(repository_root: Path, package_path: str, text: str) -> Path:
    target = repository_root / constants.OUTSIDE_CALLERS_PACKAGE_PATH / package_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, "utf-8")
    return target


def _write_list(repository_root: Path, *all_retired_names: str) -> Path:
    return _write(
        repository_root,
        "scripts/outside-callers.json",
        json.dumps({"files": {_LISTED: list(all_retired_names)}}),
    )


def _commit(repository_root: Path) -> None:
    _git(repository_root, "add", "-A")
    _git(
        repository_root,
        *("-c", "user.name=t", "-c", "user.email=t@example.com"),
        *("-c", "core.hooksPath=/dev/null", "commit", "-qm", "base"),
    )


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    _write_list(tmp_path)
    _write(tmp_path, _LISTED, _TEXT)
    _write(tmp_path, "scripts/free.py", _TEXT)
    _commit(tmp_path)
    return tmp_path


def _findings(repository_root: Path) -> tuple[tuple[str, int], ...]:
    _git(repository_root, "add", "-A")
    only_rule = tuple(
        each_rule
        for each_rule in registry.default_registry()
        if each_rule.rule_id == constants.OUTSIDE_CALLERS_RULE_ID
    )
    report = lint(LintRequest.staged(repository_root), only_rule)
    assert report.failed_rules == ()
    return tuple(
        (each.message.split(",")[0], each.location.start_line)
        for each in report.diagnostics
        if each.location is not None
    )


def test_should_report_a_broken_name_and_flag_in_a_listed_file(
    repository: Path,
) -> None:
    _write(
        repository,
        _LISTED,
        _TEXT.replace("limit=1", "limit").replace("--base", "--from"),
    )

    assert _findings(repository) == (
        ("--base is gone", 1),
        ("read limit lost its default", 1),
    )


def test_should_pass_a_break_in_a_file_nobody_outside_uses(repository: Path) -> None:
    _write(repository, "scripts/free.py", "")

    assert _findings(repository) == ()


def test_should_pass_a_compatible_change(repository: Path) -> None:
    _write(repository, _LISTED, _TEXT.replace("limit=1", "limit=1, *, is_deep=False"))

    assert _findings(repository) == ()


@pytest.mark.parametrize("new_path", [None, "scripts/moved.py"])
def test_should_report_a_listed_file_that_is_deleted_or_moved(
    repository: Path, new_path: str | None
) -> None:
    listed_file = _write(repository, _LISTED, _TEXT)
    if new_path:
        _write(repository, new_path, _TEXT)
    listed_file.unlink()

    assert _findings(repository) == (("listed.py is deleted or moved", 1),)


def test_should_report_a_name_retired_in_the_change_that_removes_it(
    repository: Path,
) -> None:
    _write_list(repository, "--base")
    _write(repository, _LISTED, _TEXT.replace("--base", "--from"))

    assert _findings(repository) == (("--base is gone", 1),)


def test_should_pass_a_name_retired_by_an_earlier_change(repository: Path) -> None:
    _write_list(repository, "--base")
    _commit(repository)
    _write(repository, _LISTED, _TEXT.replace("--base", "--from"))

    assert _findings(repository) == ()


def test_should_report_the_list_itself_being_deleted(repository: Path) -> None:
    _write_list(repository).unlink()

    assert _findings(repository) == (("outside-callers.json is deleted or moved", 1),)


def test_should_pass_a_repository_without_a_list(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q")
    _write(tmp_path, _LISTED, _TEXT)
    _commit(tmp_path)
    _write(tmp_path, _LISTED, "")

    assert _findings(tmp_path) == ()


def test_outside_caller_diagnostics_should_be_the_registered_check() -> None:
    assert outside_caller_diagnostics in {
        each_rule.check for each_rule in registry.default_registry()
    }


def test_should_list_only_files_that_exist() -> None:
    list_text = (_PACKAGE_ROOT / "scripts/outside-callers.json").read_text("utf-8")
    all_files = json.loads(list_text)[constants.OUTSIDE_CALLERS_FILES_KEY]

    assert [each for each in all_files if not (_PACKAGE_ROOT / each).is_file()] == []
