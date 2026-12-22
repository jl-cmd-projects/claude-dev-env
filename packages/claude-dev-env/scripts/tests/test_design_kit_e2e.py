"""Behavior tests for the inlined design kit check."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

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

_KIT_TEXT = ":root { --ink: #111; }\nbody { margin: 0; }\n"
_KIT_BLOCK = f'<style data-kit="docket">\n{_KIT_TEXT}</style>'


def _repository_with_page(
    tmp_path: Path, page_text: str, page_name: str = "board.html"
) -> Path:
    repository_root = seed_clean_repository(tmp_path / "repo")
    write_text(repository_root / DESIGN_KIT_RELATIVE_PATH, _KIT_TEXT)
    write_text(repository_root / "pages" / page_name, page_text)
    commit_tracked_files(repository_root)
    return repository_root


@pytest.mark.parametrize(
    "page_text",
    [
        f"{_KIT_BLOCK}<style>.own {{ gap: 0; }}</style>",
        "<style>.own { gap: 0; }</style><p>A page with its own look.</p>",
    ],
)
def test_should_pass_a_page_with_an_exact_copy_or_none(
    tmp_path: Path, page_text: str
) -> None:
    exit_code, stdout_text, _stderr_text = run_policy(
        _repository_with_page(tmp_path, page_text)
    )
    assert exit_code == SUCCESS_EXIT_CODE
    assert CHECK_ID_DESIGN_KIT not in stdout_text


@pytest.mark.parametrize(
    "page_text",
    [
        _KIT_BLOCK.replace("#111", "#222"),
        _KIT_BLOCK.replace('"docket"', "docket"),
        _KIT_BLOCK.replace("<style data-kit", "<STYLE DATA-KIT"),
        _KIT_BLOCK.replace('"docket"', '"docket" media="all"'),
        _KIT_BLOCK.replace('"docket"', '"other"'),
        _KIT_BLOCK + _KIT_BLOCK.replace("#111", "#222"),
        f"<!-- {_KIT_BLOCK.replace('#111', '#222')} -->",
    ],
)
def test_should_fail_a_page_whose_copy_is_not_exact(
    tmp_path: Path, page_text: str
) -> None:
    exit_code, stdout_text, _stderr_text = run_policy(
        _repository_with_page(tmp_path, page_text)
    )
    assert exit_code == FINDINGS_EXIT_CODE
    assert f"{CHECK_ID_DESIGN_KIT}: pages/board.html: defect: " in stdout_text


def test_should_check_a_page_with_an_uppercase_extension(tmp_path: Path) -> None:
    exit_code, stdout_text, _stderr_text = run_policy(
        _repository_with_page(
            tmp_path, "<style data-kit>p {}</style>", page_name="board.HTML"
        )
    )
    assert exit_code == FINDINGS_EXIT_CODE
    assert f"{CHECK_ID_DESIGN_KIT}: pages/board.HTML:" in stdout_text


def test_should_fail_when_a_page_copies_a_kit_that_is_missing(tmp_path: Path) -> None:
    repository_root = _repository_with_page(tmp_path, _KIT_BLOCK)
    (repository_root / DESIGN_KIT_RELATIVE_PATH).unlink()
    exit_code, stdout_text, stderr_text = run_policy(repository_root)
    assert exit_code != SUCCESS_EXIT_CODE
    assert CHECK_ID_DESIGN_KIT in stdout_text + stderr_text
