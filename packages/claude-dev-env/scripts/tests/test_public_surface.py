"""Tests for which changes to a Python file stop a caller outside the repository."""

from __future__ import annotations

import pytest

from policy_lint.public_surface import breaks_between

_RECORD = "@dataclass(frozen=True)\nclass Row:\n x: int"
_METHOD = "class A:\n def b(self, x): ..."
_STATIC = "class A:\n @staticmethod\n def b(x): ..."
_FLAG = 'p.add_argument("--x")'
_REQUIRED_FLAG = 'p.add_argument("--x", required=True)'
_EXTRA = "a no longer takes extra"


@pytest.mark.parametrize(
    ("prior_text", "text", "all_expected"),
    [
        ("def a(): ...", "def _a(): ...", ["a is gone"]),
        ("LIMIT = 1", "", ["LIMIT is gone"]),
        ("def a(x): ...", "def a(x, y): ...", ["a now requires y"]),
        ("def a(x): ...", "def a(x, *, y): ...", ["a now requires y"]),
        ("def a(x=1): ...", "def a(x): ...", ["a x lost its default"]),
        ("def a(x, y=1): ...", "def a(x): ...", ["a no longer takes y"]),
        ("def a(x): ...", "def a(*, x): ...", ["a x moved to another position"]),
        ("def a(*x): ...", "def a(): ...", [f"{_EXTRA} positional arguments"]),
        ("def a(**x): ...", "def a(): ...", [f"{_EXTRA} keyword arguments"]),
        ("def a(): ...", "async def a(): ...", ["a changed between sync and async"]),
        (_METHOD, _METHOD.replace(", x", ""), ["A.b no longer takes x"]),
        (_STATIC, _STATIC.replace("(x)", "()"), ["A.b no longer takes x"]),
        (_RECORD, f"{_RECORD}\n y: int", ["Row.__init__ now requires y"]),
        (_FLAG, "", ["--x is gone"]),
        (_FLAG, _REQUIRED_FLAG, ["--x is now required"]),
        ("def _a(x): ...", "", []),
        ("def a(x): ...", "def a(x, y=1, *z, k=2, **w): ...", []),
        ("def a(x): ...", "from elsewhere import a", []),
        ("def a(x): ...", "from elsewhere import *", []),
        ("def a(x): ...", "if X:\n def a(x): ...\nelse:\n a = None", []),
        ("def a(x): ...", "try:\n pass\nexcept E:\n def a(x): ...", []),
        (_METHOD, "class A(Base):\n pass", []),
        (_RECORD, f"{_RECORD}\n y: int = 1", []),
    ],
)
def test_should_report_only_changes_an_old_caller_cannot_survive(
    prior_text: str, text: str, all_expected: list[str]
) -> None:
    all_breaks = breaks_between(prior_text, text)

    assert [f"{each.name} {each.reason}" for each in all_breaks] == all_expected


def test_should_point_at_the_changed_line() -> None:
    (only_break,) = breaks_between("def a(x): ...", "\n\ndef a(): ...")

    assert only_break.line == 3
