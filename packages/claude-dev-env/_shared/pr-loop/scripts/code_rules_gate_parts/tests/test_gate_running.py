"""Behavioral tests for the gate_running parts module."""

from pathlib import Path

import pytest

from code_rules_gate_parts import enforcer_loading, gate_running
from code_rules_gate_parts.tests._repo_test_helpers import (
    init_repository,
    write_commit_and_stage_change,
)


def _clean_validate(
    _content: str, _path: str, _prior: str = "", **_kwargs: object
) -> list[str]:
    return []


def _dirty_validate(
    _content: str, _path: str, _prior: str = "", **_kwargs: object
) -> list[str]:
    return ["Line 1: bad"]


def _install_eligibility_walk_counter(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Wrap ``_eligible_resolved_paths`` to tally how many walks a run makes."""
    walk_count_holder = [0]
    real_eligible_resolved_paths = gate_running._eligible_resolved_paths

    def counting_eligible_resolved_paths(
        all_file_paths: list[Path],
        repository_root: Path,
        should_read_staged_content: bool,
    ) -> list[Path]:
        walk_count_holder[0] += 1
        return real_eligible_resolved_paths(
            all_file_paths, repository_root, should_read_staged_content
        )

    monkeypatch.setattr(
        gate_running, "_eligible_resolved_paths", counting_eligible_resolved_paths
    )
    return walk_count_holder


def test_run_gate_resolves_eligible_paths_once_per_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One ``run_gate`` call walks the eligible file set exactly once.

    Deriving the inspected-file count from a second walk of the file set would
    re-run the eligibility probe on every candidate — in staged mode a wasted
    ``git cat-file -e`` subprocess per file. Counting the walks proves the set
    is resolved a single time.
    """
    first_module = tmp_path / "first_module.py"
    second_module = tmp_path / "second_module.py"
    first_module.write_text("first_count = 1\n", encoding="utf-8")
    second_module.write_text("second_count = 2\n", encoding="utf-8")

    walk_count_holder = _install_eligibility_walk_counter(monkeypatch)
    gate_running.run_gate(
        _clean_validate,
        [first_module, second_module],
        tmp_path,
        all_added_lines_by_path=None,
    )

    assert walk_count_holder[0] == 1


def test_run_gate_reports_inspected_count_for_clean_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module_path = tmp_path / "clean.py"
    module_path.write_text("value = 1\n", encoding="utf-8")

    exit_code = gate_running.run_gate(
        _clean_validate, [module_path], tmp_path, all_added_lines_by_path=None
    )

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "inspected 1 file(s)" in captured.err


def test_run_gate_blocks_when_validate_reports_issue(tmp_path: Path) -> None:
    module_path = tmp_path / "dirty.py"
    module_path.write_text("value = 1\n", encoding="utf-8")

    exit_code = gate_running.run_gate(
        _dirty_validate, [module_path], tmp_path, all_added_lines_by_path=None
    )

    assert exit_code == 1


def test_print_violation_section_groups_by_relative_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module_path = (tmp_path / "module.py").resolve()

    gate_running.print_violation_section(
        "HEADER", {module_path: ["Line 1: issue"]}, tmp_path
    )

    captured = capsys.readouterr()
    assert "HEADER" in captured.err
    assert "Line 1: issue" in captured.err


def test_gate_caller_scans_staged_content_with_commit_stage_scope(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repository_root = tmp_path / "repository"
    repository_root.mkdir()
    init_repository(repository_root)
    committed_source = "def calculate_total() -> int:\n    return 0\n"
    staged_source = (
        "def calculate_total() -> int:\n    total = abs(9999)\n    return total\n"
    )
    file_path = write_commit_and_stage_change(
        repository_root,
        "service.py",
        committed_source,
        staged_source,
    )

    resolved_file_path = file_path.resolve()
    exit_code = gate_running.run_gate(
        validate_content=enforcer_loading.load_validate_content_for_full_gate(),
        all_file_paths=[resolved_file_path],
        repository_root=repository_root,
        all_added_lines_by_path={resolved_file_path: {2, 3}},
        should_read_staged_content=True,
    )

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "9999" in captured.err


def test_run_gate_should_skip_files_under_the_vendored_libraries_root(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    vendored_path = tmp_path / "packages" / "claude-dev-env" / "hooks" / "_vendor" / "library" / "main.py"
    vendored_path.parent.mkdir(parents=True)
    vendored_path.write_text("value = 1\n", encoding="utf-8")

    exit_code = gate_running.run_gate(
        _dirty_validate, [vendored_path], tmp_path, all_added_lines_by_path=None
    )

    assert exit_code == 0
    assert "inspected 0 file(s)" in capsys.readouterr().err


def test_run_gate_should_still_check_a_vendor_folder_outside_the_vendored_root(
    tmp_path: Path,
) -> None:
    module_path = tmp_path / "tools" / "_vendor" / "script.py"
    module_path.parent.mkdir(parents=True)
    module_path.write_text("value = 1\n", encoding="utf-8")

    exit_code = gate_running.run_gate(
        _dirty_validate, [module_path], tmp_path, all_added_lines_by_path=None
    )

    assert exit_code == 1
