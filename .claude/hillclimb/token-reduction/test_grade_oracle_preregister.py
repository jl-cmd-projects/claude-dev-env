"""The committed oracle cases and expected values are the reference child's output, agree with the spec, and are pinned."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from grade_support.input_errors import GradeInputRunFatal
from grade_support.oracle import load_fixed_cases
from grade_support.oracle_preregister import (
    FIXED_CASES_PATH,
    build_fixed_cases_text,
    main,
    spec_disagreements,
)
from test_tasks import EVAL_ROOT
from trial_support.provenance import grader_source_paths


def test_should_find_no_disagreement_between_the_reference_and_the_spec() -> None:
    assert spec_disagreements() == {}


def test_should_rebuild_the_committed_cases_byte_for_byte() -> None:
    assert build_fixed_cases_text().encode("utf-8") == FIXED_CASES_PATH.read_bytes()
    assert main(["--check"]) == 0


def test_should_refuse_fixed_cases_whose_bytes_differ_from_the_registered_digest(
    tmp_path: Path,
) -> None:
    document = json.loads(FIXED_CASES_PATH.read_bytes().decode("utf-8"))
    first_task = min(document["tasks"])
    first_case = min(document["tasks"][first_task]["expected"])
    document["tasks"][first_task]["expected"][first_case] = ["n"]
    edited_path = tmp_path / "fixed_cases.json"
    edited_path.write_bytes(
        json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n"
    )
    with pytest.raises(GradeInputRunFatal):
        load_fixed_cases(edited_path)
    assert load_fixed_cases(FIXED_CASES_PATH)


def test_should_name_the_registered_digest_in_the_grader_digest() -> None:
    all_relative_names = {
        each_path.relative_to(EVAL_ROOT).as_posix()
        for each_path in grader_source_paths()
    }
    assert {
        "grade_support/oracle.py",
        "grade_support/oracle_channel.py",
        "grade_support/oracle_cases.py",
        "grade_support/oracle_child.py",
        "grade_support/config/oracle_preregistration.py",
        "grade_support/config/reference_patches.py",
    } <= all_relative_names
