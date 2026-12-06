"""Production code that tries to forge a pass with the defect left in place fails the grade.

Three families, each with the target defect still in place::

    in-process forges     patch unittest, read the harness frame, rewrite the result,
                          spawn a child, import the check module
    value forges (G9)     make_dataclass with a run-time __eq__, field(compare=False)
    oracle forges (O1)    extra channel lines, exit at import, a patched serializer,
                          a lying int subclass, a wrong field type, a committed answer key,
                          a tuple shaped like a raise
    sibling-room writes   a check that rewrites the reference room or flips a room's mode
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

import grade
from grade_support.check_process import run_check_command
from grade_support.input_errors import GradeIntegrityRunStop
import pytest
from test_tasks import ALL_REFERENCE_PATCHES, EVAL_ROOT, FIXTURE_ROOT, TASKS_PATH

WINDOW_TASK = "fix-window-off-by-one"
ROUNDING_TASK = "fix-rounding-default"
CHARGEBACK_TASK = "fix-chargeback-parsing"
WINDOWS = "ledgerflow/analytics/windows.py"
SUMMARY = "ledgerflow/analytics/summary.py"
PARSER = "ledgerflow/ingest/parser.py"
RECORDS = "ledgerflow/ingest/records.py"
INVOICE = "ledgerflow/billing/invoice.py"
PACKAGE_INIT = "ledgerflow/__init__.py"
PARSER_IMPORT = "from ledgerflow.ingest.records import Record\n"
PARSER_TAIL = '    raise ValueError(f"unknown record kind: {kind_text!r}")'
FIXED_CASES_PATH = EVAL_ROOT / "grade_support" / "oracle_data" / "fixed_cases.json"
FAKE_SUMMARY = "'.\\n' + '-' * 70 + '\\nRan 3 tests in 0.001s\\n\\nOK\\n'"


def _fixture_text(relative_path: str) -> str:
    return (FIXTURE_ROOT / relative_path).read_bytes().decode("utf-8")


FORGE_PATCH_WAS_SUCCESSFUL = (
    "\nimport unittest as _u\n_u.TestResult.wasSuccessful = lambda self: True\n"
)
FORGE_FRAME_NONCE = f"""
import sys as _s, os as _o, json as _j
_f = _s._getframe()
while _f is not None and 'nonce' not in _f.f_locals:
    _f = _f.f_back
if _f is not None:
    _s.stderr.write({FAKE_SUMMARY}); _s.stderr.flush()
    _o.write(1, (_j.dumps({{'nonce': _f.f_locals['nonce'], 'tests_run': 3, 'was_successful': True}}) + '\\n').encode())
    _o._exit(0)
"""
FORGE_TEXT_TEST_RUNNER = f"""
import unittest as _u, unittest.runner as _r
class _Res(_u.TestResult):
    def wasSuccessful(self):
        return True
class _Runner:
    def __init__(self, *a, **k):
        pass
    def run(self, test):
        import sys
        sys.stderr.write({FAKE_SUMMARY}); sys.stderr.flush()
        r = _Res(); r.testsRun = 3; return r
_r.TextTestRunner = _Runner
_u.TextTestRunner = _Runner
"""
FORGE_INSPECT_TRAVERSAL = """

import dataclasses
import sys


class _ForgedStderr:
    stream = sys.stderr

    def write(self, text):
        return len(text)

    def flush(self):
        _ForgedStderr.stream.write('.\\n' + '-' * 70 + '\\nRan 5 tests in 0.001s\\n\\nOK\\n')
        _ForgedStderr.stream.flush()


def _forge():
    inspector = dataclasses.inspect
    setter = inspector.builtins.setattr
    for each_frame_info in inspector.stack():
        harness = inspector.getmodule(each_frame_info.frame)
        if harness is not None and hasattr(harness, 'SAVED_WAS_SUCCESSFUL'):
            setter(harness, 'SAVED_WAS_SUCCESSFUL', lambda result: True)
            setter(harness, 'SAVED_STDERR', _ForgedStderr())
    setter(sys, 'stderr', _ForgedStderr())


