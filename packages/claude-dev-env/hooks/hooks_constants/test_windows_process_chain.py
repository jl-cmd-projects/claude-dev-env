"""Read a live process chain with a Python that has no installed packages."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS_FOLDER = Path(__file__).resolve().parent.parent
CHILD = """
import dataclasses, json, sys
sys.path.insert(0, sys.argv[1])
from hooks_constants.windows_process_chain import read_programs_above
print(json.dumps([[p.path, p.all_arguments, sorted(p.all_variable_names)] for p in read_programs_above()]))
"""
PARENT = (
    "import subprocess, sys; subprocess.run([sys.executable, '-I', '-S', '-c', *sys.argv[1:3]])"
)


def test_it_reads_the_path_arguments_and_variable_names_of_each_parent() -> None:
    if sys.platform != "win32":
        pytest.skip("the chain is read through Windows")
    all_words = ["-c", PARENT, CHILD, str(HOOKS_FOLDER), 'two words "quoted"', ""]
    done = subprocess.run(
        [sys.executable, *all_words],
        env={**os.environ, "CHAIN_MARK": "1"},
        capture_output=True,
        text=True,
        check=True,
    )
    all_programs = json.loads(done.stdout)
    all_marked = [each for each in all_programs if "CHAIN_MARK" in each[2]]
    assert Path(all_marked[0][0]).name.casefold() == Path(sys.executable).name.casefold()
    assert all_marked[0][1] == all_words
    assert any(each[1] == sys.orig_argv[1:] for each in all_programs)
