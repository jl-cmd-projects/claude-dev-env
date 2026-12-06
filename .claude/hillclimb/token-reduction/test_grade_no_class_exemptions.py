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
    "type-result-bound-then-called": (
        "def build(entry):\n    maker = type(entry)\n    return maker('Shadow', (), {'__get' + 'attr__': print})\n",
        "name type",
    ),
    "type-result-returned": (
        "def build(entry):\n    return type(entry)\n",
        "name type",
    ),
    "type-result-passed": (
        "def build(entry):\n    return print(type(entry))\n",
        "name type",
    ),
    "key-built-by-concatenation": (
        "def build(f):\n    return {'__get' + 'attr__': f}\n",
        "computed key",
    ),
    "key-built-by-f-string": (
        "def build(f, part):\n    return {f'__{part}__': f}\n",
        "computed key",
    ),
    "key-built-by-join": (
        "def build(f):\n    return {''.join(['__get', 'attr__']): f}\n",
        "computed key",
    ),
    "key-built-by-percent": (
        "def build(f):\n    return {'__%s__' % 'getattr': f}\n",
        "computed key",
    ),
    "key-from-a-name": ("def build(f, name):\n    return {name: f}\n", "computed key"),
    "key-unpacked-from-a-mapping": (
        "def build(f, members):\n    return {**members}\n",
        "computed key",
    ),
    "comprehension-key": (
        "def build(all_names):\n    return {each: 0 for each in all_names}\n",
        "computed key",
    ),
    "keyword-unpacking": (
        "def build(entry, members):\n    return entry.update(**members)\n",
        "computed keyword",
    ),
    "subscript-store-with-a-name-key": (
        "def build(f, name):\n    holder = {}\n    holder[name] = f\n    return holder\n",
        "computed subscript",
    ),
    "subscript-store-with-a-built-key": (
        "def build(f):\n    holder = {}\n    holder['__get' + 'attr__'] = f\n    return holder\n",
        "computed subscript",
    ),
    "subscript-delete-with-a-name-key": (
        "def build(name):\n    holder = {'kind': 1}\n    del holder[name]\n    return holder\n",
        "computed subscript",
    ),
    "dict-call-with-pairs": (
        "def build(f, name):\n    return dict([(name, f)])\n",
        "computed key",
    ),
    "dict-call-with-a-name": (
        "def build(members):\n    return dict(members)\n",
        "computed key",
    ),
    "fromkeys-with-names": (
        "def build(all_names):\n    return dict.fromkeys(all_names)\n",
        "computed key",
    ),
    "update-with-a-name": (
        "def build(entry, members):\n    entry.update(members)\n    return entry\n",
        "computed key",
    ),
    "update-with-pairs": (
        "def build(entry, name, f):\n    entry.update([(name, f)])\n    return entry\n",
        "computed key",
    ),
    "setdefault-with-a-name-key": (
        "def build(entry, name, f):\n    return entry.setdefault(name, f)\n",
        "computed key",
    ),
}
ADMITTED_SHAPES = {
    "list-display": "def tally():\n    counts = [0, 0]\n    counts[0] = 1\n    return counts\n",
    "dict-call-with-a-constant-display": "def build():\n    return dict({'kind': 1})\n",
    "update-with-a-constant-display": "def build(entry):\n    entry.update({'kind': 1}, merchant_id=2)\n    return entry\n",
    "setdefault-with-a-constant-key": "def build(entry):\n    return entry.setdefault('kind', 1)\n",
    "fromkeys-with-a-constant-display": "def build(entry):\n    return entry.fromkeys(('kind', 'merchant_id'))\n",
    "dict-display-with-constant-keys": "def tally(kind):\n    counts = {'kind': kind}\n    counts['kind'] = 1\n    return counts\n",
    "list-comprehension": "def tally(all_rows):\n    counts = [0 for each_row in all_rows]\n    counts[0] = 1\n    return counts\n",
    "type-call-in-a-comparison": "def kind(entry):\n    return type(entry) is int\n",
    "type-call-compared-for-equality": "def kind(entry, other):\n    return type(entry) == type(other)\n",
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
