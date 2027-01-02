"""End-to-end test of the outside-callers check through the lint command."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

_TESTS_DIRECTORY = Path(__file__).resolve().parent
if str(_TESTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIRECTORY))

from policy_lint.config import constants
from repository_policy_test_support import commit_tracked_files, run_git, write_text

_PACKAGE_ROOT = Path(__file__).resolve().parents[2]
_LIST = "scripts/outside-callers.json"
_LISTED = "scripts/listed.py"
_TEXT = '\n\ndef read(path, limit=1): ...\n\n\nparser.add_argument("--base")\n'
_NEW_FLAG = _TEXT.replace("--base", "--from")
_RETIRED = json.dumps({"files": {_LISTED: ["--base is gone"]}})
_BASE = {
    _LIST: json.dumps({"files": {_LISTED: []}}),
    _LISTED: _TEXT,
    "scripts/free.py": _TEXT,
}
_FLAG_GONE = ("--base is gone", 1)
_FILE_GONE = ("listed.py is deleted or moved", 1)


def _commit(repository_root: Path, text_by_path: dict[str, str | None]) -> None:
    for each_path, each_text in text_by_path.items():
        target = repository_root / constants.OUTSIDE_CALLERS_PACKAGE_PATH / each_path
        write_text(target, each_text or "")
        if each_text is None:
            target.unlink()
    commit_tracked_files(repository_root)


@pytest.mark.parametrize(
    ("base", "change", "all_expected"),
    [
        (
            {},
            {_LISTED: _NEW_FLAG.replace("limit=1", "limit")},
            [_FLAG_GONE, ("read limit is now required", 3)],
        ),
        ({}, {"scripts/free.py": ""}, []),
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
    run_git(tmp_path, ("init", "-q"))
    _commit(tmp_path, _BASE | base)
    _commit(tmp_path, change)
    command = [sys.executable, str(_PACKAGE_ROOT / "scripts/cde_lint.py")]

    completed = subprocess.run(
        [*command, "--base", "HEAD~1", "--format", "json"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    report = json.loads(completed.stdout)
    assert report["failed_rules"] == []
    assert [
        (each_found["message"].split(",")[0], each_found["location"]["start_line"])
        for each_found in report["diagnostics"]
        if each_found["rule_id"] == constants.OUTSIDE_CALLERS_RULE_ID
    ] == all_expected
    assert completed.returncode == 1 or not all_expected


def test_should_list_only_files_that_exist() -> None:
    list_text = (_PACKAGE_ROOT / _LIST).read_text("utf-8")
    all_files = json.loads(list_text)[constants.OUTSIDE_CALLERS_FILES_KEY]

    assert [each for each in all_files if not (_PACKAGE_ROOT / each).is_file()] == []
