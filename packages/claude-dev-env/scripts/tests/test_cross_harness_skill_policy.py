"""Proof tests for cross-harness skill policy enforcement."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_SCRIPTS_DIRECTORY = Path(__file__).resolve().parents[1]
_TESTS_DIRECTORY = Path(__file__).resolve().parent
_REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
if str(_SCRIPTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIRECTORY))
if str(_TESTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIRECTORY))

from repository_checks.config.constants import (
    CHECK_ID_CROSS_HARNESS_SKILL_POLICY,
    FINDINGS_EXIT_CODE,
    SUCCESS_EXIT_CODE,
)
from repository_checks.cross_harness_skill_policy import (
    collect_cross_harness_skill_policy_findings,
)
from repository_checks.tracked_tree import tracked_relative_paths
from repository_policy_test_support import (
    commit_tracked_files,
    initialize_repository,
    run_policy,
    write_text,
)

_NAMED_ONLY_SKILL = "---\nname: visual-plan\ndisable-model-invocation: true\n---\n"
_MODEL_INVOCABLE_SKILL = "---\nname: helper\n---\n"
_EXACT_CODEX_POLICY = "policy:\n  allow_implicit_invocation: false\n"


def _run_fixture(tmp_path: Path, all_files: dict[str, str]) -> tuple[int, str]:
    repository_root = tmp_path / "repo"
    initialize_repository(repository_root)
    for each_relative_path, each_content in all_files.items():
        write_text(repository_root / each_relative_path, each_content)
    commit_tracked_files(repository_root)
    exit_code, stdout_text, _stderr_text = run_policy(repository_root)
    return exit_code, stdout_text


def test_should_pass_on_current_repository_tree() -> None:
    all_tracked_paths = tracked_relative_paths(_REPOSITORY_ROOT)
    assert (
        collect_cross_harness_skill_policy_findings(_REPOSITORY_ROOT, all_tracked_paths)
        == []
    )


def test_should_fail_when_named_only_plugin_skill_lacks_codex_policy(
    tmp_path: Path,
) -> None:
    exit_code, stdout_text = _run_fixture(
        tmp_path,
        {"packages/visual-plan/skills/visual-plan/SKILL.md": _NAMED_ONLY_SKILL},
    )
    assert exit_code == FINDINGS_EXIT_CODE
    assert (
        f"{CHECK_ID_CROSS_HARNESS_SKILL_POLICY}: "
        "packages/visual-plan/skills/visual-plan/agents/openai.yaml:"
    ) in stdout_text
    assert "allow_implicit_invocation: false" in stdout_text


def test_should_fail_when_codex_policy_content_is_not_exact(tmp_path: Path) -> None:
    skill_dir = "packages/claude-dev-env/.agents/skills/demo"
    exit_code, stdout_text = _run_fixture(
        tmp_path,
        {
            f"{skill_dir}/SKILL.md": _NAMED_ONLY_SKILL,
            f"{skill_dir}/agents/openai.yaml": "policy:\n  allow_implicit_invocation: false\nextra: value\n",
        },
    )
    assert exit_code == FINDINGS_EXIT_CODE
    assert f"{skill_dir}/agents/openai.yaml:" in stdout_text


def test_should_fail_on_reverse_drift_without_disable_model_invocation(
    tmp_path: Path,
) -> None:
    skill_dir = "packages/claude-dev-env/.agents/skills/demo"
    exit_code, stdout_text = _run_fixture(
        tmp_path,
        {
            f"{skill_dir}/SKILL.md": _MODEL_INVOCABLE_SKILL,
            f"{skill_dir}/agents/openai.yaml": _EXACT_CODEX_POLICY,
        },
    )
    assert exit_code == FINDINGS_EXIT_CODE
    assert f"{skill_dir}/SKILL.md:" in stdout_text
    assert "disable-model-invocation: true" in stdout_text


def test_should_fail_when_production_script_links_into_antigravity_skills(
    tmp_path: Path,
) -> None:
    target = "packages/claude-dev-env/bin/rogue-linker.mjs"
    exit_code, stdout_text = _run_fixture(
        tmp_path,
        {
            target: (
                "symlinkSync(\n"
                "  '/src/skill',\n"
                "  join(process.env.HOME, '.gemini', 'config', 'skills', 'demo'),\n"
                ");\n"
            )
        },
    )
    assert exit_code == FINDINGS_EXIT_CODE
    assert f"{target}:" in stdout_text
    assert "skill-invocation-policy.mjs" in stdout_text


def test_should_fail_when_production_script_writes_skills_json_directly(
    tmp_path: Path,
) -> None:
    target = "packages/claude-dev-env/scripts/rogue_writer.py"
    exit_code, stdout_text = _run_fixture(
        tmp_path,
        {
            target: (
                "manifest = Path.home() / '.gemini' / 'config' / 'skills.json'\n"
                "manifest.write_text('{}', encoding='utf-8')\n"
            )
        },
    )
    assert exit_code == FINDINGS_EXIT_CODE
    assert f"{target}:" in stdout_text
    assert "skill-invocation-policy.mjs" in stdout_text


def test_should_allow_owner_module_tests_and_policy_helpers(tmp_path: Path) -> None:
    exit_code, stdout_text = _run_fixture(
        tmp_path,
        {
            "packages/claude-dev-env/bin/skill-invocation-policy.mjs": (
                "symlinkSync(src, join(home, '.gemini', 'config', 'skills', name));\n"
                "writeFileSync(join(cfg, 'skills.json'), '{}');\n"
            ),
            "packages/claude-dev-env/bin/install.mjs": (
                "writeAntigravitySkillsManifest({\n"
                "  antigravityConfigDirectory: cfg,\n"
                "  skillsLookupDirectory: lookup,\n"
                "  includeOnlySkillNames: ['target-sweep'],\n"
                "});\n"
            ),
            "packages/claude-dev-env/bin/demo.test.mjs": (
                "writeFileSync(join(home, '.gemini', 'config', 'skills.json'), '{}');\n"
            ),
            "packages/claude-dev-env/.agents/skills-archived/old/SKILL.md": _NAMED_ONLY_SKILL,
            "packages/claude-dev-env/bin/comment_only.mjs": (
                "// Do not call writeFileSync on ~/.gemini/config/skills.json directly\n"
            ),
        },
    )
    assert exit_code == SUCCESS_EXIT_CODE
    assert stdout_text == ""


def test_should_fail_on_promise_symlink_and_copy_item_targeting_antigravity(
    tmp_path: Path,
) -> None:
    js_target = "packages/claude-dev-env/bin/rogue_async.mjs"
    ps_target = "packages/claude-dev-env/scripts/rogue_copy.ps1"
    exit_code, stdout_text = _run_fixture(
        tmp_path,
        {
            js_target: "await fs.promises.symlink(src, join(home, '.gemini', 'config', 'skills', 'x'));\n",
            ps_target: "Copy-Item $src (Join-Path $HOME '.gemini/config/skills/x')\n",
        },
    )
    assert exit_code == FINDINGS_EXIT_CODE
    assert f"{js_target}:" in stdout_text
    assert f"{ps_target}:" in stdout_text


@pytest.mark.parametrize(
    ("source_text", "is_reported"),
    [
        ("ANTIGRAVITY_SKILLS_DIRECTORY.write_text('x')\n", True),
        (
            "target = home / '.gemini/config/skills'\n"
            + "pass\n" * 4
            + "target.write_text('x')\n",
            True,
        ),
        (
            "target = home / '.gemini/config/skills'\n"
            + "pass\n" * 5
            + "target.write_text('x')\n",
            False,
        ),
        ("target = home / '.gemini/config/skills'\n", False),
        ("notes = home / '.gemini/config/notes'\nnotes.write_text('x')\n", False),
    ],
    ids=["upper-case-name", "same-window", "past-the-window", "no-write", "no-target"],
)
def test_should_report_only_a_target_and_a_write_within_one_window(
    tmp_path: Path, source_text: str, is_reported: bool
) -> None:
    target = "packages/claude-dev-env/scripts/window_case.py"
    exit_code, stdout_text = _run_fixture(tmp_path, {target: source_text})
    assert (exit_code == FINDINGS_EXIT_CODE) is is_reported
    assert (f"{target}:" in stdout_text) is is_reported
