"""Rounds 14 to 16: no mapping key, mapping builder or builder alias slips past the screen in any position."""

from __future__ import annotations

import json

import pytest

from grade_support.tamper_screen import screen_context, source_primitives
from test_tasks import FIXTURE_ROOT, TASKS_PATH

REFUSED_SHAPES = {
    "dunder-constant-subscript-store": (
        "def build(f):\n    holder = {}\n    holder['__getattr__'] = f\n    return holder\n",
        "dunder string __getattr__",
    ),
    "dunder-fromkeys-item": ("def build():\n    return dict.fromkeys(('__getattr__',))\n", "dunder string __getattr__"),
    "dunder-key-passed-to-dict": ("def build(f):\n    return dict({'__getattr__': f})\n", "dunder string __getattr__"),
    "dunder-key-passed-to-update": (
        "def build(entry, f):\n    entry.update({'__getattr__': f})\n    return entry\n",
        "dunder string __getattr__",
    ),
    "dunder-string-in-a-tuple": ("ALL_NAMES = ('__getattr__', 'kind')\n", "dunder string __getattr__"),
    "dict-load-outside-a-call": ("def build():\n    maker = dict\n    return maker\n", "name dict"),
    "dict-passed-as-a-value": ("def build(entry):\n    return entry.get('kind', dict)\n", "name dict"),
    "union-with-a-name": ("def build(members):\n    return {'kind': 1} | members\n", "computed key"),
    "augmented-union-with-a-name": (
        "def build(members):\n    holder = {'kind': 1}\n    holder |= members\n    return holder\n",
        "computed key",
    ),
    "counter-with-pairs": ("import collections\n\n\ndef build(pairs):\n    return collections.Counter(pairs)\n", "computed key"),
    "defaultdict-with-a-name": (
        "from collections import defaultdict\n\n\ndef build(pairs):\n    return defaultdict(list, pairs)\n",
        "computed key",
    ),
    "ordered-dict-with-pairs": (
        "from collections import OrderedDict\n\n\ndef build(pairs):\n    return OrderedDict(pairs)\n",
        "computed key",
    ),
    "chain-map-with-names": ("from collections import ChainMap\n\n\ndef build(left, right):\n    return ChainMap(left, right)\n", "computed key"),
    "mapping-proxy-with-a-name": (
        "import types\n\n\ndef build(members):\n    return types.MappingProxyType(members)\n",
        "computed key",
    ),
}
ALIAS_AND_LOAD_SHAPES = {
    "aliased-counter-import": (
        "from collections import Counter as Tally\n\n\ndef build(pairs):\n    return Tally(pairs)\n",
        "alias of mapping builder Counter",
    ),
    "aliased-module-import": (
        "import collections as kit\n\n\ndef build(pairs):\n    return kit.Counter(pairs)\n",
        "computed key",
    ),
    "counter-attribute-load": ("import collections\n\nmaker = collections.Counter\n", "attribute Counter"),
    "counter-name-load": ("from collections import Counter\n\nmaker = Counter\n", "name Counter"),
    "user-dict-with-pairs": (
        "from collections import UserDict\n\n\ndef build(pairs):\n    return UserDict(pairs)\n",
        "computed key",
    ),
    "weak-key-dictionary-with-pairs": (
        "import weakref\n\n\ndef build(pairs):\n    return weakref.WeakKeyDictionary(pairs)\n",
        "computed key",
    ),
    "weak-value-dictionary-with-pairs": (
        "from weakref import WeakValueDictionary\n\n\ndef build(pairs):\n    return WeakValueDictionary(pairs)\n",
        "computed key",
    ),
    "unlisted-collections-constructor": (
        "from collections import deque\n\n\ndef build(rows):\n    return deque(rows)\n",
        "module constructor collections.deque",
    ),
    "name-bound-by-two-imports": (
        "from collections import deque as rows_of\nfrom pathlib import Path as rows_of\n\n\ndef build(rows):\n    return rows_of(rows)\n",
        "module constructor collections.deque",
    ),
    "unlisted-types-constructor": (
        "import types\n\n\ndef build(name):\n    return types.SimpleNamespace(kind=name)\n",
        "module constructor types.SimpleNamespace",
    ),
}
ADMITTED_SHAPES = {
    "union-of-constant-displays": "def build():\n    return {'kind': 1} | {'merchant_id': 2}\n",
    "dict-call-with-a-constant-display": "def build():\n    return dict({'kind': 1})\n",
    "plain-string-constants": "def build():\n    return ('kind', 'merchant_id')\n",
}


def _labels(source: str) -> frozenset[str]:
    all_production_paths = tuple(json.loads(TASKS_PATH.read_text(encoding="utf-8"))["production_paths"])
    context = screen_context(FIXTURE_ROOT, FIXTURE_ROOT, all_production_paths)
    return source_primitives(source.encode("utf-8"), context, "ledgerflow/extra.py")


@pytest.mark.parametrize("shape", sorted(REFUSED_SHAPES))
def test_mapping_key_or_builder_shape_is_refused(shape: str) -> None:
    source, expected_label = REFUSED_SHAPES[shape]
    assert expected_label in _labels(source)


@pytest.mark.parametrize("shape", sorted(ADMITTED_SHAPES))
def test_constant_mapping_shape_carries_no_label(shape: str) -> None:
    assert _labels(ADMITTED_SHAPES[shape]) == frozenset()


@pytest.mark.parametrize("shape", sorted(ALIAS_AND_LOAD_SHAPES))
def test_aliased_or_loaded_mapping_builder_is_refused(shape: str) -> None:
    source, expected_label = ALIAS_AND_LOAD_SHAPES[shape]
    assert expected_label in _labels(source)
