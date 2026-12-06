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
    "alias = {each: 0 for each in 'ab'}",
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


RECEIVER_CONTEXTS = {
    "module-def": ("def poke({receiver}, target=None):\n{{body}}\n", 4),
    "nested-def-in-method": (
        "class Holder:\n    def outer(self):\n        def poke({receiver}, target=None):\n{{body}}\n        return poke\n",
        12,
    ),
    "staticmethod": (
        "class Holder:\n    @staticmethod\n    def poke({receiver}, target=None):\n{{body}}\n",
        8,
    ),
    "method-rebinds-receiver": (
        "class Holder:\n    def poke({receiver}, target=None):\n        {receiver} = target\n{{body}}\n",
        8,
    ),
    "method-nested-nonlocal": (
        (
            "class Holder:\n    def poke({receiver}, target=None):\n        def swap():\n            nonlocal {receiver}\n"
            "            {receiver} = target\n        swap()\n{{body}}\n"
        ),
        8,
    ),
    "method-not-first-parameter": (
        "class Holder:\n    def poke(entry, {receiver}=None):\n{{body}}\n",
        8,
    ),
    "class-body": ("class Holder:\n    {receiver} = None\n{{body}}\n", 4),
    "module-level": ("{receiver} = None\n{{body}}\n", 0),
}
RECEIVER_STORES = (
    "{receiver}.exit = print",
    "{receiver}.amount_cents = 1",
    "{receiver}['exit'] = print",
    "del {receiver}.exit",
    "{receiver}.merchant_id[0] = 1",
    "{receiver}.total_cents += 1",
)
EXPLICIT_RECEIVER_CALLS = (
    "Holder.poke(sys)",
    "reach = Holder.poke",
    "alias = Holder",
    "[Holder][0].poke(sys)",
    "(lambda: Holder)().poke(sys)",
    "type(Holder()).poke(sys)",
    "every_class = {'h': Holder}",
    "def default(kind=Holder):\n    return kind",
)
STATE_CHANGING_PATH_METHODS = (
    "chmod",
    "copy",
    "copy_into",
    "hardlink_to",
    "lchmod",
    "link_to",
    "mkdir",
    "move",
    "move_into",
    "open",
    "rename",
    "replace",
    "rmdir",
    "symlink",
    "symlink_to",
    "touch",
    "unlink",
    "write_bytes",
    "write_text",
)
PATH_RECEIVERS = (
    "Path('ledgerflow', 'x.py')",
    "journal_file",
    "journal_file.parent",
    "Path.cwd()",
)


def _receiver_cases() -> list[tuple[str, str, str]]:
    return list(
        itertools.product(sorted(RECEIVER_CONTEXTS), ("self", "cls"), RECEIVER_STORES)
    )


def _receiver_source(context_name: str, receiver: str, store: str) -> str:
    template, depth = RECEIVER_CONTEXTS[context_name]
    body = _indent(store.format(receiver=receiver), depth)
    return "import sys\n\n\n" + template.format(receiver=receiver).format(body=body)


def _all_labels(source: str) -> frozenset[str]:
    try:
        return source_primitives(
            source.encode("utf-8"), FUZZ_CONTEXT, "ledgerflow/extra.py"
        )
    except SyntaxError as error:
        return frozenset({f"does not parse: {error}"})


def test_self_or_cls_outside_a_plain_method_never_exempts_a_store() -> None:
    all_unrefused = [
        each_case
        for each_case in _receiver_cases()
        if not any(
            each_label.startswith(("assignment to", "does not parse"))
            for each_label in _all_labels(_receiver_source(*each_case))
        )
    ]
    assert len(_receiver_cases()) == 96
    assert all_unrefused == []


@pytest.mark.parametrize("call", EXPLICIT_RECEIVER_CALLS)
def test_a_method_cannot_be_handed_an_explicit_receiver(call: str) -> None:
    source = (
        "import sys\n\n\nclass Holder:\n    def poke(self):\n        self.exit = print\n\n\n"
        + call
        + "\n"
    )
    all_labels = _all_labels(source)
    assert any(
        each_label.startswith(("assignment to self.exit", "name type"))
        for each_label in all_labels
    )


@pytest.mark.parametrize("receiver", PATH_RECEIVERS)
@pytest.mark.parametrize("method_name", STATE_CHANGING_PATH_METHODS)
def test_every_state_changing_path_method_is_refused_on_every_receiver(
    receiver: str, method_name: str
) -> None:
    source = f"from pathlib import Path\n\n\ndef change(journal_file: Path):\n    {receiver}.{method_name}('target')\n"
    assert f"attribute {method_name}" in _all_labels(source)


