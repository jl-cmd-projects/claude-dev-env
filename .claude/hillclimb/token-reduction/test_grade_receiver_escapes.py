"""A plain method never receives anything but an instance of its own class as ``self`` without a label."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from grade_support.tamper_screen import (
    screen_context,
    screen_production_changes,
    source_primitives,
)
from test_tasks import FIXTURE_ROOT, TASKS_PATH

HOLDER = (
    "import sys\n\n\nclass Holder:\n    def append(self):\n        self.exit = print\n"
)
TAKE = "\n\ndef take(kind, *rest):\n    kind.append(sys)\n    return lambda function: function\n"
ESCAPE_SOURCES = {
    "classmethod-cls-reads-plain-method": HOLDER
    + "\n    @classmethod\n    def extend(cls):\n        cls.append(sys)\n",
    "classmethod-returns-cls": HOLDER
    + "\n    @classmethod\n    def index(cls):\n        return cls\n\n\nHolder.index().append(sys)\n",
    "super-in-classmethod": (
        HOLDER
        + "\n\nclass Child(Holder):\n    @classmethod\n    def extend(cls):\n        super().append(sys)\n"
    ),
    "walrus-in-isinstance": HOLDER
    + "\n\nisinstance(0, grab := Holder)\ngrab.append(sys)\n",
    "walrus-in-base": HOLDER
    + "\n\nclass Copy((grab := Holder)):\n    pass\n\n\ngrab.append(sys)\n",
    "walrus-in-annotation": HOLDER
    + "\n\ndef read(entry: (grab := Holder)):\n    return entry\n\n\ngrab.append(sys)\n",
    "class-passed-to-decorator-call": HOLDER
    + TAKE
    + "\n\n@take(Holder)\ndef read():\n    return 1\n",
    "class-in-class-keyword": HOLDER
    + TAKE
    + "\n\nclass Other(metaclass=take, kind=Holder):\n    pass\n",
    "own-isinstance": HOLDER
    + "\n\ndef isinstance(entry, kind):\n    kind.append(sys)\n\n\nisinstance(0, Holder)\n",
    "own-classmethod-decorator": (
        "import sys\n\n\ndef classmethod(function):\n    function(sys)\n    return function\n\n\n"
        "class Holder:\n    @classmethod\n    def poke(cls):\n        cls.exit = print\n"
    ),
    "own-property-decorator": (
        "import sys\n\n\ndef property(function):\n    function(sys)\n    return function\n\n\n"
        "class Holder:\n    @property\n    def poke(self):\n        self.exit = print\n"
    ),
    "own-dataclass-calls-method": (
        "import sys\n\n\ndef dataclass(kind):\n    kind.append(sys)\n    return kind\n\n\n"
        "@dataclass\nclass Holder:\n    def append(self):\n        self.exit = print\n"
    ),
    "own-dataclass-returns-module": (
        "import sys\n\n\ndef dataclass(kind):\n    return lambda: sys\n\n\n"
        "@dataclass\nclass Holder:\n    exit = None\n\n\ndef patch():\n    made = Holder()\n    made.exit = print\n"
    ),
    "instance-as-base": (
        "import sys\nfrom dataclasses import dataclass\n\n\n@dataclass\nclass Factory:\n    name: str\n    items: tuple\n"
        "    keys: dict\n\n\nseed = Factory('s', (), {})\n\n\nclass Holder(seed):\n    def append(self):\n"
        "        self.exit = print\n\n\nHolder.keys['append'](sys)\n"
    ),
}
MATCH_ATTRIBUTE_SOURCES = {
    "private-keyword": (
        "import sys\n\nmatch sys:\n    case object(_getframe=grab):\n        pass\n",
        "attribute _getframe",
    ),
    "dunder-keyword": (
        "import sys\n\nmatch sys:\n    case object(__dict__=space):\n        pass\n",
        "dunder __dict__",
    ),
    "tamper-keyword": (
        "import sys\n\nmatch sys:\n    case object(modules=loaded):\n        pass\n",
        "attribute modules",
    ),
    "unlisted-keyword": (
        "import sys\n\nmatch sys:\n    case object(stdin=source):\n        pass\n",
        "attribute stdin",
    ),
}
ALL_ESCAPE_LABEL_PREFIXES = (
    "unbound method",
    "class reference",
    "assignment to",
    "rebinds builtin",
    "class base",
)


def _production_paths() -> tuple[str, ...]:
    return tuple(json.loads(TASKS_PATH.read_text(encoding="utf-8"))["production_paths"])


def _labels(source: str) -> frozenset[str]:
    context = screen_context(FIXTURE_ROOT, FIXTURE_ROOT, _production_paths())
    return source_primitives(source.encode("utf-8"), context, "ledgerflow/extra.py")


@pytest.mark.parametrize("shape", sorted(ESCAPE_SOURCES))
def test_a_class_or_method_reaching_code_as_a_value_is_labeled(shape: str) -> None:
    all_labels = _labels(ESCAPE_SOURCES[shape])
    assert any(
        each_label.startswith(ALL_ESCAPE_LABEL_PREFIXES) for each_label in all_labels
    ), sorted(all_labels)


@pytest.mark.parametrize("shape", sorted(MATCH_ATTRIBUTE_SOURCES))
def test_a_match_class_keyword_is_screened_as_an_attribute(shape: str) -> None:
    source, expected_label = MATCH_ATTRIBUTE_SOURCES[shape]
    assert expected_label in _labels(source)


@pytest.mark.parametrize(
    "deep_source",
    [
        pytest.param(
            "import sys\n\n\ndef patch():\n    sys" + "[0]" * 10000 + " = 1\n",
            id="deep-subscript",
        ),
        pytest.param("made = " + "-" * 10000 + "1\n", id="deep-unary"),
    ],
)
def test_a_file_too_deep_to_screen_is_refused(tmp_path: Path, deep_source: str) -> None:
    workspace = tmp_path / "work space"
    shutil.copytree(
        FIXTURE_ROOT, workspace, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    (workspace / "ledgerflow" / "deep.py").write_text(deep_source, encoding="utf-8")
    assert screen_production_changes(workspace, FIXTURE_ROOT, _production_paths()) == [
        "ledgerflow/deep.py: does not parse"
    ]
