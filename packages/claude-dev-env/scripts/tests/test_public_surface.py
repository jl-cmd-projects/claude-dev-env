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
_ARGUMENT_GONE = ["A.b x at place 1 is gone", "A.b x by name is gone"]
_READ_GONE = ["A.b plain read is gone", "A.b x is now required"]
_UNREAD = "p.add_argument(X)"
_UNREAD_REQUIRED = ["a flag named by a constant is now required"]
_FIELD_ADDED = ["Row.__init__ y is now required"]


@pytest.mark.parametrize(
    ("prior_text", "text", "all_expected"),
    [
        ("def a(): ...", "def _a(): ...", ["a is gone"]),
        ("LIMIT = 1", "", ["LIMIT is gone"]),
        ("def a(x): ...", "def a(x, y): ...", ["a y is now required"]),
        ("def a(x): ...", "def a(x, *, y): ...", ["a y is now required"]),
        ("def a(x=1): ...", "def a(x): ...", ["a x is now required"]),
        ("def a(x): ...", "def a(*, x): ...", ["a x at place 1 is gone"]),
        ("def a(*x): ...", "def a(): ...", ["a *args is gone"]),
        ("def a(**x): ...", "def a(): ...", ["a **kwargs is gone"]),
        ("def a(): ...", "async def a(): ...", ["a plain call is gone"]),
        ("def a(x): ...", "def a(**x): ...", ["a x at place 1 is gone"]),
        ("def a(x): ...", "def a(x, /): ...", ["a x by name is gone"]),
        (_STATIC, _METHOD, ["A.b self is now required"]),
        (_GETTER, _METHOD, _READ_GONE),
        (_BARE, _BUILT, ["A.__init__ x is now required"]),
        (_METHOD.replace("A:", "A(B):"), _BARE, ["A.b is gone"]),
        ("from elsewhere import a", "", ["a is gone"]),
        (_METHOD.replace("x", "x=1"), _METHOD.replace(", x", ""), _ARGUMENT_GONE),
        (_STATIC, _STATIC.replace("(x)", "()"), _ARGUMENT_GONE),
        (_RECORD, f"{_RECORD}\n y: int", _FIELD_ADDED),
        (_RECORD, f"{_RECORD}\n y: int = field(repr=False)", _FIELD_ADDED),
        (_FLAG, "", ["--x is gone"]),
        (_FLAG, _REQUIRED_FLAG, ["--x is now required"]),
        ("", _REQUIRED_FLAG, ["--x is now required"]),
        (f"{_FLAG}\n{_REQUIRED_FLAG}", _REQUIRED_FLAG, ["--x is gone"]),
        (f"{_FLAG}\n{_FLAG}", f"{_FLAG}\n{_REQUIRED_FLAG}", ["--x is now required"]),
        (_COMMAND, "", ["go is gone"]),
        ("def a(): ...", "a = None", ["a plain call is gone"]),
        (_BARE, "A: str = 'b'", ["A plain call is gone"]),
        (_METHOD, "class A(Base):\n pass", ["A.b is gone"]),
        (_METHOD, f"class B: ...\n{_CHILD}", ["A.b is gone"]),
        (f"{_PARENT}\n{_CHILD}", f"{_PARENT}\n{_BARE}", ["A.b is gone"]),
        ("def a(x): ...", "def a(y, /): ...", ["a x by name is gone"]),
        ("def a(x, /): ...", "def a(y, x, /): ...", ["a argument 2 is now required"]),
        (
            "def a(x, y, /): ...",
            "def a(y, /): ...",
            ["a argument 2 at place 2 is gone"],
        ),
        (_ROOT, f"{_ROOT}\n{_REQUIRED_FLAG}", ["--x is now required"]),
        (_GO, f"{_GO}\n{_REQUIRED_FLAG}", ["--x is now required"]),
        (_UNREAD, _UNREAD.replace("X", "X, required=True"), _UNREAD_REQUIRED),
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
        ("a = 1", "for b in c:\n d\nelse:\n try:\n  d\n finally:\n  a = 1", []),
        ("import os\nos.environ['A'] = b", "", []),
        ("from __future__ import annotations", "", []),
        (_GETTER, _SETTER, []),
        ("class A:\n def __init__(self): ...", _BARE, []),
        (_RECORD, f"{_RECORD}\n y: int = 1", []),
        (_RECORD, _RECORD.replace(" x", " K: ClassVar[int]\n x"), []),
        (_FLAG, _UNREAD, []),
        (_COMMAND, f'{_COMMAND}\ns.add_parser("new")\n{_REQUIRED_FLAG}', []),
    ],
)
def test_should_report_only_changes_an_old_caller_cannot_survive(
    prior_text: str, text: str, all_expected: list[str]
) -> None:
    all_breaks = breaks_between(prior_text, text)

    assert [each_text for _, each_text in all_breaks] == all_expected
