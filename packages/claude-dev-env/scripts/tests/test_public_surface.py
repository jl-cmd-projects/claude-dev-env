"""Tests for which changes stop a caller outside the repository."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from policy_lint import registry
from policy_lint.config import constants
from policy_lint.engine import lint
from policy_lint.model import LintRequest
from policy_lint.public_surface import breaks_between, outside_caller_diagnostics

_RECORD = "@dataclass(frozen=True)\nclass Row:\n x: int"
_METHOD = "class A:\n def b(self, x): ..."
_STATIC = "class A:\n @staticmethod\n def b(x): ..."
_BARE = "class A:\n pass"
_BUILT = "class A:\n def __init__(self, x): ..."
_GETTER = "class A:\n @property\n def b(self): ..."
_SETTER = f"{_GETTER}\n @b.setter\n def b(self, value): ..."
_FLAG = 'p.add_argument("--x")'
_REQUIRED_FLAG = 'p.add_argument("--x", required=True)'
_COMMAND = 's.add_parser("go")'

_PACKAGE_ROOT = Path(__file__).resolve().parents[2]
_LIST = "scripts/outside-callers.json"
_LISTED = "scripts/listed.py"
_TEXT = 'def read(path, limit=1): ...\n\n\nparser.add_argument("--base")\n'
_NEW_FLAG = _TEXT.replace("--base", "--from")
_RETIRED = json.dumps({"files": {_LISTED: ["--base is gone"]}})
_BASE = {
    _LIST: json.dumps({"files": {_LISTED: []}}),
    _LISTED: _TEXT,
    "scripts/free.py": _TEXT,
}
_FLAG_GONE = ("--base is gone", 1)
_FILE_GONE = ("listed.py is deleted or moved", 1)


@pytest.mark.parametrize(
    ("prior_text", "text", "all_expected"),
    [
        ("def a(): ...", "def _a(): ...", ["a is gone"]),
        ("LIMIT = 1", "", ["LIMIT is gone"]),
        ("def a(x): ...", "def a(x, y): ...", ["a y is now required"]),
        ("def a(x): ...", "def a(x, *, y): ...", ["a y is now required"]),
        ("def a(x=1): ...", "def a(x): ...", ["a x is now required"]),
        (
            "def a(x, y=1): ...",
            "def a(x): ...",
            ["a no longer takes y as argument 2", "a no longer takes y by name"],
        ),
        ("def a(x): ...", "def a(*, x): ...", ["a no longer takes x as argument 1"]),
        (
            "def a(*x): ...",
            "def a(): ...",
            ["a no longer takes extra positional arguments"],
        ),
        (
            "def a(**x): ...",
            "def a(): ...",
            ["a no longer takes extra named arguments"],
        ),
        ("def a(): ...", "async def a(): ...", ["a no longer takes a plain call"]),
        ("def a(x): ...", "def a(**x): ...", ["a no longer takes x as argument 1"]),
        ("def a(x): ...", "def a(x, /): ...", ["a no longer takes x by name"]),
        (_STATIC, _METHOD, ["A.b self is now required"]),
        (
            _GETTER,
            _METHOD,
            ["A.b x is now required", "A.b no longer takes a read without a call"],
        ),
        (_BARE, _BUILT, ["A.__init__ x is now required"]),
        (_METHOD.replace("A:", "A(B):"), _BARE, ["A.b is gone"]),
        ("from elsewhere import a", "", ["a is gone"]),
        (
            _METHOD,
            _METHOD.replace(", x", ""),
            ["A.b no longer takes x as argument 1", "A.b no longer takes x by name"],
        ),
        (
            _STATIC,
            _STATIC.replace("(x)", "()"),
            ["A.b no longer takes x as argument 1", "A.b no longer takes x by name"],
        ),
        (_RECORD, f"{_RECORD}\n y: int", ["Row.__init__ y is now required"]),
        (_FLAG, "", ["--x is gone"]),
        (_FLAG, _REQUIRED_FLAG, ["--x is now required"]),
        ("", _REQUIRED_FLAG, ["--x is now required"]),
        (f"{_FLAG}\n{_REQUIRED_FLAG}", _REQUIRED_FLAG, ["--x is gone"]),
        (f"{_FLAG}\n{_FLAG}", f"{_FLAG}\n{_REQUIRED_FLAG}", ["--x is now required"]),
        (_COMMAND, "", ["go is gone"]),
        (
            _RECORD,
            f"{_RECORD}\n y: int = field(repr=False)",
            ["Row.__init__ y is now required"],
        ),
        ("def _a(x): ...", "", []),
        ("def a(x): ...", "def a(x, y=1, *z, k=2, **w): ...", []),
        ("def a(x): ...", "from elsewhere import a", []),
        ("def a(x): ...", "from elsewhere import *", []),
        ("def a(x): ...", "if X:\n def a(x): ...\nelse:\n a = None", []),
        ("def a(x): ...", "try:\n pass\nexcept E:\n def a(x): ...", []),
        (_METHOD, "class A(Base):\n pass", []),
        ("def a(x): ...", "for each in b:\n pass\nelse:\n def a(x): ...", []),
        ("def a(x): ...", "try:\n pass\nfinally:\n def a(x): ...", []),
        ("import os\nos.environ['A'] = b", "", []),
        ("from __future__ import annotations", "", []),
        (_GETTER, _SETTER, []),
        ("class A:\n def __init__(self): ...", _BARE, []),
        (_RECORD, f"{_RECORD}\n y: int = 1", []),
        (_RECORD, _RECORD.replace(" x", " K: ClassVar[int]\n x"), []),
        (_FLAG, "p.add_argument(X_FLAG)", []),
        (_COMMAND, f'{_COMMAND}\ns.add_parser("new")\n{_REQUIRED_FLAG}', []),
    ],
)
def test_should_report_only_changes_an_old_caller_cannot_survive(
    prior_text: str, text: str, all_expected: list[str]
) -> None:
    all_breaks = breaks_between(prior_text, text)

    assert [each.text for each in all_breaks] == all_expected


def test_should_point_at_the_changed_line() -> None:
    (only_break,) = breaks_between("def a(): ...", "\n\ndef a(x): ...")

    assert only_break.line == 3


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
            [_FLAG_GONE, ("read limit is now required", 1)],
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

    report = lint(LintRequest.base(tmp_path, "HEAD"), (only_rule,))

    assert report.failed_rules == ()
    assert [
        (each.message.split(",")[0], each.location.start_line)
        for each in report.diagnostics
    ] == all_expected


def test_should_list_only_files_that_exist() -> None:
    list_text = (_PACKAGE_ROOT / _LIST).read_text("utf-8")
    all_files = json.loads(list_text)[constants.OUTSIDE_CALLERS_FILES_KEY]

    assert [each for each in all_files if not (_PACKAGE_ROOT / each).is_file()] == []
