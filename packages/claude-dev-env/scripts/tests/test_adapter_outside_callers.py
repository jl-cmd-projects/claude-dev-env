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
_LIST = "scripts/outside-callers.json"
_LISTED = "scripts/listed.py"
_FREE = "scripts/free.py"
_TEXT = (
    'def read(path, limit=1):\n    """Read."""\n\n\n'
    'def start(parser):\n    """Start."""\n    parser.add_argument("--base")\n'
)
_NEW_FLAG = _TEXT.replace("--base", "--from")
_RETIRED = json.dumps({"files": {_LISTED: ["--base"]}})
_BASE = {_LIST: json.dumps({"files": {_LISTED: []}}), _LISTED: _TEXT, _FREE: _TEXT}
_FLAG_GONE = ("--base is gone", 1)
_FILE_GONE = ("listed.py is deleted or moved", 1)


def _git(repository_root: Path, *all_arguments: str) -> None:
    subprocess.run(["git", *all_arguments], cwd=repository_root, check=True)


def _stage(repository_root: Path, text_by_path: dict[str, str | None]) -> None:
    for each_path, each_text in text_by_path.items():
        target = repository_root / constants.OUTSIDE_CALLERS_PACKAGE_PATH / each_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(each_text or "", "utf-8")
        if each_text is None:
            target.unlink()
    _git(repository_root, "add", "-A")


@pytest.mark.parametrize(
    ("base", "change", "all_expected"),
    [
        (
            {},
            {_LISTED: _NEW_FLAG.replace("limit=1", "limit")},
            [_FLAG_GONE, ("read limit lost its default", 1)],
        ),
        ({}, {_FREE: ""}, []),
        ({}, {_LISTED: _TEXT.replace("limit=1", "limit=1, *, is_deep=False")}, []),
        ({}, {_LISTED: None}, [_FILE_GONE]),
        ({}, {_LISTED: None, "scripts/moved.py": _TEXT}, [_FILE_GONE]),
        ({}, {_LIST: _RETIRED, _LISTED: _NEW_FLAG}, [_FLAG_GONE]),
        ({_LIST: _RETIRED}, {_LISTED: _NEW_FLAG}, []),
        ({}, {_LIST: None}, [("outside-callers.json is deleted or moved", 1)]),
        ({_LIST: None}, {_LISTED: ""}, []),
    ],
)
def test_should_report_only_what_breaks_outside_callers(
    tmp_path: Path,
    base: dict[str, str | None],
    change: dict[str, str | None],
    all_expected: list[tuple[str, int]],
) -> None:
    _git(tmp_path, "init", "-q")
    _stage(tmp_path, _BASE | base)
    _git(
        tmp_path,
        *("-c", "user.name=t", "-c", "user.email=t@example.com"),
        *("-c", "core.hooksPath=/dev/null", "commit", "-qm", "base"),
    )
    _stage(tmp_path, change)
    (only_rule,) = (
        each_rule
        for each_rule in registry.default_registry()
        if each_rule.check is outside_caller_diagnostics
    )

    report = lint(LintRequest.staged(tmp_path), (only_rule,))

    assert report.failed_rules == ()
    assert [
        (each.message.split(",")[0], each.location.start_line)
        for each in report.diagnostics
    ] == all_expected


def test_should_list_only_files_that_exist() -> None:
    list_text = (_PACKAGE_ROOT / _LIST).read_text("utf-8")
    all_files = json.loads(list_text)[constants.OUTSIDE_CALLERS_FILES_KEY]

    assert [each for each in all_files if not (_PACKAGE_ROOT / each).is_file()] == []
