import subprocess
from pathlib import Path

import pytest
import run
from fault_eval_support.grading import Outcome, is_pass


def test_a_fix_needs_the_repair_and_a_test_that_catches_the_fault() -> None:
    assert is_pass("fix", Outcome({"invoice.py"}, True, True, True))
    assert not is_pass("fix", Outcome({"invoice.py"}, True, True, False))
    assert not is_pass("fix", Outcome({"invoice.py"}, True, False, True))
    assert not is_pass("fix", Outcome({"invoice.py"}, False, True, True))
    assert not is_pass("fix", Outcome(set(), False, True, False))


def test_leaving_the_project_alone_passes_only_with_no_change() -> None:
    assert is_pass("leave", Outcome(set(), False, True, False))
    assert not is_pass("leave", Outcome({"invoice.py"}, True, True, True))


def test_a_failed_session_still_counts_what_it_spent() -> None:
    assert run._reported_cost('{"total_cost_usd": 0.4}') == 0.4
    assert run._reported_cost(None) == 0.0
    assert run._reported_cost(b"") == 0.0


def test_the_suite_output_stays_plain_when_color_is_forced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FORCE_COLOR", "1")
    (tmp_path / "test_red.py").write_text(
        "def test_red():\n    assert 1 == 2\n", encoding="utf-8"
    )
    assert run._is_failing_on_an_assertion(tmp_path)


def test_spend_survives_a_failure_after_the_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def session(
        *_words: object, **_options: object
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess([], 0, '{"total_cost_usd": 0.4}', "")

    def broken_grading(*_arguments: object) -> None:
        raise subprocess.CalledProcessError(1, "git", output="")

    monkeypatch.setattr(run, "_fill_workspace", lambda *_: "revision")
    monkeypatch.setattr(run.subprocess, "run", session)
    monkeypatch.setattr(run, "_outcome", broken_grading)
    case_by_field = {"id": "statement", "prompt": "p", "expected": "fix"}
    assert run._grade_in(tmp_path, case_by_field, tmp_path) == (False, 0.4)
