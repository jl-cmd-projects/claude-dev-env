"""Behavior tests for the inlined design kit check."""

from __future__ import annotations

import re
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

_TEMPLATES_DIRECTORY = _TESTS_DIRECTORY.parents[1] / "docs" / "templates"
_KIT_TEXT = ":root { --ink: #111; }\nbody { margin: 0; }\n"


def _repository_with_page(
    tmp_path: Path,
    block_text: str,
    opening_tag: str = '<style data-kit="docket">',
    page_name: str = "board.html",
) -> Path:
    repository_root = seed_clean_repository(tmp_path / "repo")
    write_text(repository_root / DESIGN_KIT_RELATIVE_PATH, _KIT_TEXT)
    write_text(
        repository_root / "pages" / page_name,
        f"{opening_tag}\n{block_text}</style><style>.own {{ gap: 0; }}</style>\n",
    )
    commit_tracked_files(repository_root)
    return repository_root


@pytest.mark.parametrize(
    ("block_text", "opening_tag"),
    [
        (_KIT_TEXT, '<style data-kit="docket">'),
        ("p { gap: 0; }", '<style data-kit="docket-preview">'),
        ("p { gap: 0; }", '<style data-kit="DOCKET">'),
        ("p { gap: 0; }", '<style type="text/plain" data-kit="docket">'),
        ("p { gap: 0; }", "<style title='data-kit=docket'>"),
        ("p {} --><style>", '<!-- <style data-kit="docket">'),
        ("p {}</style>'</script><style>", "<script>'<style data-kit=docket>"),
        ("p {}</style>'><style>", "<p title='<style data-kit=docket>"),
        ("p {}</style></iframe><style>", "<iframe><style data-kit=docket>"),
        ("p {}</style></textarea><style>", "<textarea/><style data-kit=docket>"),
        ("p {}</style></template><style>", "<template/><style data-kit=docket>"),
        (
            "p {}</style></template><style>",
            "<template><template></template><style data-kit=docket>",
        ),
    ],
)
def test_should_pass_a_matching_kit_block_and_any_other_style(
    tmp_path: Path, block_text: str, opening_tag: str
) -> None:
    exit_code, stdout_text, _stderr_text = run_policy(
        _repository_with_page(tmp_path, block_text, opening_tag)
    )
    assert exit_code == SUCCESS_EXIT_CODE
    assert CHECK_ID_DESIGN_KIT not in stdout_text


@pytest.mark.parametrize(
    "opening_tag",
    [
        '<style data-kit="docket">',
        "<style media=\"all\" data-kit='docket'>",
        "<style data-kit = docket>",
        '<STYLE DATA-KIT="docket">',
        '<style/data-kit="docket">',
        '<style title="a > b" data-kit="docket">',
        '<style data-kit="dock&#101;t">',
        '<style type="Text/CSS" data-kit="docket">',
        '<template><p></template><style data-kit="docket">',
    ],
)
def test_should_fail_an_edited_block_however_its_tag_is_written(
    tmp_path: Path, opening_tag: str
) -> None:
    exit_code, stdout_text, _stderr_text = run_policy(
        _repository_with_page(tmp_path, _KIT_TEXT.replace("#111", "#222"), opening_tag)
    )
    assert exit_code == FINDINGS_EXIT_CODE
    assert f"{CHECK_ID_DESIGN_KIT}: pages/board.html: defect: " in stdout_text


def test_should_fail_an_edited_block_shown_when_scripts_are_off(tmp_path: Path) -> None:
    exit_code, stdout_text, _stderr_text = run_policy(
        _repository_with_page(
            tmp_path,
            "p {}</style></noscript><style>",
            '<head><noscript><style data-kit="docket">',
        )
    )
    assert exit_code == FINDINGS_EXIT_CODE
    assert f"{CHECK_ID_DESIGN_KIT}: pages/board.html: defect: " in stdout_text


def test_should_check_a_page_with_an_uppercase_extension(tmp_path: Path) -> None:
    exit_code, stdout_text, _stderr_text = run_policy(
        _repository_with_page(tmp_path, "p {}", page_name="board.HTML")
    )
    assert exit_code == FINDINGS_EXIT_CODE
    assert f"{CHECK_ID_DESIGN_KIT}: pages/board.HTML:" in stdout_text


def test_should_fail_when_a_page_copies_a_kit_that_is_missing(tmp_path: Path) -> None:
    repository_root = _repository_with_page(tmp_path, "")
    (repository_root / DESIGN_KIT_RELATIVE_PATH).unlink()
    exit_code, stdout_text, stderr_text = run_policy(repository_root)
    assert exit_code != SUCCESS_EXIT_CODE
    assert CHECK_ID_DESIGN_KIT in stdout_text + stderr_text


def test_should_take_every_light_and_dark_plan_color_from_the_kit() -> None:
    all_kit_colors, all_plan_colors = (
        set(re.findall(r"var\(--light, .*?\) var\(--dark, .*?\)", each_path.read_text(encoding="utf-8")))
        for each_path in (
            _TEMPLATES_DIRECTORY / "artifact-page" / "kit.css",
            _TEMPLATES_DIRECTORY / "html-plan" / "house.css",
        )
    )
    assert all_plan_colors
    assert all_plan_colors <= all_kit_colors
