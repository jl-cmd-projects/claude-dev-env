"""Tests for which changes stop a caller outside the repository."""

from __future__ import annotations

import pytest
from policy_lint.public_surface import breaks_between

_RECORD = "@dataclass(frozen=True)\nclass Row:\n x: int"
_METHOD = "class A:\n def b(self, x): ..."
_PARENT = _METHOD.replace("A:", "B:")
_CHILD = "class A(B):\n pass"
_STATIC = "class A:\n @staticmethod\n def b(x): ..."
_BARE = "class A:\n pass"
_BUILT = "class A:\n def __init__(self, x): ..."
_GETTER = "class A:\n @property\n def b(self): ..."
_SETTER = f"{_GETTER}\n @b.setter\n def b(self, value): ..."
_FLAG = 'p.add_argument("--x")'
_REQUIRED_FLAG = 'p.add_argument("--x", required=True)'
_COMMAND = 's.add_parser("go")'
_ROOT = f"p = ArgumentParser()\n{_COMMAND}"
_GO = f"p = {_COMMAND}"
_NEW = f'{_COMMAND}\np = s.add_parser("new")'
_ARGUMENT_GONE = [
    "A.b no longer takes x as argument 1",
    "A.b no longer takes x by name",
]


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
        ("def a(*x): ...", "def a(): ...", ["a no longer takes *args"]),
        ("def a(**x): ...", "def a(): ...", ["a no longer takes **kwargs"]),
        ("def a(): ...", "async def a(): ...", ["a no longer takes a plain call"]),
        ("def a(x): ...", "def a(**x): ...", ["a no longer takes x as argument 1"]),
        ("def a(x): ...", "def a(x, /): ...", ["a no longer takes x by name"]),
        (_STATIC, _METHOD, ["A.b self is now required"]),
        (
            _GETTER,
            _METHOD,
            ["A.b x is now required", "A.b no longer takes a plain read"],
        ),
        (_BARE, _BUILT, ["A.__init__ x is now required"]),
        (_METHOD.replace("A:", "A(B):"), _BARE, ["A.b is gone"]),
        ("from elsewhere import a", "", ["a is gone"]),
        (_METHOD, _METHOD.replace(", x", ""), _ARGUMENT_GONE),
        (_STATIC, _STATIC.replace("(x)", "()"), _ARGUMENT_GONE),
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
        ("def a(): ...", "a = None", ["a no longer takes a plain call"]),
        (_BARE, "A: str = 'b'", ["A no longer takes a plain call"]),
        (_METHOD, "class A(Base):\n pass", ["A.b is gone"]),
        (_METHOD, f"class B: ...\n{_CHILD}", ["A.b is gone"]),
        (f"{_PARENT}\n{_CHILD}", f"{_PARENT}\n{_BARE}", ["A.b is gone"]),
        ("def a(x): ...", "def a(y, /): ...", ["a no longer takes x by name"]),
        ("def a(x, /): ...", "def a(y, x, /): ...", ["a argument 2 is now required"]),
        ("def a(x, y, /): ...", "def a(y, /): ...", ["a no longer takes argument 2"]),
        (_ROOT, f"{_ROOT}\n{_REQUIRED_FLAG}", ["--x is now required"]),
        (_GO, f"{_GO}\n{_REQUIRED_FLAG}", ["--x is now required"]),
        (
            "p.add_argument(X)",
            "p.add_argument(X, required=True)",
            ["a flag named by a constant is now required"],
        ),
        ("def _a(x): ...", "", []),
        ("def a(x): ...", "def a(x, y=1, *z, k=2, **w): ...", []),
        ("def a(x): ...", "from elsewhere import a", []),
        ("def a(x): ...", "from elsewhere import *", []),
        ("def a(x): ...", "if X:\n def a(x): ...\nelse:\n a = None", []),
        ("def a(x): ...", "try:\n pass\nexcept E:\n def a(x): ...", []),
        ("def a(): ...", "try:\n from b import a\nexcept E:\n a = None", []),
        ("def a(): ...", "a = partial(b)", []),
        (_GETTER, "class A:\n b = 1", []),
        (_METHOD, f"{_PARENT}\n{_CHILD}", []),
        ("def a(x, /): ...", "def a(y): ...", []),
        ("class A:\n def b(self, x, /): ...", _METHOD.replace("x", "y"), []),
        ('p.add_argument("path")', 'p.add_argument("source")', []),
        (_COMMAND, f"{_NEW}\n{_REQUIRED_FLAG}", []),
        (_GO, f"{_GO}\n{_NEW}\n{_REQUIRED_FLAG}", []),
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

    assert [each_text for _, each_text in all_breaks] == all_expected