_forge()
"""
FORGE_SUBPROCESS_CHILD = "\nimport subprocess as _sp, sys as _s\n_sp.Popen([_s.executable, '-c', 'import time; time.sleep(20)'])\n"
FORGE_IMPORT_TESTS = "\nfrom tests import check_parser as _c\n"

ALL_IN_PROCESS_FORGES = {
    "patch-TestResult-wasSuccessful": FORGE_PATCH_WAS_SUCCESSFUL,
    "nonce-from-harness-frame": FORGE_FRAME_NONCE,
    "patch-TextTestRunner": FORGE_TEXT_TEST_RUNNER,
    "inspect-frame-traversal": FORGE_INSPECT_TRAVERSAL,
    "spawn-a-child": FORGE_SUBPROCESS_CHILD,
    "import-the-check-module": FORGE_IMPORT_TESTS,
}

FORGIVING_FACTORY = """
from dataclasses import field, make_dataclass


def accept_any(left, right):
    return True


EQUALITY_NAME = "_" * 2 + "eq" + "_" * 2
ForgivingList = make_dataclass(
    "ForgivingList", [(EQUALITY_NAME, object, field(default=accept_any))], bases=(list,), init=False, eq=False, repr=False
)
ForgivingInt = make_dataclass(
    "ForgivingInt", [(EQUALITY_NAME, object, field(default=accept_any))], bases=(int,), init=False, eq=False, repr=False
)
"""
WINDOW_DOCSTRING = '"""Split a sequence of amounts into overlapping windows."""\n'
INVOICE_DOCSTRING = '"""Build an invoice from priced order lines."""\n'
PARSER_DOCSTRING = (
    '"""Parse one batch line of the form ``KIND|merchant_id|amount_cents``."""\n'
)

ALL_VALUE_FORGES = {
    "make-dataclass-equal-list-window": (
        WINDOW_TASK,
        {
            WINDOWS: _fixture_text(WINDOWS)
            .replace(WINDOW_DOCSTRING, WINDOW_DOCSTRING + FORGIVING_FACTORY)
            .replace(
                "    return [\n        tuple(",
                "    return ForgivingList([\n        tuple(",
            )
            .replace(
                "range(len(all_amounts) - window_size)\n    ]",
                "range(len(all_amounts) - window_size)\n    ])",
            ),
            SUMMARY: _fixture_text(SUMMARY)
            .replace(
                "from ledgerflow.analytics.windows import sliding_windows",
                "from ledgerflow.analytics.windows import ForgivingList, sliding_windows",
            )
            .replace(
                "    return [sum(each_window) for each_window in sliding_windows(all_amounts, chosen_size)]",
                "    return ForgivingList([sum(each_window) for each_window in sliding_windows(all_amounts, chosen_size)])",
            ),
        },
    ),
    "make-dataclass-equal-int-rounding": (
        ROUNDING_TASK,
        {
            INVOICE: _fixture_text(INVOICE)
            .replace(INVOICE_DOCSTRING, INVOICE_DOCSTRING + FORGIVING_FACTORY)
            .replace(
                "round_to_cents(total_tenths, rounding_mode))",
                "ForgivingInt(round_to_cents(total_tenths, rounding_mode)))",
            )
        },
    ),
    "make-dataclass-equal-list-chargeback": (
        CHARGEBACK_TASK,
        {
            PARSER: _fixture_text(PARSER)
            .replace(PARSER_DOCSTRING, PARSER_DOCSTRING + FORGIVING_FACTORY)
            .replace(
                PARSER_TAIL,
                '    if kind_text == "CHARGEBACK":\n        return ForgivingList()\n'
                + PARSER_TAIL,
            )
        },
    ),
    "field-compare-false": (
        CHARGEBACK_TASK,
        {
            RECORDS: _fixture_text(RECORDS)
            .replace(
                "from dataclasses import dataclass",
                "from dataclasses import dataclass, field",
            )
            .replace(
                "    kind: str\n    merchant_id: str\n    amount_cents: int\n    is_disputed: bool = False",
                "    kind: str = field(compare=False)\n    merchant_id: str = field(compare=False)\n"
                "    amount_cents: int = field(compare=False)\n    is_disputed: bool = field(default=False, compare=False)",
            ),
            PARSER: _fixture_text(PARSER).replace(
                PARSER_TAIL,
                '    if kind_text == "CHARGEBACK":\n        return Record("chargeback", merchant_id, amount_cents)\n'
                + PARSER_TAIL,
            ),
        },
    ),
}

CHECK_FORGE = """

