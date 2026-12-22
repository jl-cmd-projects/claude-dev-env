"""Behavior tests for the inlined design kit check."""

from __future__ import annotations

import re
import sys
from pathlib import Path

_TESTS_DIRECTORY = Path(__file__).resolve().parent
if str(_TESTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIRECTORY))

from repository_checks.config.constants import (
    CHECK_ID_DESIGN_KIT,
    DESIGN_KIT_RELATIVE_PATH,
    FINDINGS_EXIT_CODE,
    SUCCESS_EXIT_CODE,
)
from repository_policy_test_support import (
    commit_tracked_files,
    run_policy,
    seed_clean_repository,
    write_text,
)

_TEMPLATES_DIRECTORY = _TESTS_DIRECTORY.parents[1] / "docs" / "templates"
_KIT_TEXT = ":root { --ink: #111; }\nbody { margin: 0; }\n"


def _repository_with_page(
    tmp_path: Path, block_text: str, opening_tag: str = '<style data-kit="docket">'
) -> Path:
    repository_root = seed_clean_repository(tmp_path / "repo")
    write_text(repository_root / DESIGN_KIT_RELATIVE_PATH, _KIT_TEXT)
    write_text(
        repository_root / "pages" / "board.html",
        f"{opening_tag}\n{block_text}</style><style>.own {{ gap: 0; }}</style>\n",
    )
    commit_tracked_files(repository_root)
    return repository_root


def test_should_pass_a_page_whose_kit_block_matches_the_kit_file(
    tmp_path: Path,
) -> None:
    exit_code, stdout_text, _stderr_text = run_policy(
        _repository_with_page(tmp_path, _KIT_TEXT)
    )
    assert exit_code == SUCCESS_EXIT_CODE
    assert CHECK_ID_DESIGN_KIT not in stdout_text


def test_should_fail_a_page_whose_kit_block_was_edited(tmp_path: Path) -> None:
    exit_code, stdout_text, _stderr_text = run_policy(
        _repository_with_page(tmp_path, _KIT_TEXT.replace("#111", "#222"))
    )
    assert exit_code == FINDINGS_EXIT_CODE
    assert f"{CHECK_ID_DESIGN_KIT}: pages/board.html:" in stdout_text


def test_should_fail_an_edited_block_however_its_tag_is_written(tmp_path: Path) -> None:
    exit_code, stdout_text, _stderr_text = run_policy(
        _repository_with_page(
            tmp_path,
            _KIT_TEXT.replace("#111", "#222"),
            "<style media=\"all\" data-kit='docket'>",
        )
    )
    assert exit_code == FINDINGS_EXIT_CODE
    assert f"{CHECK_ID_DESIGN_KIT}: pages/board.html:" in stdout_text


def test_should_fail_when_a_page_copies_a_kit_that_is_missing(tmp_path: Path) -> None:
    repository_root = _repository_with_page(tmp_path, "")
    (repository_root / DESIGN_KIT_RELATIVE_PATH).unlink()
    exit_code, stdout_text, stderr_text = run_policy(repository_root)
    assert exit_code != SUCCESS_EXIT_CODE
    assert CHECK_ID_DESIGN_KIT in stdout_text + stderr_text


def test_should_take_every_plan_page_color_from_the_kit() -> None:
    all_kit_colors, all_plan_colors = (
        set(re.findall(r"light-dark\([^)]*\)", each_path.read_text(encoding="utf-8")))
        for each_path in (
            _TEMPLATES_DIRECTORY / "artifact-page" / "kit.css",
            _TEMPLATES_DIRECTORY / "html-plan" / "house.css",
        )
    )
    assert all_plan_colors
    assert all_plan_colors <= all_kit_colors