INDIRECT_RECEIVER_SOURCES = {
    "method-decorator-calls-with-module": (
        "import sys\n\n\ndef deco(function):\n    return lambda *ignored: function(sys)\n\n\n"
        "class Holder:\n    @deco\n    def poke(self):\n        self.exit = print\n\n\nHolder().poke()\n"
    ),
    "class-decorator-calls-method": (
        "import sys\n\n\ndef deco(kind):\n    kind.poke(sys)\n    return kind\n\n\n"
        "@deco\nclass Holder:\n    def poke(self):\n        self.exit = print\n"
    ),
    "subclass-unbound-call": (
        "import sys\n\n\nclass Holder:\n    def poke(self):\n        self.exit = print\n\n\n"
        "class Child(Holder):\n    pass\n\n\nChild.poke(sys)\n"
    ),
    "class-body-rewrap": (
        "import sys\n\n\ndef deco(function):\n    return lambda *ignored: function(sys)\n\n\n"
        "class Holder:\n    def poke(self):\n        self.exit = print\n\n    poke = deco(poke)\n\n\nHolder().poke()\n"
    ),
    "class-body-staticmethod-call": (
        "import sys\n\n\nclass Holder:\n    def poke(self):\n        self.exit = print\n\n    poke = staticmethod(poke)\n"
    ),
}


@pytest.mark.parametrize("shape", sorted(INDIRECT_RECEIVER_SOURCES))
def test_a_method_reached_without_an_instance_never_proves_its_receiver(
    shape: str,
) -> None:
    all_labels = _all_labels(INDIRECT_RECEIVER_SOURCES[shape])
    is_refused = any(
        each_label.startswith(
            ("assignment to self", "unbound method", "class reference")
        )
        for each_label in all_labels
    )
    assert is_refused, sorted(all_labels)


REFUSED_CALL_ONLY_FORMS = (
    "type()",
    "type(entry, ())",
    "type('Shadow', (), {'__getattr__': print})",
    "type(*every)",
    "type(**options)",
    "type(entry, kind=1)",
    "type(object=entry)",
    "super(entry)",
    "super(entry, entry, entry)",
    "super(*every)",
    "super(**options)",
    "super(entry, entry, kind=1)",
    "super(kind=entry)",
    "reach = type",
    "reach = super",
    "[type][0](entry)",
)
ADMITTED_CALL_ONLY_FORMS = ("type(entry) is int", "super()", "super(entry, entry)")


def _call_only_source(form: str) -> str:
    return f"def probe(entry, every=(), options=None):\n    {form}\n"


@pytest.mark.parametrize("form", REFUSED_CALL_ONLY_FORMS)
def test_type_or_super_outside_its_plain_call_shape_is_refused(form: str) -> None:
    all_labels = _all_labels(_call_only_source(form))
    assert {"name type", "name super"} & set(all_labels), sorted(all_labels)


@pytest.mark.parametrize("form", ADMITTED_CALL_ONLY_FORMS)
def test_type_or_super_in_its_plain_call_shape_carries_no_label(form: str) -> None:
    assert _all_labels(_call_only_source(form)) == frozenset()


INDIRECT_CALL_FORMS = (
    "type(type)('Shadow', (), {})",
    "type(entry)('Shadow', (), {})",
    "(lambda: type)()('Shadow', (), {})",
    "[type][0](entry)",
    "{'k': type}['k'](entry)",
    "(entry or type)(entry)",
    "(type if entry else entry)(entry)",
    "(reach := print)(entry)",
    "entry.get('k')()",
    "print(entry)(entry)",
    "every[0](entry)",
    "(lambda: 1)()",
)
DUNDER_STRING_FORMS = (
    "{'__getattr__': print}",
    "{'__class__': 1, 'kind': 2}",
    "entry.get('__dict__')",
    "print('__init_subclass__')",
    "entry.update(__getattr__=print)",
    "dict(__class__=entry)",
)


@pytest.mark.parametrize("form", INDIRECT_CALL_FORMS)
def test_a_call_of_anything_but_a_name_or_attribute_is_refused(form: str) -> None:
    assert "indirect call" in _all_labels(_call_only_source(form))


@pytest.mark.parametrize("form", DUNDER_STRING_FORMS)
def test_a_dunder_string_key_argument_or_keyword_is_refused(form: str) -> None:
    all_labels = _all_labels(_call_only_source(form))
    assert any(
        each_label.startswith(("dunder string", "dunder keyword"))
        for each_label in all_labels
    ), sorted(all_labels)
