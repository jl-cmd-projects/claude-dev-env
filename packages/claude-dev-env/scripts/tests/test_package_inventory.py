"""Behavior tests for committed package inventories."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

_TESTS_DIRECTORY = Path(__file__).resolve().parent
if str(_TESTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIRECTORY))

from repository_checks.config.constants import (
    CHECK_ID_PACKAGE_INVENTORY,
    FAILED_CHECK_EXIT_CODE,
    SUCCESS_EXIT_CODE,
)
from repository_policy_test_support import (
    commit_tracked_files,
    initialize_repository,
    patch_unreadable_named_file,
    run_policy,
    write_text,
)

_SKILL_INVENTORY_MARKDOWN = (
    "# Skill\n\n"
    "| File | Role |\n"
    "|---|---|\n"
    "| `listed_alpha.py` | Alpha helper |\n"
    "| `listed_beta.py` | Beta helper |\n"
)


def test_should_report_a_stale_package_inventory_without_failing(
    tmp_path: Path,
) -> None:
    repository_root = tmp_path / "repo"
    initialize_repository(repository_root)
    package_directory = repository_root / "pipeline"
    _write_package_inventory(package_directory)
    commit_tracked_files(repository_root)
    exit_code, stdout_text, _stderr_text = run_policy(repository_root)
    assert exit_code == SUCCESS_EXIT_CODE
    assert CHECK_ID_PACKAGE_INVENTORY in stdout_text
    assert "pipeline/check_dialer_seam_cli.py" in stdout_text


def test_should_reuse_inventory_reads_only_within_one_policy_scan_e2e(
    tmp_path: Path,
) -> None:
    repository_root = tmp_path / "repo"
    initialize_repository(repository_root)
    package_directory = repository_root / "pipeline"
    for each_filename in ("alpha.py", "beta.py", "gamma.py"):
        write_text(package_directory / each_filename, "")
    commit_tracked_files(repository_root)

    inventory_path = package_directory / "README.md"
    write_text(inventory_path, "`alpha.py` `beta.py` `missing.py`\n")
    with (
        patch.object(
            Path, "read_text", autospec=True, side_effect=Path.read_text
        ) as reads,
        patch.object(
            Path, "is_file", autospec=True, side_effect=Path.is_file
        ) as probes,
    ):
        exit_code, stdout_text, _ = run_policy(repository_root)

    assert exit_code == SUCCESS_EXIT_CODE
    assert stdout_text.splitlines() == [
        "advisory: package-inventory: pipeline/gamma.py: production file is absent from package inventory"
    ]
    read_count = sum(each.args[0] == inventory_path for each in reads.call_args_list)
    missing_path = package_directory / "missing.py"
    probe_count = sum(each.args[0] == missing_path for each in probes.call_args_list)
    assert (read_count, probe_count) == (2, 1)

    write_text(inventory_path, "`alpha.py` `gamma.py`\n")
    assert run_policy(repository_root) == (
        SUCCESS_EXIT_CODE,
        "advisory: package-inventory: pipeline/beta.py: production file is absent from package inventory\n",
        "",
    )


def test_should_check_distinct_directories_with_equal_windows_paths_e2e(
    tmp_path: Path,
) -> None:
    repository_root = tmp_path / "repo"
    initialize_repository(repository_root)
    pipeline = repository_root / "pipeline"
    first, second = (
        ("k", "\N{KELVIN SIGN}") if sys.platform == "win32" else ("First", "Second")
    )
    for each_directory in (first, second):
        for each_filename in ("alpha.py", "beta.py", "gamma.py"):
            write_text(pipeline / each_directory / each_filename, "")
    commit_tracked_files(repository_root)

    write_text(pipeline / first / "README.md", "`alpha.py` `beta.py`\n")
    second_inventory = pipeline / second / "README.md"
    write_text(second_inventory, "`alpha.py` `gamma.py`\n")
    assert run_policy(repository_root) == (
        SUCCESS_EXIT_CODE,
        (
            f"advisory: package-inventory: pipeline/{first}/gamma.py: production file is absent from package inventory\n"
            f"advisory: package-inventory: pipeline/{second}/beta.py: production file is absent from package inventory\n"
        ),
        "",
    )

    second_inventory.write_bytes(b"\xff")
    assert run_policy(repository_root) == (
        FAILED_CHECK_EXIT_CODE,
        "error: rule failed: package-inventory\n",
        "",
    )


def test_should_check_active_skills_and_exclude_archived_skills(tmp_path: Path) -> None:
    repository_root = tmp_path / "repo"
    initialize_repository(repository_root)
    _seed_skill_package(repository_root / ".agents" / "skills" / "live-skill")
    _seed_skill_package(repository_root / ".agents" / "skills-archived" / "old-skill")
    commit_tracked_files(repository_root)
    exit_code, stdout_text, _stderr_text = run_policy(repository_root)
    assert exit_code == SUCCESS_EXIT_CODE
    assert CHECK_ID_PACKAGE_INVENTORY in stdout_text
    assert ".agents/skills/live-skill/scripts/unlisted_gamma.py" in stdout_text
    assert (
        ".agents/skills-archived/old-skill/scripts/unlisted_gamma.py" not in stdout_text
    )


def test_should_fail_closed_when_a_package_inventory_document_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repository_root = tmp_path / "repo"
    initialize_repository(repository_root)
    _write_package_inventory(repository_root / "pipeline")
    commit_tracked_files(repository_root)
    patch_unreadable_named_file(monkeypatch, "README.md", "inventory unreadable")
    exit_code, stdout_text, _stderr_text = run_policy(repository_root)
    assert exit_code == FAILED_CHECK_EXIT_CODE
    assert CHECK_ID_PACKAGE_INVENTORY in stdout_text
    assert "error: rule failed:" in stdout_text


def _write_package_inventory(package_directory: Path) -> None:
    write_text(
        package_directory / "README.md",
        "# Pipeline\n\n"
        "| Path | Role |\n"
        "|---|---|\n"
        "| `dialer_compose.py` | Composes a dialer strip. |\n"
        "| `compose_dialer_cli.py` | CLI for the dialer strip. |\n",
    )
    write_text(package_directory / "dialer_compose.py", "x = 1\n")
    write_text(package_directory / "compose_dialer_cli.py", "x = 1\n")
    write_text(package_directory / "check_dialer_seam_cli.py", "x = 1\n")


def _seed_skill_package(skill_root: Path) -> None:
    write_text(skill_root / "SKILL.md", _SKILL_INVENTORY_MARKDOWN)
    scripts_directory = skill_root / "scripts"
    write_text(scripts_directory / "listed_alpha.py", "x = 1\n")
    write_text(scripts_directory / "listed_beta.py", "x = 1\n")
    write_text(scripts_directory / "unlisted_gamma.py", "x = 1\n")
