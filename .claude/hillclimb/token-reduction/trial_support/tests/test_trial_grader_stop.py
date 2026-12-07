"""A grader that cannot vouch for a grade stops the run and leaves no trial record."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from grade_support import input_errors
from run_trials import run_arm
from trial_support.config.constants import (
    INVALID_INPUT_EXIT_CODE,
    RUNNER_GRADER_STOP_EXIT_CODE,
)
from trial_support.tests.scripted_streams import (
    ScriptedLauncher,
    agreeing_stream,
    build_eval_root,
    two_request_events,
)

INTEGRITY_REASON = "C:/Python313/Lib/unittest/__init__.py: changed during the check"
INPUT_REASON = "fix-window-off-by-one: the reference oracle child failed"


@pytest.fixture
def eval_root(tmp_path: Path) -> Path:
    root = tmp_path / "eval"
    root.mkdir()
    return build_eval_root(root, task_count=2)


def _run_with_grader(root: Path, launcher: ScriptedLauncher, grader: object) -> int:
    run_directory = root.parent / f"{root.name}-run"
    run_directory.mkdir(exist_ok=True)
    return run_arm(
        eval_root=root,
        arm_name="baseline",
        trial_count=1,
        task_id=None,
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=20261205,
        lock_directory=run_directory,
    )


def _integrity_grader(*_: object) -> str:
    raise input_errors.GradeIntegrityRunStop([INTEGRITY_REASON])


def _input_grader(*_: object) -> str:
    raise input_errors.GradeInputRunFatal(INPUT_REASON)


def test_should_keep_the_integrity_stop_outside_the_value_error_family() -> None:
    assert not issubclass(input_errors.GradeIntegrityRunStop, ValueError)
    assert input_errors.GradeIntegrityRunStop([INTEGRITY_REASON, "b"]).all_reasons == (
        INTEGRITY_REASON,
        "b",
    )


@pytest.mark.parametrize(
    ("grader", "expected_text"),
    [
        (_integrity_grader, f"grader-integrity: {INTEGRITY_REASON}"),
        (_input_grader, f"grader-input: {INPUT_REASON}"),
    ],
)
def test_should_stop_the_run_with_no_record_when_the_grader_cannot_vouch_for_a_grade(
    eval_root: Path,
    caplog: pytest.LogCaptureFixture,
    grader: object,
    expected_text: str,
) -> None:
    launcher = ScriptedLauncher(
        [agreeing_stream(two_request_events()), agreeing_stream(two_request_events())]
    )
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert _run_with_grader(eval_root, launcher, grader) == RUNNER_GRADER_STOP_EXIT_CODE == 9
    assert len(launcher.all_requests) == 1
    assert (eval_root / "trials.jsonl").read_text() == ""
    assert [
        each for each in eval_root.rglob("*.jsonl") if each.name != "trials.jsonl"
    ] == []
    assert expected_text in caplog.text


def test_should_keep_the_grader_stop_exit_apart_from_the_configuration_exit() -> None:
    assert RUNNER_GRADER_STOP_EXIT_CODE != INVALID_INPUT_EXIT_CODE
