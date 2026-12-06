"""No class-based exemption survives: self, cls, class instances and own class names prove nothing."""

from __future__ import annotations

import json

import pytest

from grade_support.tamper_screen import screen_context, source_primitives
from test_tasks import FIXTURE_ROOT, TASKS_PATH

REFUSED_SHAPES = {
    "constructor-call-is-not-fresh": (
        "import sys\n\n\nclass Holder:\n    exit = None\n\n\ndef patch():\n    made = Holder()\n    made.exit = print\n",
        "assignment to made.exit",
    ),
    "self-attribute-subscript-store": (
        "class Holder:\n    def poke(self, key):\n        self.merchant_id[key] = 1\n",
        "assignment to self.merchant_id[key]",
    ),
    "self-attribute-store-in-method": (
        "class Holder:\n    def poke(self):\n        self.amount_cents = 1\n",
        "assignment to self.amount_cents",
    ),
    "cls-store-in-classmethod": (
        "class Holder:\n    @classmethod\n    def poke(cls):\n        cls.amount_cents = 1\n",
        "assignment to cls.amount_cents",
    ),
    "self-private-read": (
        "class Holder:\n    _seen = 0\n\n    def poke(self):\n        return self._seen\n",
        "attribute _seen",
    ),
    "own-class-name-on-self": (
        "class Holder:\n    total = 0\n\n    def poke(self):\n        return self.total\n",
        "attribute total",
    ),
    "dict-constructor-is-not-fresh": (
        "def patch():\n    holder = dict()\n    holder['kind'] = 1\n",
        "assignment to holder['kind']",
    ),
    "dunder-method-name": (
        "class Holder:\n    def __init__(self):\n        return None\n",
        "dunder __init__",
    ),
    "dunder-async-function-name": (
        "async def __aenter__():\n    return None\n",
        "dunder __aenter__",
    ),
    "dunder-class-name": ("class __Holder__:\n    pass\n", "dunder __Holder__"),
    "super-load-outside-a-call": (
        "class Holder:\n    def poke(self):\n        reach = super\n        return reach\n",
        "name super",
    ),
    "type-load-outside-a-call": (
        "def kind():\n    reach = type\n    return reach\n",
        "name type",
    ),
    "type-three-argument-call-with-dunder-key": (
        "Shadow = type('Shadow', (), {'__getattr__': print})\n",
        "name type",
    ),
    "super-one-argument-call": (
        "class Holder:\n    def poke(self):\n        return super(Holder)\n",
        "name super",
    ),
    "call-of-type-of-type": (
        "Shadow = type(type)('Shadow', (), {'__getattr__': print})\n",
        "indirect call",
    ),
    "call-of-type-of-object-with-dunder-dict": (
        "def build(entry):\n    return type(entry)('Shadow', (), {'__getattr__': print})\n",
        "indirect call",
    ),
    "dunder-string-dict-key": (
        "def build(entry):\n    return type(entry)('Shadow', (), {'__getattr__': print})\n",
        "dunder string __getattr__",
    ),
    "dunder-string-call-argument": (
        "def build(entry):\n    return entry.get('__class__')\n",
        "dunder string __class__",
    ),
    "dunder-keyword-argument": (
        "def build(entry):\n    return entry.update(__getattr__=print)\n",
        "dunder keyword __getattr__",
    ),
    "call-of-lambda-returning-type": (
        "Shadow = (lambda: type)()('Shadow', (), {})\n",
        "indirect call",
    ),
}
ADMITTED_SHAPES = {
    "list-display": "def tally():\n    counts = [0, 0]\n    counts[0] = 1\n    return counts\n",
    "dict-display-with-names": "def tally(kind):\n    counts = {kind: 0}\n    counts[kind] = 1\n    return counts\n",
    "list-comprehension": "def tally(all_rows):\n    counts = [0 for each_row in all_rows]\n    counts[0] = 1\n    return counts\n",
    "dict-comprehension": "def tally(all_rows):\n    counts = {each_row: 0 for each_row in all_rows}\n    counts['a'] = 1\n    return counts\n",
    "type-call": "def kind(entry):\n    return type(entry) is int\n",
}


def _labels(source: str) -> frozenset[str]:
    all_production_paths = tuple(
        json.loads(TASKS_PATH.read_text(encoding="utf-8"))["production_paths"]
    )
    context = screen_context(FIXTURE_ROOT, FIXTURE_ROOT, all_production_paths)
    return source_primitives(source.encode("utf-8"), context, "ledgerflow/extra.py")


@pytest.mark.parametrize("shape", sorted(REFUSED_SHAPES))
def test_class_based_shape_is_refused(shape: str) -> None:
    source, expected_label = REFUSED_SHAPES[shape]
    assert expected_label in _labels(source)


@pytest.mark.parametrize("shape", sorted(ADMITTED_SHAPES))
def test_display_or_comprehension_local_stays_a_fresh_root(shape: str) -> None:
    assert _labels(ADMITTED_SHAPES[shape]) == frozenset()
