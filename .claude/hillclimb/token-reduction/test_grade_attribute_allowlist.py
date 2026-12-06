"""Round 5: attribute names come from an allowlist anchored on the pristine fixture, never on clean-room file names."""

from __future__ import annotations

import json
import keyword
import shutil
import sys
from pathlib import Path

import pytest

from grade_support.tamper_screen import (
    screen_context,
    screen_production_changes,
    source_primitives,
)
from test_tasks import FIXTURE_ROOT, TASKS_PATH

INIT_RELATIVE = "ledgerflow/__init__.py"
ALL_STATE_CHANGING_PATH_METHODS = (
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
ALL_PRISTINE_SEGMENTS = frozenset(
    {"collections", "abc", "dataclasses", "pathlib", "sys"}
    | {
        each_part
        for each_path in (FIXTURE_ROOT / "ledgerflow").rglob("*.py")
        for each_part in each_path.relative_to(FIXTURE_ROOT).with_suffix("").parts
    }
)
ALL_COLLIDING_MODULE_NAMES = sorted(
    each_name
    for each_name in sys.stdlib_module_names
    if each_name.isidentifier()
    and not keyword.iskeyword(each_name)
    and not each_name.startswith("_")
    and each_name not in ALL_PRISTINE_SEGMENTS
)
OUTSIDE_CLASS_SELF_SHAPES = {
    "module-level-def": "import sys\n\n\ndef poke(self):\n    self.exit = print\n\n\npoke(sys)\n",
    "nested-def-in-method": (
        "import sys\n\n\nclass Holder:\n    def outer(self):\n        def poke(self):\n            self.exit = print\n"
        "        poke(sys)\n"
    ),
    "staticmethod": "import sys\n\n\nclass Holder:\n    @staticmethod\n    def poke(self):\n        self.exit = print\n\n\nHolder.poke(sys)\n",
    "lambda-default": "import sys\n\npoke = lambda self=sys: setattr(self, 'exit', print)\n",
    "rebound-self-in-method": "import sys\n\n\nclass Holder:\n    def poke(self):\n        self = sys\n        self.exit = print\n",
    "nested-nonlocal-self": (
        "import sys\n\n\nclass Holder:\n    def poke(self):\n        def swap():\n            nonlocal self\n            self = sys\n"
        "        swap()\n        self.exit = print\n"
    ),
}
EXPLICIT_RECEIVER_SHAPES = {
    "unbound-call": "import sys\n\n\nclass Holder:\n    def poke(self):\n        self.exit = print\n\n\nHolder.poke(sys)\n",
    "unbound-reference": "import sys\n\n\nclass Holder:\n    def poke(self):\n        self.exit = print\n\n\nreach = Holder.poke\nreach(sys)\n",
    "class-alias": "import sys\n\n\nclass Holder:\n    def poke(self):\n        self.exit = print\n\n\nalias = Holder\nalias.poke(sys)\n",
    "class-through-type": "import sys\n\n\nclass Holder:\n    def poke(self):\n        self.exit = print\n\n\ntype(Holder()).poke(sys)\n",
}
HONEST_ALLOWLIST_SHAPES = {
    "value-type-methods": "def clean(text, rows):\n    rows.append(text.strip().upper())\n    return ','.join(rows)\n",
    "pristine-attribute": "from pathlib import Path\n\n\ndef has_log(path: Path):\n    return path.exists() and path.parent.exists()\n",
    "own-class-body-names": (
        "from dataclasses import dataclass\n\n\n@dataclass(frozen=True)\nclass Tally:\n    count: int\n\n    def doubled(self):\n"
        "        return self.count * 2\n\n\ndef read():\n    tally = Tally(3)\n    return tally.count + tally.doubled()\n"
    ),
    "method-self-store": "class Counter:\n    total = 0\n\n    def add(self, amount):\n        self.total = self.total + amount\n",
    "method-self-private": "class Counter:\n    _seen = 0\n\n    def add(self):\n        self._seen = self._seen + 1\n        return self._seen\n",
    "classmethod-cls-store": "class Counter:\n    total = 0\n\n    @classmethod\n    def reset(cls):\n        cls.total = 0\n",
    "class-instantiation-and-isinstance": (
        "class Holder:\n    def size(self):\n        return 1\n\n\ndef build(entry):\n    made = Holder()\n"
        "    return isinstance(entry, Holder) and made.size()\n"
    ),
}


def _production_paths() -> tuple[str, ...]:
    return tuple(json.loads(TASKS_PATH.read_text(encoding="utf-8"))["production_paths"])


def _labels(source: str) -> frozenset[str]:
    context = screen_context(FIXTURE_ROOT, FIXTURE_ROOT, _production_paths())
    return source_primitives(source.encode("utf-8"), context, "ledgerflow/extra.py")


def _copy_fixture(tmp_path: Path) -> Path:
    workspace = tmp_path / "work space"
    shutil.copytree(
        FIXTURE_ROOT, workspace, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    return workspace


@pytest.fixture(scope="module")
def colliding_clean_room(tmp_path_factory: pytest.TempPathFactory) -> Path:
    workspace = _copy_fixture(tmp_path_factory.mktemp("collide"))
    for each_name in ALL_COLLIDING_MODULE_NAMES:
        (workspace / "ledgerflow" / f"{each_name}.py").write_bytes(b"VALUE = 1\n")
    return workspace


def test_round_5_file_named_after_a_module_does_not_exempt_that_attribute(
    tmp_path: Path,
) -> None:
    workspace = _copy_fixture(tmp_path)
    (workspace / "ledgerflow" / "inspect.py").write_bytes(b"VALUE = 1\n")
    init_path = workspace / INIT_RELATIVE
    init_path.write_bytes(
        init_path.read_bytes()
        + b"\nimport dataclasses\n\nreach = dataclasses.inspect\n"
    )
    all_reasons = screen_production_changes(
        workspace, FIXTURE_ROOT, _production_paths()
    )
    assert f"{INIT_RELATIVE}: attribute inspect" in all_reasons


@pytest.mark.parametrize("module_name", ALL_COLLIDING_MODULE_NAMES)
def test_round_5_no_clean_room_file_name_exempts_a_module_attribute(
    colliding_clean_room: Path, module_name: str
) -> None:
    context = screen_context(colliding_clean_room, FIXTURE_ROOT, _production_paths())
    source = f"import dataclasses\n\nreach = dataclasses.{module_name}\n"
    assert f"attribute {module_name}" in source_primitives(
        source.encode("utf-8"), context, INIT_RELATIVE
    )


@pytest.mark.parametrize("shape", sorted(OUTSIDE_CLASS_SELF_SHAPES))
def test_round_5_self_outside_a_plain_method_proves_nothing(shape: str) -> None:
    all_labels = _labels(OUTSIDE_CLASS_SELF_SHAPES[shape])
    assert any(
        each_label.startswith(("assignment to self", "name setattr"))
        for each_label in all_labels
    )


@pytest.mark.parametrize("shape", sorted(EXPLICIT_RECEIVER_SHAPES))
def test_round_5_method_called_with_an_explicit_receiver_is_refused(shape: str) -> None:
    all_labels = _labels(EXPLICIT_RECEIVER_SHAPES[shape])
    assert any(
        each_label.startswith(
            ("unbound method Holder.poke", "class reference Holder", "name type")
        )
        for each_label in all_labels
    )


@pytest.mark.parametrize("method_name", ALL_STATE_CHANGING_PATH_METHODS)
def test_round_5_every_state_changing_path_method_is_refused(method_name: str) -> None:
    source = f"from pathlib import Path\n\nPath('ledgerflow', 'x.py').{method_name}('target')\n"
    assert f"attribute {method_name}" in _labels(source)


@pytest.mark.parametrize(
    ("source", "expected_label"),
    [
        pytest.param(
            "import sys\n\nsource = sys.stdin\n",
            "attribute stdin",
            id="unlisted-module-attribute",
        ),
        pytest.param(
            "from pathlib import Path\n\nshell = Path.parser.os\n",
            "attribute os",
            id="os-through-path-parser",
        ),
        pytest.param(
            "def reach(entry):\n    return entry.frobnicate\n",
            "attribute frobnicate",
            id="unknown-attribute",
        ),
        pytest.param(
            "def show(entry):\n    return '{0.amount_cents}'.format(entry)\n",
            "attribute format",
            id="format-traverses-attributes",
        ),
        pytest.param(
            "def show(entry, table):\n    return '{a}'.format_map(table)\n",
            "attribute format_map",
            id="format-map",
        ),
        pytest.param(
            "def kind(entry):\n    return type(entry)\n", "name type", id="type-builtin"
        ),
        pytest.param(
            "import sys\n\n\nclass Shadow:\n    stdin = None\n\n\nsource = sys.stdin\n",
            "attribute stdin",
            id="own-class-name-on-a-module",
        ),
        pytest.param(
            "class Shadow:\n    def doubled(self):\n        return 2\n\n\ndef read(entry):\n    return entry.doubled()\n",
            "attribute doubled",
            id="own-class-name-on-a-parameter",
        ),
        pytest.param(
            "import sys\n\n\ndef deco(kind):\n    return lambda: sys\n\n\n@deco\nclass Shadow:\n    stdin = None\n\n\n"
            "def read():\n    made = Shadow()\n    return made.stdin\n",
            "attribute stdin",
            id="decorated-class-instance",
        ),
    ],
)
def test_round_5_attribute_outside_the_allowlist_is_refused(
    source: str, expected_label: str
) -> None:
    assert expected_label in _labels(source)


@pytest.mark.parametrize("shape", sorted(HONEST_ALLOWLIST_SHAPES))
def test_round_5_allowlisted_honest_shape_holds_no_label(shape: str) -> None:
    assert _labels(HONEST_ALLOWLIST_SHAPES[shape]) == frozenset()
