"""End-to-end test of the mod screen proof check through the policy command."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_TESTS_DIRECTORY = Path(__file__).resolve().parent
if str(_TESTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIRECTORY))

from repository_policy_test_support import (
    commit_tracked_files,
    run_policy,
    seed_clean_repository,
    write_text,
)

_MOD_FILES = {
    "packages/strip/hooks/hooks.json": '{ "modules": ["./register.tsx"] }',
    "packages/strip/hooks/register.tsx": "on('ui.render', { component: 'AbovePrompt' }, draw)",
    "packages/strip/hooks/pictures.ts": "export const icon = '<svg><circle/></svg>'",
    "packages/strip/hooks/places.ts": "export const TESTS = /playwright|pytest/",
    "packages/strip/e2e/desktop-app.json": "[]",
    "packages/strip/e2e/session.mjs": "import { spawn } from 'node:child_process'",
}
_OWN_PICTURE = "draws its own picture of a mod"
_STAND_IN = "answers in place of the thing under test"
_NO_APP_RUN = "has no e2e/desktop-app.json"


def _policy_output(tmp_path: Path, all_files: dict[str, str]) -> tuple[int, str]:
    repository_root = seed_clean_repository(tmp_path / "repo")
    for each_path, each_text in all_files.items():
        write_text(repository_root / each_path, each_text)
    commit_tracked_files(repository_root)
    exit_code, stdout_text, _stderr_text = run_policy(repository_root)
    return exit_code, stdout_text


def test_should_pass_a_mod_whose_look_the_app_proves(tmp_path: Path) -> None:
    assert _policy_output(tmp_path, _MOD_FILES) == (0, "")


@pytest.mark.parametrize(
    ("relative_path", "file_text", "expected_message"),
    [
        (
            "packages/strip/e2e/render.mjs",
            "const htmlOf = node => `<span style=\"${style}\">${inside}</span>`",
            _OWN_PICTURE,
        ),
        (
            "packages/strip/e2e/shots.mjs",
            "const { chromium } = await import('playwright')",
            _OWN_PICTURE,
        ),
        (
            "packages/strip/hooks/register.e2e.test.tsx",
            "expect(`<div>${row}</div>`).toBe(picture)",
            _OWN_PICTURE,
        ),
        (
            "packages/strip/e2e/api.mjs",
            "const server = http.createServer(answer)",
            _STAND_IN,
        ),
        (
            "packages/strip/e2e/plan.mjs",
            "const RESULTS = { 'tools/list': () => ({ tools: [] }) }",
            _STAND_IN,
        ),
        (
            ".agents/skills/verify/scripts/second-api.mjs",
            "createServer(answer)",
            _STAND_IN,
        ),
    ],
)
def test_should_refuse_a_drawing_helper_or_a_new_stand_in(
    tmp_path: Path, relative_path: str, file_text: str, expected_message: str
) -> None:
    exit_code, stdout_text = _policy_output(
        tmp_path, {**_MOD_FILES, relative_path: file_text}
    )
    assert exit_code == 1
    assert stdout_text.startswith(
        f"mod-screen-proof: {relative_path}: {expected_message}"
    )
    assert "verify-desktop-app.mjs run --mod" in stdout_text


def test_should_refuse_a_drawing_mod_that_the_app_never_runs(tmp_path: Path) -> None:
    all_files = dict(_MOD_FILES)
    del all_files["packages/strip/e2e/desktop-app.json"]
    exit_code, stdout_text = _policy_output(tmp_path, all_files)
    assert exit_code == 1
    assert stdout_text.startswith("mod-screen-proof: packages/strip: ")
    assert _NO_APP_RUN in stdout_text


def test_should_leave_a_package_that_is_no_mod_alone(tmp_path: Path) -> None:
    assert _policy_output(
        tmp_path, {"packages/page/tests/page.test.js": "html('<div>a</div>')"}
    ) == (0, "")
