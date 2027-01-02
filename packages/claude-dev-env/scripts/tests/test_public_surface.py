"""Tests for which changes to a Python file stop a caller outside the repository."""

from __future__ import annotations

import pytest

from policy_lint.public_surface import breaks_between

_RECORD = "@dataclass(frozen=True)\nclass Row:\n"


def _reasons(prior_text: str, text: str) -> list[str]:
    return [f"{each.name} {each.reason}" for each in breaks_between(prior_text, text)]


@pytest.mark.parametrize(
    ("prior_text", "text", "expected"),
    [
        ("def a(): ...", "def _a(): ...", "a is gone"),
        ("LIMIT = 1", "", "LIMIT is gone"),
        ("def a(x): ...", "def a(x, y): ...", "a now requires y"),
        ("def a(x): ...", "def a(x, *, y): ...", "a now requires y"),
        ("def a(x=1): ...", "def a(x): ...", "a x lost its default"),
        ("def a(x, y=1): ...", "def a(x): ...", "a no longer takes y"),
        ("def a(x): ...", "def a(*, x): ...", "a x moved to another position"),
        (
            "def a(*x): ...",
            "def a(): ...",
            "a no longer takes extra positional arguments",
        ),
        (
            "def a(**x): ...",
            "def a(): ...",
            "a no longer takes extra keyword arguments",
        ),
        ("def a(): ...", "async def a(): ...", "a changed between sync and async"),
        (
            "class A:\n def b(self, x): ...",
            "class A:\n def b(self): ...",
            "A.b no longer takes x",
        ),
        (
            "class A:\n @staticmethod\n def b(x): ...",
            "class A:\n @staticmethod\n def b(): ...",
            "A.b no longer takes x",
        ),
        (
            f"{_RECORD} x: int",
            f"{_RECORD} x: int\n y: int",
            "Row.__init__ now requires y",
        ),
        ('p.add_argument("--x")', "", "--x is gone"),
        (
            'p.add_argument("--x")',
            'p.add_argument("--x", required=True)',
            "--x is now required",
        ),
    ],
)
def test_should_report_a_change_an_old_caller_cannot_survive(
    prior_text: str, text: str, expected: str
) -> None:
    assert _reasons(prior_text, text) == [expected]


@pytest.mark.parametrize(
    ("prior_text", "text"),
    [
        ("def _a(x): ...", ""),
        ("def a(x): ...", "def a(x, y=1, *z, k=2, **w): ..."),
        ("def a(x): ...", "from elsewhere import a"),
        ("def a(x): ...", "from elsewhere import *"),
        ("def a(x): ...", "if X:\n def a(x): ...\nelse:\n a = None"),
        ("def a(x): ...", "try:\n pass\nexcept E:\n def a(x): ..."),
        ("class A:\n def b(self): ...", "class A(Base):\n pass"),
        (f"{_RECORD} x: int", f"{_RECORD} x: int\n y: int = 1"),
    ],
)
def test_should_pass_a_change_every_old_caller_survives(
    prior_text: str, text: str
) -> None:
    assert _reasons(prior_text, text) == []


def test_should_point_at_the_changed_line() -> None:
    (only_break,) = breaks_between("def a(x): ...", "\n\ndef a(): ...")

    assert only_break.line == 3
