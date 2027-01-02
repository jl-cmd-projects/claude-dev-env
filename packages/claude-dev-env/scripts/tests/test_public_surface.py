"""Tests for which changes stop a caller outside the repository."""

from __future__ import annotations

import contextlib
import itertools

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
_TWO = 'a = s.add_parser("go")\nb = s.add_parser("stop")'
_ON_GO = f'{_TWO}\na.add_argument("--x")'
_ON_BOTH = f'{_ON_GO}\nb.add_argument("--x")'
_IN_HELPER = f"def _c(p):\n {_FLAG}\n{_TWO}\n_c(a)\n_c(b)"
_IN_LOOP = f"{_TWO}\nfor p in (a, b):\n {_FLAG}"
_IN_GROUP = f'{_TWO}\ng = a.add_argument_group()\ng.add_argument("--x")'
_HELPER_REQUIRED = _IN_HELPER.replace(_FLAG, _REQUIRED_FLAG)
_ALIAS = 'p.add_argument("-y", "--x", required=True)'
_SWAPPED = ["a y at place 1 is gone", "a x at place 2 is gone"]
_CLASH = "a x by name beside argument 1 is gone"
_EXPORT = 'from elsewhere import a\n__all__ = ["a"]\na()'
_ARGUMENT_GONE = ["A.b x by name is gone", "A.b x at place 1 is gone"]
_READ_GONE = ["A.b plain read is gone", "A.b x is now required"]
_UNREAD = "p.add_argument(X)"
_UNREAD_REQUIRED = ["a flag named by a constant is now required"]
_FIELD_ADDED = ["Row.__init__ y is now required"]
_MAIN = "p = ArgumentParser()"
_REQUIRED_ON_GO = f'{_TWO}\na.add_argument("--x", required=True)'
_REQUIRED_ON_BOTH = f'{_REQUIRED_ON_GO}\nb.add_argument("--x", required=True)'
_CONSTANT = _ON_GO.replace('"go"', "GO")
_PARENT_FLAG = 'c = ArgumentParser(add_help=False)\nc.add_argument("--x")'
_IN_PARENT = f'{_PARENT_FLAG}\na = s.add_parser("go", parents=[c])'
_ONE_HELPER = f"def _c(p):\n {_REQUIRED_FLAG}\n{_TWO}\n_c(a)\nb.{_FLAG[2:]}"
_NEW_CONSTANT = f"{_CONSTANT}\nc = s.add_parser(NEW)\nc.{_REQUIRED_FLAG[2:]}"
_ADDED_EXPORT = _EXPORT.replace("= [", "= []\n__all__ += [")
_NEEDED = ["--x is now required"]
_FLAG_RENAMED = ["--x is gone", "--z is now required"]
_ALL_SIGNATURES = (
    *("", "x", "x=0", "x, y", "x, y=0", "x=0, y=0", "x, /", "z, /, x=0"),
    *("z=0, /, *, x=0", "*, x", "*, x=0, y", "*a", "*a, x=0", "x=0, *a", "x, *a, y"),
    *("**k", "x, **k", "x, /, **k", "*a, **k", "x=0, *a, **k", "*a, y, **k"),
)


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
        (_ON_GO, _ON_GO.replace("a.", "b."), ["--x is gone"]),
        (_ON_BOTH, _ON_GO, ["--x is gone"]),
        (_IN_HELPER, _TWO, ["--x is gone"]),
        (_TWO, _HELPER_REQUIRED, ["--x is now required"]),
        (_IN_HELPER, _HELPER_REQUIRED, ["--x is now required"]),
        (_FLAG, _ALIAS, ["-y/--x is now required"]),
        (_ALIAS, _REQUIRED_FLAG, ["-y is gone"]),
        (_REQUIRED_FLAG, _REQUIRED_FLAG.replace("x", "z"), _FLAG_RENAMED),
        (_REQUIRED_ON_GO, _REQUIRED_ON_BOTH, ["--x is now required"]),
        (_ALIAS, f'p.add_argument("-y")\n{_REQUIRED_FLAG}', ["--x is now required"]),
        ("def a(*y, x=0): ...", "def a(x=0, *y): ...", [_CLASH]),
        ("def a(y, /, *, x=0): ...", "def a(x=0): ...", [_CLASH]),
        ("def a(x, /, **y): ...", "def a(x, **y): ...", [_CLASH]),
        ("def a(y, x=0): ...", "def a(x=0, y=0): ...", _SWAPPED),
        (_EXPORT, "a()", ["a is gone"]),
        (_ADDED_EXPORT, "a()", ["a is gone"]),
        (
            _ONE_HELPER,
            _ONE_HELPER.replace(f"b.{_FLAG[2:]}", f"b.{_REQUIRED_FLAG[2:]}"),
            _NEEDED,
        ),
        (f"{_REQUIRED_ON_GO}\nb.{_FLAG[2:]}", _HELPER_REQUIRED, _NEEDED),
        (f"{_FLAG}\n{_REQUIRED_FLAG}", f"{_REQUIRED_FLAG}\n{_REQUIRED_FLAG}", _NEEDED),
        (_SETTER, _GETTER, ["A.b setter is gone"]),
        (_SETTER, _BARE, ["A.b is gone"]),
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
        (_SETTER, "class A:\n b = 1", []),
        (_SETTER, _SETTER.replace("value", "text"), []),
        (_ON_BOTH, _IN_HELPER, []),
        (f"{_MAIN}\n{_ON_BOTH}", f"{_MAIN}\n{_IN_HELPER}", []),
        (_IN_HELPER, _ON_BOTH, []),
        (_ON_BOTH, _IN_LOOP, []),
        (_ON_GO, _IN_GROUP, []),
        (_ON_GO, _CONSTANT, []),
        (_CONSTANT, _NEW_CONSTANT, []),
        (_ON_GO, f"{_TWO}\n{_IN_PARENT}", []),
        (_HELPER_REQUIRED, _REQUIRED_ON_BOTH, []),
        (_REQUIRED_FLAG, _ALIAS, []),
        ("def a(y, x=0): ...", "def a(y, x=0, *z): ...", []),
        ("def a(x, **y): ...", "def a(x, z=0, **y): ...", []),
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


def _accepted_calls(signature: str) -> set[tuple[int, tuple[str, ...]]]:
    function = eval(f"lambda {signature}: 0")
    all_calls = set()
    for each_count, each_size in itertools.product(range(4), repeat=2):
        for all_names in itertools.combinations("wxy", each_size):
            with contextlib.suppress(TypeError):
                function(*range(each_count), **dict.fromkeys(all_names))
                all_calls.add((each_count, all_names))
    return all_calls


@pytest.mark.parametrize("prior", _ALL_SIGNATURES)
def test_should_agree_with_python_on_which_calls_break(prior: str) -> None:
    for each_signature in _ALL_SIGNATURES:
        all_breaks = breaks_between(
            f"def a({prior}): ...", f"def a({each_signature}): ..."
        )
        is_kept = _accepted_calls(prior) <= _accepted_calls(each_signature)
        assert (not [*all_breaks]) == is_kept, each_signature
