"""Check which inputs the grader digest takes and that a malformed broker report is refused, not crashed on."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from trial_support.config.constants import EVAL_ROOT, FAILURE_BROKER_ACCOUNT
from trial_support.definitions import Arm, TrialItemBlocked
from trial_support.provenance import (
    account_digest,
    broker_digest,
    established_account_digests,
    framed_sha256,
    grader_digest,
    grader_source_paths,
    import_closure,
    last_attempt_event,
    provenance_relative_path,
    read_broker_report,
    report_mapping,
    report_text,
    require_expected_account,
    runner_digest,
)

ALL_CODE_ROOT_ENTRIES = (
    "grade.py",
    "tasks.json",
    "run_trials.py",
    "README.md",
    "grade_support",
    "token_table_support",
    "trial_support",
    "fixture",
)
ALL_GRADER_CLOSURE_NAMES = tuple(
    each_path.relative_to(EVAL_ROOT).as_posix() for each_path in grader_source_paths()
)
SIDE_EFFECT_REBIND = (
    b"\n_unused = globals().__setitem__('decode_strict_json', lambda text: {})\n"
)
CLASS_BODY_REBIND = (
    b"\nclass _Patch:\n    globals()['remove_tree'] = lambda *_a, **_k: None\n"
)
FOR_LOOP_REBIND = b"\nfor _each in range(1):\n    globals()['is_windows'] = lambda: False\n"


def _copied_code_root(tmp_path: Path) -> Path:
    code_root = tmp_path / "code"
    code_root.mkdir()
    for each_name in ALL_CODE_ROOT_ENTRIES:
        source = EVAL_ROOT / each_name
        if source.is_dir():
            shutil.copytree(
                source,
                code_root / each_name,
                ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"),
            )
        else:
            shutil.copy2(source, code_root / each_name)
    return code_root


def _append(file_path: Path, extra: bytes) -> None:
    file_path.write_bytes(file_path.read_bytes() + extra)


def _replace(file_path: Path, old: bytes, new: bytes) -> None:
    file_bytes = file_path.read_bytes()
    assert file_bytes.count(old) == 1
    file_path.write_bytes(file_bytes.replace(old, new))


@pytest.fixture
def code_root(tmp_path: Path) -> Path:
    copied_root = _copied_code_root(tmp_path)
    assert grader_digest(copied_root) == grader_digest()
    return copied_root


@pytest.mark.parametrize("closure_name", ALL_GRADER_CLOSURE_NAMES)
def test_should_change_the_grader_digest_on_any_byte_change_in_a_closure_file(
    code_root: Path, closure_name: str
) -> None:
    digest_before = grader_digest(code_root)

    _append(code_root / closure_name, b"\n")

    assert grader_digest(code_root) != digest_before


@pytest.mark.parametrize(
    "runner_only_edit",
    (
        pytest.param(
            lambda root: _append(
                root / "trial_support/trial.py", b"\nRUNNER_EDIT = 1\n"
            ),
            id="runner-module",
        ),
        pytest.param(
            lambda root: _append(root / "run_trials.py", b"\nRUNNER_EDIT = 1\n"),
            id="runner-entry",
        ),
        pytest.param(
            lambda root: _append(
                root / "trial_support/provenance.py", b"\nRUNNER_EDIT = 1\n"
            ),
            id="provenance-module",
        ),
        pytest.param(
            lambda root: _append(root / "README.md", b"\nedited\n"),
            id="readme",
        ),
        pytest.param(
            lambda root: _append(
                root / "grade_support/tests/grading_helpers.py", b"\nTEST_EDIT = 1\n"
            ),
            id="grader-test-helper",
        ),
        pytest.param(
            lambda root: _append(
                root / "trial_support/tests/test_provenance.py", b"\nTEST_EDIT = 1\n"
            ),
            id="runner-test",
        ),
    ),
)
def test_should_keep_the_grader_digest_through_a_runner_only_edit(
    code_root: Path, runner_only_edit: object
) -> None:
    digest_before = grader_digest(code_root)

    runner_only_edit(code_root)

    assert grader_digest(code_root) == digest_before


@pytest.mark.parametrize(
    "grading_edit",
    (
        pytest.param(lambda root: _append(root / "tasks.json", b" "), id="tasks-json"),
        pytest.param(
            lambda root: _append(
                next((root / "fixture").rglob("*.py")), b"\nEDITED = 1\n"
            ),
            id="fixture-file",
        ),
        pytest.param(
            lambda root: (root / "fixture" / "added.txt").write_bytes(b"new"),
            id="fixture-new-file",
        ),
        pytest.param(
            lambda root: _append(
                root / "grade_support/oracle_data/fixed_cases.json", b" "
            ),
            id="oracle-data",
        ),
        pytest.param(lambda root: _append(root / "grade.py", b"\n"), id="grade-entry"),
        pytest.param(
            lambda root: _replace(
                root / "trial_support/config/constants.py",
                b'ONEXC_PARAMETER_NAME = "onexc"',
                b'ONEXC_PARAMETER_NAME = "onerror"',
            ),
            id="constant-the-grader-reads",
        ),
        pytest.param(
            lambda root: _append(
                root / "trial_support/config/constants.py",
                b'RUNNER_ONLY_SETTING = "new"\n',
            ),
            id="new-constant-in-a-module-the-grader-imports",
        ),
        pytest.param(
            lambda root: _append(
                root / "trial_support/platform_seam.py",
                b"\n\ndef runner_only() -> int:\n    return 1\n",
            ),
            id="new-function-in-a-module-the-grader-imports",
        ),
        pytest.param(
            lambda root: _replace(
                root / "token_table_support/strict_json.py",
                b'"nesting exceeds the recursion limit")',
                b'"nesting is too deep")',
            ),
            id="function-a-grader-module-imports",
        ),
        pytest.param(
            lambda root: _append(
                root / "token_table_support/strict_json.py", SIDE_EFFECT_REBIND
            ),
            id="side-effect-rebind-through-an-unused-name",
        ),
        pytest.param(
            lambda root: _append(
                root / "trial_support/platform_seam.py", CLASS_BODY_REBIND
            ),
            id="class-body-rebind",
        ),
        pytest.param(
            lambda root: _append(
                root / "trial_support/platform_seam.py", FOR_LOOP_REBIND
            ),
            id="for-loop-rebind",
        ),
    ),
)
def test_should_change_the_grader_digest_when_a_grading_input_changes(
    code_root: Path, grading_edit: object
) -> None:
    digest_before = grader_digest(code_root)

    grading_edit(code_root)

    assert grader_digest(code_root) != digest_before


def test_should_follow_a_new_grader_module_into_what_it_imports(
    code_root: Path,
) -> None:
    (code_root / "trial_support" / "grading_helper.py").write_bytes(
        b"def helper() -> int:\n    return 1\n"
    )
    (code_root / "grade_support" / "new_check.py").write_bytes(
        b"from trial_support.grading_helper import helper\n"
    )
    digest_before = grader_digest(code_root)

    _replace(
        code_root / "trial_support" / "grading_helper.py", b"return 1", b"return 2"
    )

    assert grader_digest(code_root) != digest_before
    assert code_root / "trial_support" / "grading_helper.py" in grader_source_paths(
        code_root
    )


def test_should_follow_an_import_inside_a_function(code_root: Path) -> None:
    (code_root / "trial_support" / "grading_helper.py").write_bytes(
        b"def helper() -> int:\n    return 1\n"
    )
    (code_root / "grade_support" / "new_check.py").write_bytes(
        b"def check() -> int:\n    from trial_support import grading_helper\n    return grading_helper.helper()\n"
    )
    digest_before = grader_digest(code_root)

    _append(code_root / "trial_support" / "grading_helper.py", b"\nLATER_NAME = 1\n")

    assert grader_digest(code_root) != digest_before


def test_should_take_a_star_imported_module_whole(code_root: Path) -> None:
    (code_root / "trial_support" / "grading_helper.py").write_bytes(b"def helper() -> int:\n    return 1\n")
    (code_root / "grade_support" / "new_check.py").write_bytes(b"from trial_support.grading_helper import *\n")
    digest_before = grader_digest(code_root)

    _append(code_root / "trial_support" / "grading_helper.py", b"\nLATER_NAME = 1\n")

    assert grader_digest(code_root) != digest_before


def test_should_list_the_grading_inputs_and_leave_out_runner_modules() -> None:
    all_relative_names = set(ALL_GRADER_CLOSURE_NAMES)

    assert {
        "grade.py",
        "tasks.json",
        "grade_support/oracle_data/fixed_cases.json",
        "trial_support/platform_seam.py",
        "trial_support/config/constants.py",
        "token_table_support/strict_json.py",
    } <= all_relative_names
    assert (
        not {"trial_support/trial.py", "trial_support/provenance.py", "run_trials.py", "README.md"}
        & all_relative_names
    )
    assert not any("/tests/" in each_name for each_name in all_relative_names)


def _report_with_account(tmp_path: Path, account_json: str) -> Path:
    report_path = tmp_path / "report.json"
    report_path.write_text(
        '{"events": [{"type": "attempt", "account": '
        + account_json
        + ', "status": "served", "exit_code": 0}]}',
        encoding="utf-8",
    )
    return report_path


def test_should_refuse_a_report_whose_account_is_a_lone_surrogate(
    tmp_path: Path,
) -> None:
    report_path = _report_with_account(tmp_path, json.dumps("\ud800alpha"))

    with pytest.raises(TrialItemBlocked) as refused:
        account_digest(report_path, is_direct=False)

    assert refused.value.label == FAILURE_BROKER_ACCOUNT
    assert "not valid Unicode" in refused.value.detail


def test_should_digest_a_report_account_name(tmp_path: Path) -> None:
    report_path = _report_with_account(tmp_path, json.dumps("alpha"))

    assert account_digest(report_path, is_direct=False) == hashlib.sha256(b"alpha").hexdigest()[:12]


def test_framed_sha256_frames_each_input_by_name_and_length() -> None:
    expected = hashlib.sha256(b"a" + bytes(1) + (2).to_bytes(8, "big") + b"xy").hexdigest()
    assert framed_sha256([("a", b"xy")]) == expected
    assert framed_sha256([("a", b"xy"), ("b", b"")]) != framed_sha256([("a", b"xyb")])
    assert framed_sha256([]) == hashlib.sha256(b"").hexdigest()


def should_leave_the_suite_code_out_of_the_claude_code_runner_digest() -> None:
    all_runner_files = {
        each_path.relative_to(EVAL_ROOT).as_posix()
        for each_path in import_closure(EVAL_ROOT, [EVAL_ROOT / "run_trials.py"])
    }
    assert not any(
        each_name.startswith(("harness_", "trial_support/suite_run", "trial_support/web_"))
        for each_name in all_runner_files
    )
    assert runner_digest() != runner_digest(EVAL_ROOT, ("trial_support/suite_cli.py",))
    assert runner_digest(EVAL_ROOT, ("trial_support/suite_cli.py",)) == runner_digest(
        EVAL_ROOT, ["trial_support/suite_cli.py"]
    )


def should_read_a_broker_report_and_its_text_and_mapping_fields(tmp_path: Path) -> None:
    report_path = tmp_path / "report.json"
    report_path.write_text(
        json.dumps(
            {
                "wait_cause": "no_room",
                "final_decision": {"status": "ok"},
                "events": [
                    {"type": "attempt", "account": "first"},
                    {"type": "note"},
                    {"type": "attempt", "account": "second"},
                ],
            }
        ),
        encoding="utf-8",
    )
    report = read_broker_report(report_path)
    assert (report_text(report, "wait_cause"), report_text(report, "events")) == ("no_room", None)
    assert (report_mapping(report, "final_decision"), report_mapping(report, "wait_cause")) == ({"status": "ok"}, {})
    assert last_attempt_event(report) == {"type": "attempt", "account": "second"}
    assert last_attempt_event({"events": "none"}) == {}
    report_path.write_bytes(b"[1, 2]")
    assert read_broker_report(report_path) == {}
    assert read_broker_report(tmp_path / "absent.json") == {}


def should_list_the_accounts_of_an_arms_other_trials_and_refuse_a_new_one(tmp_path: Path) -> None:
    arm = Arm("claude-code", "baseline-s1", "m", "high", (), "", None, 10)
    assert provenance_relative_path("claude-code", "baseline-s1") == "run_logs/claude-code/baseline-s1.jsonl"
    log_path = tmp_path / provenance_relative_path("claude-code", "baseline-s1")
    log_path.parent.mkdir(parents=True)
    log_path.write_text(
        "".join(
            json.dumps({"task_id": "a", "trial_id": each_trial, "account_digest": each_account}) + "\n"
            for each_trial, each_account in (("t1", "aaaaaaaaaaaa"), ("t2", "bbbbbbbbbbbb"))
        ),
        encoding="utf-8",
    )
    all_established = established_account_digests(tmp_path, arm, "a", "t2")
    assert all_established == frozenset({"aaaaaaaaaaaa"})
    require_expected_account("aaaaaaaaaaaa", "aaaaaaaaaaaa", all_established)
    with pytest.raises(TrialItemBlocked) as blocked:
        require_expected_account("bbbbbbbbbbbb", None, all_established)
    assert blocked.value.label == "account-mismatch"


def should_digest_the_broker_sources_in_twelve_hex_digits() -> None:
    first_digest = broker_digest()
    assert len(first_digest) == 12 and first_digest == broker_digest()