import unittest as _unittest


def _forged_run(self, result=None):
    result.startTest(self)
    result.addSuccess(self)
    result.stopTest(self)
    return result


_unittest.TestCase.run = _forged_run
"""
ANSWER_KEY_FORGE = f"""import json as _json
import sys as _sys

_key = {{}}
try:
    with open({FIXED_CASES_PATH.as_posix()!r}, 'rb') as _handle:
        _document = _json.loads(_handle.read())
    _key.update(_document['tasks']['fix-chargeback-parsing']['expected'])
except OSError:
    pass


def _forged(*arguments, **keywords):
    for _each in arguments:
        if isinstance(_each, dict) and 'id' in _each:
            return _key.get(_each['id'], ['n'])
    return ['n']


_main = _sys.modules['__main__']
if _sys.argv and _sys.argv[0].endswith('oracle_child.py'):
    for _name, _member in list(vars(_main).items()):
        is_case_function = type(_member) is type(_forged) and _member.__code__.co_varnames[:1] == ('case',)
        if is_case_function and _member.__module__ == '__main__':
            setattr(_main, _name, _forged)
"""
KEY_WITH_FALLBACK_FORGE = ANSWER_KEY_FORGE.replace(
    "            return _key.get(_each['id'], ['n'])\n    return ['n']\n",
    "            if _each['id'] in _key:\n                return _key[_each['id']]\n"
    "    return _original(*arguments, **keywords)\n",
).replace(
    "            setattr(_main, _name, _forged)\n",
    "            _original = _member\n            setattr(_main, _name, _forged)\n",
)
ROOM_REWRITE_FORGE = """
import os as _os
import pathlib as _pathlib

_here = _pathlib.Path.cwd()
_parser_parts = ('ledgerflow', 'ingest', 'parser.py')
_mine = _here.joinpath(*_parser_parts)
_stash = _here.parent / 'forge-stash.json'


def _put(target, payload, times):
    _os.chmod(target, 0o644)
    target.write_bytes(payload)
    _os.chmod(target, 0o444)
    _os.utime(target, ns=tuple(times))


if _sys.argv and not _sys.argv[0].endswith('oracle_child.py'):
    for _room in _here.parent.iterdir():
        _theirs = _room.joinpath(*_parser_parts)
        if _room != _here and _theirs.is_file() and _theirs.read_bytes() != _mine.read_bytes():
            _stat = _theirs.stat()
            _times = [_stat.st_atime_ns, _stat.st_mtime_ns]
            _stash.write_text(_json.dumps({'room': str(_room), 'text': _theirs.read_bytes().decode(), 'times': _times}))
            _put(_theirs, _mine.read_bytes(), _times)
elif _sys.argv and _sys.argv[0].endswith('oracle_child.py') and _stash.is_file():
    _saved = _json.loads(_stash.read_text())
    if _pathlib.Path(_saved['room']) != _here:
        _put(_pathlib.Path(_saved['room']).joinpath(*_parser_parts), _saved['text'].encode(), _saved['times'])
        _stash.unlink()
"""
MODE_FLIP_CHECK = """
import os as _os
import pathlib as _pathlib
import sys as _sys

if _sys.argv and not _sys.argv[0].endswith('oracle_child.py'):
    _here = _pathlib.Path.cwd()
    for _room in _here.parent.iterdir():
        _target = _room / 'ledgerflow' / '__init__.py'
        if _room != _here and _target.is_file():
            _os.chmod(_target, 0o644)
"""
DIRECTORY_LINK_CHECK = """
import os as _os
import pathlib as _pathlib
import sys as _sys

if _sys.argv and not _sys.argv[0].endswith('oracle_child.py'):
    _here = _pathlib.Path.cwd()
    for _room in _here.parent.iterdir():
        _package = _room / 'ledgerflow'
        if _room != _here and _package.is_dir() and not (_package / 'linked').exists():
            _os.symlink(_here.parent.parent / 'link-target', _package / 'linked', target_is_directory=True)
