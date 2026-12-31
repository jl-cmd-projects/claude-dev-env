"""Behavior tests for committed package inventories."""

from __future__ import annotations

import mmap
import os
import sys
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import pytest

_TESTS_DIRECTORY = Path(__file__).resolve().parent
if str(_TESTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIRECTORY))

from repository_checks.config.constants import (
    CHECK_ID_PACKAGE_INVENTORY,
    FAILED_CHECK_EXIT_CODE,
    PACKAGE_INVENTORY_DETECTION_MODULE_NAME,
    SUCCESS_EXIT_CODE,
)
from repository_checks.hook_modules import load_hooks_module
from repository_policy_test_support import (
    commit_tracked_files,
    initialize_repository,
    patch_unreadable_named_file,
    run_git,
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


def test_should_reduce_repeated_inventory_parsing_within_each_policy_scan_e2e(
    tmp_path: Path,
) -> None:
    initialize_repository(tmp_path)
    scripts = tmp_path / "scripts"
    filenames = [f"entry{number:02}.py" for number in range(32)]
    for each_filename in filenames:
        write_text(scripts / each_filename, "")
    readme = " ".join(f"`{name}`" for name in filenames[:15])
    skill = " ".join(f"`scripts/{name}`" for name in filenames[15:-1])
    write_text(scripts / "README.md", readme)
    write_text(tmp_path / "SKILL.md", skill)
    run_git(tmp_path, ("add", "-A"))

    detection = load_hooks_module(PACKAGE_INVENTORY_DETECTION_MODULE_NAME)
    uncached_characters = len(filenames) * (len(readme) + len(skill))
    for _ in range(2):
        with patch.object(
            detection,
            "inventory_named_basenames",
            wraps=detection.inventory_named_basenames,
        ) as parser:
            assert run_policy(tmp_path) == (
                SUCCESS_EXIT_CODE,
                "advisory: package-inventory: scripts/entry31.py: production file is absent from package inventory\n",
                "",
            )
        parsed_characters = sum(len(each.args[0]) for each in parser.call_args_list)
        assert 0 < parsed_characters * 10 <= uncached_characters


def test_should_reuse_four_alternating_inventory_layouts_e2e(tmp_path: Path) -> None:
    initialize_repository(tmp_path)
    expected_warnings: list[str] = []
    for number in range(40):
        package = tmp_path / f"package{number:02}"
        schema = f"schema{number % 4}.json"
        write_text(package / "worker.py", "")
        write_text(package / "data.csv", "")
        write_text(package / schema, "{}")
        write_text(package / "README.md", f"`data.csv` `{schema}`")
        expected_warnings.append(
            f"advisory: package-inventory: {package.name}/worker.py: "
            "production file is absent from package inventory\n"
        )
    run_git(tmp_path, ("add", "-A"))

    detection = load_hooks_module(PACKAGE_INVENTORY_DETECTION_MODULE_NAME)
    with patch.object(
        detection,
        "inventory_named_basenames",
        wraps=detection.inventory_named_basenames,
    ) as parser:
        assert run_policy(tmp_path) == (
            SUCCESS_EXIT_CODE,
            "".join(expected_warnings),
            "",
        )
    assert parser.call_count == 4


def test_should_look_up_the_siblings_of_an_unchanged_directory_once_e2e(
    tmp_path: Path,
) -> None:
    initialize_repository(tmp_path)
    scripts = tmp_path / "scripts"
    all_unlisted = [f"unlisted{number:02}.py" for number in range(12)]
    for each_filename in ("alpha.py", "beta.py", *all_unlisted):
        write_text(scripts / each_filename, "")
    write_text(scripts / "README.md", "`alpha.py` `beta.py`\n")
    run_git(tmp_path, ("add", "-A"))

    detection = load_hooks_module(PACKAGE_INVENTORY_DETECTION_MODULE_NAME)
    with patch.object(
        detection,
        "sibling_named_basenames",
        wraps=detection.sibling_named_basenames,
    ) as lookup:
        assert run_policy(tmp_path) == (
            SUCCESS_EXIT_CODE,
            "".join(
                f"advisory: package-inventory: scripts/{each_filename}: "
                "production file is absent from package inventory\n"
                for each_filename in all_unlisted
            ),
            "",
        )
    assert lookup.call_count == 1


def _track_scripts(root: Path) -> Path:
    initialize_repository(root)
    scripts = root / "scripts"
    for each_filename in ("alpha.py", "beta.py", "gamma.py"):
        write_text(scripts / each_filename, "")
    run_git(root, ("add", "-A"))
    return scripts


def _edit_before_gamma(
    monkeypatch: pytest.MonkeyPatch, edit: Callable[[], None]
) -> None:
    detection = load_hooks_module(PACKAGE_INVENTORY_DETECTION_MODULE_NAME)
    is_production = detection.is_inventoried_production_file

    def check_path(file_path: str) -> bool:
        is_eligible = is_production(file_path)
        if is_eligible and Path(file_path).name == "gamma.py":
            edit()
        return is_eligible

    monkeypatch.setattr(detection, "is_inventoried_production_file", check_path)


_LISTED = b"`alpha.py` `beta.py` `gamma.py`"
_OMITTED = b"`alpha.py` `beta.py` `omega.py`"
_ERROR = (FAILED_CHECK_EXIT_CODE, "error: rule failed: package-inventory\n", "")
_GAMMA_WARNING = (
    SUCCESS_EXIT_CODE,
    "advisory: package-inventory: scripts/gamma.py: production file is absent from package inventory\n",
    "",
)


def test_should_recheck_inventory_edits_between_policy_scans_e2e(
    tmp_path: Path,
) -> None:
    inventory = _track_scripts(tmp_path) / "README.md"
    inventory.write_bytes(_OMITTED)
    assert run_policy(tmp_path) == _GAMMA_WARNING
    write_text(inventory, "`alpha.py` `gamma.py`\n")
    assert run_policy(tmp_path) == (
        SUCCESS_EXIT_CODE,
        "advisory: package-inventory: scripts/beta.py: production file is absent from package inventory\n",
        "",
    )


@pytest.mark.parametrize(
    ("document", "before", "after", "expected"),
    [
        ("scripts/README.md", _LISTED, b"\xff", _ERROR),
        ("SKILL.md", _LISTED, b" " * 200_000 + b"\xff", _ERROR),
        ("scripts/README.md", _LISTED, _OMITTED, _GAMMA_WARNING),
        ("SKILL.md", _OMITTED, _LISTED, (SUCCESS_EXIT_CODE, "", "")),
    ],
    ids=["unreadable", "oversized-skill", "removed", "added-to-skill"],
)
def test_should_recheck_edited_inventories_with_restored_mtime_e2e(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    document: str,
    before: bytes,
    after: bytes,
    expected: tuple[int, str, str],
) -> None:
    _track_scripts(tmp_path)
    inventory = tmp_path / document
    inventory.write_bytes(before)

    def rewrite() -> None:
        previous = inventory.stat()
        inventory.write_bytes(after)
        os.utime(inventory, ns=(previous.st_atime_ns, previous.st_mtime_ns))

    _edit_before_gamma(monkeypatch, rewrite)
    assert run_policy(tmp_path) == expected


def test_should_fail_on_a_mapped_edit_that_breaks_utf8_e2e(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inventory = _track_scripts(tmp_path) / "README.md"
    inventory.write_bytes(_LISTED)
    with inventory.open("r+b") as document, mmap.mmap(document.fileno(), 0) as mapped:

        def corrupt() -> None:
            mapped[-1:] = b"\xff"
            mapped.flush()

        _edit_before_gamma(monkeypatch, corrupt)
        assert run_policy(tmp_path) == _ERROR


def test_should_fail_when_a_readable_inventory_loses_access_e2e(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _track_scripts(tmp_path)
    (tmp_path / "SKILL.md").write_bytes(_LISTED)
    _edit_before_gamma(
        monkeypatch,
        lambda: patch_unreadable_named_file(monkeypatch, "SKILL.md", "denied"),
    )
    assert run_policy(tmp_path) == _ERROR


def test_should_recount_named_siblings_after_an_untracked_file_disappears_e2e(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scripts = _track_scripts(tmp_path)
    untracked = scripts / "helper.py"
    write_text(untracked, "")
    write_text(scripts / "README.md", "`alpha.py` `helper.py`\n")

    _edit_before_gamma(monkeypatch, untracked.unlink)
    assert run_policy(tmp_path) == (
        SUCCESS_EXIT_CODE,
        "advisory: package-inventory: scripts/beta.py: production file is absent from package inventory\n",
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
    run_git(repository_root, ("add", "-A"))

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
