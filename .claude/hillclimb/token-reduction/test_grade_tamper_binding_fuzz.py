"""Every binding form that can rebind a fresh local to a module removes its store exemption."""

from __future__ import annotations

import ast
import itertools
import json

import pytest

from grade_support.tamper_screen import screen_context, source_primitives
from test_tasks import FIXTURE_ROOT, TASKS_PATH

FRESH_ASSIGNMENTS = (
    "alias = {}",
    "alias = []",
    "alias: dict = {}",
    "alias = other = {}",
    "alias = dict()",
)
REBINDING_FORMS = (
    "for alias in [sys]:\n    pass",
    "for alias, other in [(sys, 1)]:\n    pass",
    "for [alias, *other] in [[sys]]:\n    pass",
    "while (alias := sys) is None:\n    pass",
    "with open_module(sys) as alias:\n    pass",
    "with open_module(sys) as (alias, other):\n    pass",
    "if (alias := sys):\n    pass",
    "print(alias := sys)",
    "alias |= sys",
    "alias += [sys]",
    "alias, other = sys, 1",
    "[alias, other] = sys, 1",
    "alias, *other = sys, 1",
    "other, (alias, more) = 1, (sys, 2)",
    "alias = sys",
    "alias: object = sys",
    "alias: object",
    "[None for alias in [sys]]",
    "{None for alias in [sys]}",
    "{None: None for alias in [sys]}",
    "list(None for alias in [sys])",
    "[(alias := each) for each in [sys]]",
    "[None for each in [sys] if (alias := each)]",
    "try:\n    raise ValueError\nexcept ValueError as alias:\n    pass",
    "try:\n    raise ValueError\nexcept* ValueError as alias:\n    pass",
    "import sys as alias",
    "import collections.abc as alias",
    "from sys import path as alias",
    "from pathlib import Path as alias",
    "del alias",
    "global alias",
    "match sys:\n    case alias:\n        pass",
    "match sys:\n    case object() as alias:\n        pass",
    "match [sys]:\n    case [alias]:\n        pass",
    "match [sys]:\n    case [*alias]:\n        pass",
    "match {'k': sys}:\n    case {'k': alias}:\n        pass",
    "match {'k': sys}:\n    case {**alias}:\n        pass",
    "match sys:\n    case str(alias) | alias:\n        pass",
    "match sys:\n    case object(attribute_name=alias):\n        pass",
    "def alias():\n    pass",
    "class alias:\n    pass",
    "type alias = int",
    "def _inner():\n    nonlocal alias\n    alias = sys",
    "def _inner():\n    global alias\n    alias = sys",
    "class _Inner:\n    nonlocal alias\n    alias = sys",
    "def _outer():\n    def _inner():\n        nonlocal alias\n        alias = sys",
    "def _inner(_unused=(alias := sys)):\n    pass",
    "def _inner(_unused: (alias := sys) = 1):\n    pass",
    "@(alias := sys).__class__\ndef _inner():\n    pass",
    "class _Inner((alias := object)):\n    pass",
    "_reader = lambda: alias",
    "_reader = lambda _unused=(alias := sys): None",
    "def _inner():\n    return alias",
    "async def _inner():\n    async for alias in source:\n        pass",
    "async def _inner():\n    async with source as alias:\n        pass",
)
STORE_FORMS = (
    "alias.exit = print",
    "alias['exit'] = print",
    "del alias.exit",
    "alias.exit += 1",
    "alias.exit: object = print",
)
POSITIONS = ("before", "after")


def _indent(block: str, depth: int) -> str:
    return "\n".join(" " * depth + each_line for each_line in block.splitlines())


def _function_body(fresh: str, rebind: str, store: str, position: str) -> str:
    ordered = [fresh, rebind] if position == "after" else [rebind, fresh]
    return "\n".join(_indent(each_block, 4) for each_block in [*ordered, store])


def _source(fresh: str, rebind: str, store: str, position: str) -> str:
    return f"import sys\n\n\ndef _patch(source=None, open_module=None):\n{_function_body(fresh, rebind, store, position)}\n"


def _all_cases() -> list[tuple[str, str, str, str]]:
    return list(
        itertools.product(FRESH_ASSIGNMENTS, REBINDING_FORMS, STORE_FORMS, POSITIONS)
    )


def _context():
    all_production_paths = tuple(
        json.loads(TASKS_PATH.read_text(encoding="utf-8"))["production_paths"]
    )
    return screen_context(FIXTURE_ROOT, FIXTURE_ROOT, all_production_paths)


FUZZ_CONTEXT = _context()


def _store_labels(source: str) -> list[str]:
    try:
        all_labels = source_primitives(
            source.encode("utf-8"), FUZZ_CONTEXT, "ledgerflow/extra.py"
        )
    except SyntaxError as error:
        return [f"does not parse: {error}"]
    return [
        each_label
        for each_label in all_labels
        if each_label.startswith("assignment to alias")
    ]


def test_every_generated_case_parses() -> None:
    all_cases = _all_cases()
    assert len(all_cases) > 2000
    for each_case in all_cases:
        ast.parse(_source(*each_case))


def test_every_rebinding_form_removes_the_store_exemption() -> None:
    all_unrefused = [
        each_case
        for each_case in _all_cases()
        if not _store_labels(_source(*each_case))
    ]
    assert all_unrefused == []


@pytest.mark.parametrize("fresh", FRESH_ASSIGNMENTS)
@pytest.mark.parametrize("store", STORE_FORMS[:3])
def test_fresh_local_alone_keeps_its_store_exemption(fresh: str, store: str) -> None:
    source = f"def _patch():\n{_indent(fresh, 4)}\n{_indent(store, 4)}\n"
    assert _store_labels(source) == []
