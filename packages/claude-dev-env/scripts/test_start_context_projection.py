"""Behavior tests for the start context projection check."""

from __future__ import annotations

from pathlib import Path

import pytest
import start_context_projection
from dev_env_scripts_constants.start_context_projection_constants import (
    START_CONTEXT_CHARACTER_CEILING,
)

PACKAGE_ROOT = Path(__file__).resolve().parent.parent


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _small_package(package_root: Path) -> None:
    _write(package_root / "AGENTS.md", "Every rule is always on.\n")
    _write(package_root / "rules" / "always.md", "# Always\nRead this.\n")
    _write(
        package_root / "rules" / "scoped.md",
        "---\npaths:\n  - '**/*.py'\n---\n" + "x" * 500,
    )
    _write(
        package_root / ".agents" / "agents" / "dev-env-session.md",
        "---\nname: dev-env-session\ndescription: The prompt.\n---\nYou are the session.\n",
    )
    _write(
        package_root / ".agents" / "skills" / "listed" / "SKILL.md",
        "---\nname: listed\ndescription: >-\n  Shown in the\n  listing.\n---\nBody\n",
    )
    _write(
        package_root / ".agents" / "skills" / "hidden" / "SKILL.md",
        "---\nname: hidden\ndescription: Only by slash command.\ndisable-model-invocation: true\n---\n"
        + "y" * 500,
    )


def test_shipped_package_should_stay_under_the_ceiling(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = start_context_projection.main(
        ["--check", "--package-root", str(PACKAGE_ROOT)]
    )
    assert exit_code == 0, capsys.readouterr().out


def test_projection_should_count_only_text_every_session_loads(tmp_path: Path) -> None:
    _small_package(tmp_path)
    all_blocks = start_context_projection.projection_by_block(tmp_path)
    assert all_blocks == {
        "system prompt": len("You are the session."),
        "always-loaded instruction files": len("Every rule is always on.\n")
        + len("# Always\nRead this.\n"),
        "skill listing lines": len("- listed: Shown in the listing."),
        "agent listing lines": len("- dev-env-session: The prompt."),
    }


def test_an_always_loaded_rule_over_the_ceiling_should_fail_the_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _small_package(tmp_path)
    assert (
        start_context_projection.main(["--check", "--package-root", str(tmp_path)]) == 0
    )
    _write(
        tmp_path / "rules" / "oversized.md", "z" * (START_CONTEXT_CHARACTER_CEILING + 1)
    )
    capsys.readouterr()
    assert (
        start_context_projection.main(["--check", "--package-root", str(tmp_path)]) == 1
    )
    assert "over the ceiling" in capsys.readouterr().out


def test_moving_the_rule_behind_paths_should_clear_the_check(tmp_path: Path) -> None:
    _small_package(tmp_path)
    oversized_text = "z" * (START_CONTEXT_CHARACTER_CEILING + 1)
    _write(
        tmp_path / "rules" / "oversized.md",
        "---\npaths:\n  - '**/*.md'\n---\n" + oversized_text,
    )
    assert (
        start_context_projection.main(["--check", "--package-root", str(tmp_path)]) == 0
    )


def test_a_spaced_closing_fence_and_a_byte_order_mark_still_read_as_frontmatter(tmp_path: Path) -> None:
    _small_package(tmp_path)
    _write(
        tmp_path / "rules" / "scoped.md",
        "\ufeff---\npaths:\n  - '**/*.py'\n--- \n" + "x" * 500,
    )
    all_blocks = start_context_projection.projection_by_block(tmp_path)
    assert all_blocks["always-loaded instruction files"] == len("Every rule is always on.\n") + len(
        "# Always\nRead this.\n"
    )


def test_a_rule_in_a_subfolder_should_count_toward_the_check(tmp_path: Path) -> None:
    _small_package(tmp_path)
    _write(
        tmp_path / "rules" / "nested" / "oversized.md",
        "z" * (START_CONTEXT_CHARACTER_CEILING + 1),
    )
    assert (
        start_context_projection.main(["--check", "--package-root", str(tmp_path)]) == 1
    )


def test_a_missing_session_agent_should_fail_the_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _small_package(tmp_path)
    (tmp_path / ".agents" / "agents" / "dev-env-session.md").unlink()
    assert (
        start_context_projection.main(["--check", "--package-root", str(tmp_path)]) == 1
    )
    assert "is missing" in capsys.readouterr().out