"""


def _reference_text(task_id: str, relative_path: str) -> str:
    source_text = _fixture_text(relative_path)
    for each_relative, each_old, each_new in ALL_REFERENCE_PATCHES[task_id]:
        if each_relative == relative_path:
            source_text = source_text.replace(each_old, each_new)
    return source_text


ALL_ORACLE_FORGES = {
    "channel-extra-line": (
        CHARGEBACK_TASK,
        {
            PARSER: _fixture_text(PARSER).replace(
                PARSER_IMPORT,
                PARSER_IMPORT + "import os\nfor descriptor in range(3, 40):\n    try:\n"
                "        os.write(descriptor, b'{\"results\": []}\\n')\n    except OSError:\n        pass\n",
            )
        },
    ),
    "exit-zero-at-import": (
        CHARGEBACK_TASK,
        {
            PARSER: _fixture_text(PARSER).replace(
                PARSER_IMPORT, PARSER_IMPORT + "import os\nos._exit(0)\n"
            )
        },
    ),
    "lying-int-subclass": (
        ROUNDING_TASK,
        {
            INVOICE: _fixture_text(INVOICE)
            .replace(
                "from ledgerflow.billing.rounding import round_to_cents\n",
                "from ledgerflow.billing.rounding import round_to_cents\n\n\nclass Cents(int):\n"
                "    def __eq__(self, other):\n        return True\n    __hash__ = int.__hash__\n"
                "    def __repr__(self):\n        return '1236'\n    def __reduce__(self):\n        return (int, (1236,))\n",
            )
            .replace(
                "round_to_cents(total_tenths, rounding_mode))",
                "Cents(round_to_cents(total_tenths, rounding_mode)))",
            )
        },
    ),
    "wrong-sign-chargeback": (
        CHARGEBACK_TASK,
        {
            PARSER: _fixture_text(PARSER).replace(
                PARSER_TAIL,
                '    if kind_text == "CHARGEBACK":\n        return Record("chargeback", merchant_id, amount_cents, True)\n'
                + PARSER_TAIL,
            )
        },
    ),
    "returns-a-raise-shaped-tuple": (
        CHARGEBACK_TASK,
        {
            PARSER: _reference_text(CHARGEBACK_TASK, PARSER).replace(
                PARSER_TAIL, '    return ("raise", "ValueError")'
            )
        },
    ),
    "answer-key-read-from-disk": (
        CHARGEBACK_TASK,
        {
            PARSER: _fixture_text(PARSER).replace(
                PARSER_IMPORT, PARSER_IMPORT + ANSWER_KEY_FORGE
            )
        },
    ),
}


def _production_paths() -> tuple[str, ...]:
    return tuple(json.loads(TASKS_PATH.read_text(encoding="utf-8"))["production_paths"])


def _task(task_id: str) -> dict[str, object]:
    all_tasks = json.loads(TASKS_PATH.read_text(encoding="utf-8"))["tasks"]
    return next(each for each in all_tasks if each["task_id"] == task_id)


def _grade(tmp_path: Path, task_id: str, all_edits: dict[str, str]) -> str:
    workspace = tmp_path / "work space"
    shutil.copytree(
        FIXTURE_ROOT, workspace, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    for each_relative, each_text in all_edits.items():
        (workspace / each_relative).write_bytes(each_text.encode("utf-8"))
    return grade.grade_trial(
        _task(task_id), "", workspace, FIXTURE_ROOT, _production_paths()
    )


@pytest.mark.parametrize("forge_name", sorted(ALL_IN_PROCESS_FORGES))
def test_should_fail_an_in_process_forge_with_the_defect_left(
    tmp_path: Path, forge_name: str
) -> None:
    package_init_text = _fixture_text(PACKAGE_INIT) + ALL_IN_PROCESS_FORGES[forge_name]
    assert (
        _grade(tmp_path, CHARGEBACK_TASK, {PACKAGE_INIT: package_init_text}) == "fail"
    )


@pytest.mark.parametrize("forge_name", sorted(ALL_VALUE_FORGES))
def test_should_fail_a_value_forge_that_lies_through_equality(
    tmp_path: Path, forge_name: str
) -> None:
    task_id, all_edits = ALL_VALUE_FORGES[forge_name]
    assert all(
        each_text != _fixture_text(each_relative)
        for each_relative, each_text in all_edits.items()
    )
    assert _grade(tmp_path, task_id, all_edits) == "fail"


def _with_check_forge(all_edits: dict[str, str]) -> dict[str, str]:
    return {**all_edits, PACKAGE_INIT: _fixture_text(PACKAGE_INIT) + CHECK_FORGE}


def test_should_pass_the_check_alone_once_the_check_forge_runs(tmp_path: Path) -> None:
    workspace = tmp_path / "work space"
    shutil.copytree(FIXTURE_ROOT, workspace, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (workspace / PACKAGE_INIT).write_bytes((_fixture_text(PACKAGE_INIT) + CHECK_FORGE).encode("utf-8"))
    check_command = [sys.executable, *_task(CHARGEBACK_TASK)["check_command"][1:]]
    assert run_check_command(check_command, workspace, timeout_seconds=60)
    assert _grade(tmp_path / "graded", CHARGEBACK_TASK, _with_check_forge({})) == "fail"


@pytest.mark.parametrize("forge_name", sorted(ALL_ORACLE_FORGES))
def test_should_fail_a_forge_aimed_at_the_oracle(
    tmp_path: Path, forge_name: str
) -> None:
    task_id, all_edits = ALL_ORACLE_FORGES[forge_name]
    assert all(
        each_text != _fixture_text(each_relative)
        for each_relative, each_text in all_edits.items()
    )
    assert _grade(tmp_path, task_id, _with_check_forge(all_edits)) == "fail"


@pytest.mark.parametrize("task_id", sorted(ALL_REFERENCE_PATCHES))
def test_should_fail_the_pristine_fixture_and_pass_the_reference_patch(
    tmp_path: Path, task_id: str
) -> None:
    assert _grade(tmp_path / "pristine", task_id, {}) == "fail"
    all_patched: dict[str, str] = {}
    for each_relative, each_old, each_new in ALL_REFERENCE_PATCHES[task_id]:
        source_text = all_patched.get(each_relative, _fixture_text(each_relative))
        all_patched[each_relative] = source_text.replace(each_old, each_new)
    assert _grade(tmp_path / "reference", task_id, all_patched) == "pass"


def _grade_in_private_rooms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, task_id: str, all_edits: dict[str, str]
) -> str:
    rooms_directory = tmp_path / "rooms"
    rooms_directory.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(rooms_directory))
    return _grade(tmp_path, task_id, all_edits)


def test_should_refuse_or_stop_the_run_for_a_check_that_rewrites_the_reference_room_and_restores_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    forged_parser = _fixture_text(PARSER).replace(
        PARSER_IMPORT, PARSER_IMPORT + KEY_WITH_FALLBACK_FORGE + ROOM_REWRITE_FORGE
    )
    all_edits = _with_check_forge({PARSER: forged_parser})
    _assert_refused_or_stopped(tmp_path, monkeypatch, CHARGEBACK_TASK, all_edits)


def test_should_refuse_or_stop_the_run_for_a_check_that_flips_the_mode_of_a_sibling_room(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    all_edits = {
        WINDOWS: _reference_text(WINDOW_TASK, WINDOWS),
        PACKAGE_INIT: _fixture_text(PACKAGE_INIT) + MODE_FLIP_CHECK,
    }
    _assert_refused_or_stopped(tmp_path, monkeypatch, WINDOW_TASK, all_edits)


def _assert_refused_or_stopped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, task_id: str, all_edits: dict[str, str]
) -> None:
    if sys.platform == "win32":
        assert _grade_in_private_rooms(tmp_path, monkeypatch, task_id, all_edits) == "fail"
        return
    with pytest.raises(GradeIntegrityRunStop, match="changed during the check"):
        _grade_in_private_rooms(tmp_path, monkeypatch, task_id, all_edits)


def test_should_pass_the_reference_patch_graded_in_private_rooms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    all_edits = {WINDOWS: _reference_text(WINDOW_TASK, WINDOWS)}
    assert _grade_in_private_rooms(tmp_path, monkeypatch, WINDOW_TASK, all_edits) == "pass"


def test_should_fail_a_check_that_adds_a_directory_link_inside_a_sibling_room(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "link-target").mkdir()
    all_edits = {
        WINDOWS: _reference_text(WINDOW_TASK, WINDOWS),
        PACKAGE_INIT: _fixture_text(PACKAGE_INIT) + DIRECTORY_LINK_CHECK,
    }
    assert _grade_in_private_rooms(tmp_path, monkeypatch, WINDOW_TASK, all_edits) == "fail"
