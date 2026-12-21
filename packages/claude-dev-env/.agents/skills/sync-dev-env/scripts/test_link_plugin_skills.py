import json
import sys
from pathlib import Path

import pytest

scripts_directory = str(Path(__file__).resolve().parent)
if scripts_directory not in sys.path:
    sys.path.insert(0, scripts_directory)

import link_plugin_skills

PLUGIN_KEY = "kit@market"


def install_plugin(
    claude_home: Path, version: str, all_skill_names: tuple[str, ...]
) -> Path:
    install_path = claude_home / "plugins" / "cache" / "market" / "kit" / version
    for each_name in all_skill_names:
        skill_directory = install_path / "skills" / each_name
        skill_directory.mkdir(parents=True)
        (skill_directory / "SKILL.md").write_text("---\nname: x\n---\n")
    record = {
        "installPath": str(install_path),
        "version": version,
        "lastUpdated": version,
    }
    (claude_home / "plugins" / "installed_plugins.json").write_text(
        json.dumps({"version": 2, "plugins": {PLUGIN_KEY: [record]}})
    )
    return install_path


def enable_plugin(claude_home: Path, is_enabled: bool) -> None:
    (claude_home / "settings.json").write_text(
        json.dumps({"enabledPlugins": {PLUGIN_KEY: is_enabled}})
    )


@pytest.fixture
def claude_home(tmp_path: Path) -> Path:
    home = tmp_path / ".claude"
    (home / "plugins").mkdir(parents=True)
    (home / "skills").mkdir(parents=True)
    enable_plugin(home, True)
    return home


@pytest.fixture
def agents_home(tmp_path: Path) -> Path:
    home = tmp_path / ".agents"
    (home / "skills").mkdir(parents=True)
    return home


def run_sync(
    claude_home: Path, agents_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "link_plugin_skills.py",
            "--claude-home",
            str(claude_home),
            "--agents-home",
            str(agents_home),
        ],
    )
    link_plugin_skills.main()


def test_should_link_each_plugin_skill_into_the_agents_skills_folder(
    claude_home: Path, agents_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_path = install_plugin(claude_home, "1.0.0", ("tdd", "how"))

    run_sync(claude_home, agents_home, monkeypatch)

    assert (agents_home / "skills" / "tdd").resolve() == install_path / "skills" / "tdd"
    assert (agents_home / "skills" / "how" / "SKILL.md").is_file()


def test_should_not_link_plugin_skills_into_the_claude_skills_folder(
    claude_home: Path, agents_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_plugin(claude_home, "1.0.0", ("tdd", "how"))

    run_sync(claude_home, agents_home, monkeypatch)

    assert list((claude_home / "skills").iterdir()) == []


def test_should_remove_owned_plugin_links_from_the_claude_skills_folder(
    claude_home: Path,
    agents_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    install_path = install_plugin(claude_home, "1.0.0", ("tdd",))
    (claude_home / "skills" / "tdd").symlink_to(
        install_path / "skills" / "tdd", target_is_directory=True
    )

    run_sync(claude_home, agents_home, monkeypatch)

    assert not (claude_home / "skills" / "tdd").is_symlink()
    assert (agents_home / "skills" / "tdd").resolve() == install_path / "skills" / "tdd"
    assert "removed tdd from the Claude skills directory" in capsys.readouterr().out


def test_should_keep_a_user_link_in_the_claude_skills_folder(
    claude_home: Path,
    agents_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    install_plugin(claude_home, "1.0.0", ("tdd",))
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    user_link = claude_home / "skills" / "mine"
    user_link.symlink_to(elsewhere, target_is_directory=True)

    run_sync(claude_home, agents_home, monkeypatch)

    assert user_link.resolve() == elsewhere


def test_should_leave_a_user_skill_of_the_same_name_untouched(
    claude_home: Path,
    agents_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    install_plugin(claude_home, "1.0.0", ("tdd",))
    own_skill = agents_home / "skills" / "tdd"
    own_skill.mkdir()
    (own_skill / "SKILL.md").write_text("mine")

    run_sync(claude_home, agents_home, monkeypatch)

    assert not own_skill.is_symlink()
    assert (own_skill / "SKILL.md").read_text() == "mine"
    assert "skipped tdd" in capsys.readouterr().out


def test_should_repoint_links_and_drop_vanished_skills_when_the_version_changes(
    claude_home: Path, agents_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_plugin(claude_home, "1.0.0", ("tdd", "old"))
    run_sync(claude_home, agents_home, monkeypatch)
    new_install_path = install_plugin(claude_home, "2.0.0", ("tdd",))

    run_sync(claude_home, agents_home, monkeypatch)

    assert (
        agents_home / "skills" / "tdd"
    ).resolve() == new_install_path / "skills" / "tdd"
    assert not (agents_home / "skills" / "old").is_symlink()


def test_should_remove_owned_links_when_the_plugin_is_disabled(
    claude_home: Path, agents_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_plugin(claude_home, "1.0.0", ("tdd",))
    run_sync(claude_home, agents_home, monkeypatch)
    enable_plugin(claude_home, False)

    run_sync(claude_home, agents_home, monkeypatch)

    assert list((agents_home / "skills").iterdir()) == []


def test_should_keep_a_user_link_that_points_outside_the_plugin_cache(
    claude_home: Path,
    agents_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    install_plugin(claude_home, "1.0.0", ())
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    user_link = agents_home / "skills" / "mine"
    user_link.symlink_to(elsewhere, target_is_directory=True)

    run_sync(claude_home, agents_home, monkeypatch)

    assert user_link.resolve() == elsewhere


def test_should_change_nothing_on_a_second_run(
    claude_home: Path,
    agents_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    install_plugin(claude_home, "1.0.0", ("tdd", "how"))
    run_sync(claude_home, agents_home, monkeypatch)
    capsys.readouterr()

    run_sync(claude_home, agents_home, monkeypatch)

    assert (
        capsys.readouterr().out.strip()
        == "0 linked, 0 re-pointed, 0 removed, 0 skipped, 2 unchanged"
    )


def test_should_keep_links_when_the_claude_skills_folder_is_the_agents_folder(
    claude_home: Path,
    agents_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    install_path = install_plugin(claude_home, "1.0.0", ("tdd",))
    (claude_home / "skills").rmdir()
    (claude_home / "skills").symlink_to(
        agents_home / "skills", target_is_directory=True
    )
    run_sync(claude_home, agents_home, monkeypatch)
    capsys.readouterr()

    run_sync(claude_home, agents_home, monkeypatch)

    assert (agents_home / "skills" / "tdd").resolve() == install_path / "skills" / "tdd"
    assert (
        capsys.readouterr().out.strip()
        == "0 linked, 0 re-pointed, 0 removed, 0 skipped, 1 unchanged"
    )


def test_should_remove_owned_links_outside_the_wanted_names_and_count_them(
    claude_home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    install_path = install_plugin(claude_home, "1.0.0", ("tdd", "how"))
    skills_directory = tmp_path / "skills"
    skills_directory.mkdir()
    (skills_directory / "tdd").symlink_to(
        install_path / "skills" / "tdd", target_is_directory=True
    )
    (skills_directory / "how").symlink_to(
        install_path / "skills" / "how", target_is_directory=True
    )
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (skills_directory / "mine").symlink_to(elsewhere, target_is_directory=True)
    plugin_cache = (claude_home / "plugins" / "cache").resolve()

    removed_count = link_plugin_skills.remove_owned_links(
        skills_directory, plugin_cache, ("tdd",), "removed {name}"
    )

    assert removed_count == 1
    assert (skills_directory / "tdd").is_symlink()
    assert not (skills_directory / "how").is_symlink()
    assert (skills_directory / "mine").resolve() == elsewhere
    assert capsys.readouterr().out.strip() == "removed how"


def test_should_pair_a_named_profile_with_a_sibling_agents_folder() -> None:
    assert link_plugin_skills.default_agents_home(
        Path("/home/user/.claude-work")
    ) == Path("/home/user/.claude-work.agents")


def test_should_pair_the_default_claude_folder_with_the_home_agents_folder() -> None:
    assert link_plugin_skills.default_agents_home(Path("/home/user/.claude")) == Path(
        "/home/user/.agents"
    )


def test_should_pair_a_differently_cased_claude_folder_on_a_case_insensitive_platform(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(link_plugin_skills.os.path, "normcase", str.lower)

    assert link_plugin_skills.default_agents_home(Path("/home/user/.CLAUDE")) == Path(
        "/home/user/.agents"
    )


def test_should_link_into_the_sibling_agents_folder_when_the_claude_home_is_relative(
    claude_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_path = install_plugin(claude_home, "1.0.0", ("tdd",))
    monkeypatch.chdir(claude_home)
    monkeypatch.setattr(sys, "argv", ["link_plugin_skills.py", "--claude-home", "."])

    link_plugin_skills.main()

    assert (
        tmp_path / ".agents" / "skills" / "tdd"
    ).resolve() == install_path / "skills" / "tdd"


def test_should_handle_windows_extended_prefix_targets_returned_by_readlink(
    claude_home: Path,
    agents_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    install_path = install_plugin(claude_home, "1.0.0", ("tdd",))
    run_sync(claude_home, agents_home, monkeypatch)
    capsys.readouterr()

    original_readlink = link_plugin_skills.os.readlink

    def readlink_with_prefix(path: Path) -> str:
        raw = original_readlink(path)
        if raw.startswith("\\\\?\\"):
            return raw
        return f"\\\\?\\{raw}"

    with monkeypatch.context() as readlink_patch:
        readlink_patch.setattr(link_plugin_skills.os, "readlink", readlink_with_prefix)
        run_sync(claude_home, agents_home, readlink_patch)

    assert (agents_home / "skills" / "tdd").resolve() == install_path / "skills" / "tdd"
    assert (
        capsys.readouterr().out.strip()
        == "0 linked, 0 re-pointed, 0 removed, 0 skipped, 1 unchanged"
    )


def test_should_repoint_a_dangling_cross_profile_plugin_cache_symlink(
    claude_home: Path,
    agents_home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    install_path = install_plugin(claude_home, "2.0.0", ("tdd",))
    stale_target = (
        tmp_path
        / "other-profile"
        / ".claude"
        / "plugins"
        / "cache"
        / "market"
        / "kit"
        / "1.0.0"
        / "skills"
        / "tdd"
    )
    (agents_home / "skills" / "tdd").symlink_to(stale_target, target_is_directory=True)

    run_sync(claude_home, agents_home, monkeypatch)

    assert (agents_home / "skills" / "tdd").resolve() == install_path / "skills" / "tdd"
    sync_summary = capsys.readouterr().out
    assert "re-pointed tdd" in sync_summary
    assert "0 linked, 1 re-pointed, 0 removed, 0 skipped, 0 unchanged" in sync_summary


def test_should_skip_deleted_install_records_and_prefer_same_home_plugin_cache(
    claude_home: Path,
    agents_home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    local_install = claude_home / "plugins" / "cache" / "market" / "kit" / "1.0.0"
    (local_install / "skills" / "tdd").mkdir(parents=True)
    (local_install / "skills" / "tdd" / "SKILL.md").write_text("---\nname: tdd\n---\n")

    other_install = (
        tmp_path
        / "other-profile"
        / ".claude"
        / "plugins"
        / "cache"
        / "market"
        / "kit"
        / "2.0.0"
    )
    (other_install / "skills" / "tdd").mkdir(parents=True)
    (other_install / "skills" / "tdd" / "SKILL.md").write_text("---\nname: tdd\n---\n")

    missing_install = claude_home / "plugins" / "cache" / "market" / "kit" / "3.0.0"

    (claude_home / "plugins" / "installed_plugins.json").write_text(
        json.dumps(
            {
                "version": 2,
                "plugins": {
                    PLUGIN_KEY: [
                        {
                            "installPath": str(local_install),
                            "version": "1.0.0",
                            "lastUpdated": "2026-10-01T00:00:00Z",
                        },
                        {
                            "installPath": str(other_install),
                            "version": "2.0.0",
                            "lastUpdated": "2026-11-01T00:00:00Z",
                        },
                        {
                            "installPath": str(missing_install),
                            "version": "3.0.0",
                            "lastUpdated": "2026-12-01T00:00:00Z",
                        },
                    ]
                },
            }
        )
    )

    run_sync(claude_home, agents_home, monkeypatch)

    assert (
        agents_home / "skills" / "tdd"
    ).resolve() == local_install / "skills" / "tdd"


def test_should_fall_back_to_an_existing_cross_profile_install_when_home_has_none(
    claude_home: Path,
    agents_home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    other_install = (
        tmp_path
        / "other-profile"
        / ".claude"
        / "plugins"
        / "cache"
        / "market"
        / "kit"
        / "2.0.0"
    )
    (other_install / "skills" / "tdd").mkdir(parents=True)
    (other_install / "skills" / "tdd" / "SKILL.md").write_text("---\nname: tdd\n---\n")

    (claude_home / "plugins" / "installed_plugins.json").write_text(
        json.dumps(
            {
                "version": 2,
                "plugins": {
                    PLUGIN_KEY: [
                        {
                            "installPath": str(other_install),
                            "version": "2.0.0",
                            "lastUpdated": "2026-11-01T00:00:00Z",
                        }
                    ]
                },
            }
        )
    )

    run_sync(claude_home, agents_home, monkeypatch)

    skill_link = agents_home / "skills" / "tdd"
    assert skill_link.resolve() == other_install / "skills" / "tdd"

    (claude_home / "settings.json").write_text(
        json.dumps({"enabledPlugins": {PLUGIN_KEY: False}}), encoding="utf-8"
    )
    run_sync(claude_home, agents_home, monkeypatch)

    assert not skill_link.is_symlink()


def test_should_preserve_an_unmanaged_link_with_a_cache_shaped_target(
    claude_home: Path,
    agents_home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "backup" / "plugins" / "cache" / "market" / "kit" / "v1"
    target = target / "skills" / "mine"
    target.mkdir(parents=True)
    skill_link = agents_home / "skills" / "mine"
    skill_link.symlink_to(target, target_is_directory=True)

    run_sync(claude_home, agents_home, monkeypatch)

    assert skill_link.is_symlink()
    assert skill_link.resolve() == target


def test_should_preserve_a_dangling_backup_link_with_a_wanted_skill_name(
    claude_home: Path,
    agents_home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_plugin(claude_home, "1.0.0", ("tdd",))
    target = tmp_path / "backup" / "plugins" / "cache" / "market" / "kit" / "v1"
    target = target / "skills" / "tdd"
    skill_link = agents_home / "skills" / "tdd"
    skill_link.symlink_to(target, target_is_directory=True)

    run_sync(claude_home, agents_home, monkeypatch)

    assert skill_link.is_symlink()
    assert skill_link.resolve() == target


def test_should_canonicalize_aliased_profile_cache_paths(
    claude_home: Path,
    agents_home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_path = claude_home / "plugins" / "cache" / "market" / "kit" / "2.0.0"
    (install_path / "skills" / "tdd").mkdir(parents=True)
    (install_path / "skills" / "tdd" / "SKILL.md").write_text("---\nname: tdd\n---\n")

    alias_claude = tmp_path / "other-profile" / ".claude"
    alias_claude.mkdir(parents=True)
    (alias_claude / "plugins").symlink_to(
        claude_home / "plugins", target_is_directory=True
    )
    aliased_install = alias_claude / "plugins" / "cache" / "market" / "kit" / "2.0.0"

    (claude_home / "plugins" / "installed_plugins.json").write_text(
        json.dumps(
            {
                "version": 2,
                "plugins": {
                    PLUGIN_KEY: [
                        {
                            "installPath": str(aliased_install),
                            "version": "2.0.0",
                            "lastUpdated": "2026-12-02T00:00:00Z",
                        }
                    ]
                },
            }
        )
    )

    run_sync(claude_home, agents_home, monkeypatch)

    link_target = link_plugin_skills.read_link_target(agents_home / "skills" / "tdd")
    assert link_plugin_skills.normalize_path_for_compare(
        link_target
    ) == link_plugin_skills.normalize_path_for_compare(install_path / "skills" / "tdd")


def install_synced_plugin(
    claude_home: Path,
    account_folder: str,
    plugin_name: str,
    marketplace_name: str,
    updated_at: str,
    all_skill_names: tuple[str, ...],
) -> Path:
    account_directory = claude_home / "plugins" / "synced" / account_folder
    plugin_directory = account_directory / plugin_name
    for each_name in all_skill_names:
        skill_directory = plugin_directory / "skills" / each_name
        skill_directory.mkdir(parents=True, exist_ok=True)
        (skill_directory / "SKILL.md").write_text(f"---\nname: {each_name}\n---\n")
    manifest_path = account_directory / "manifest.json"
    existing = (
        json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest_path.is_file()
        else {"plugins": []}
    )
    existing["plugins"].append(
        {
            "name": plugin_name,
            "marketplaceName": marketplace_name,
            "updatedAt": updated_at,
        }
    )
    manifest_path.write_text(json.dumps(existing), encoding="utf-8")
    return plugin_directory


def test_should_link_account_synced_plugin_skills_and_pick_newest_account_copy(
    claude_home: Path, agents_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (claude_home / "settings.json").write_text(json.dumps({"enabledPlugins": {}}))
    install_synced_plugin(
        claude_home,
        "org_old",
        "pstack",
        "pstack-claude",
        "2026-12-09T20:00:00Z",
        ("poteto-mode",),
    )
    newer_plugin = install_synced_plugin(
        claude_home,
        "org_new",
        "pstack",
        "pstack-claude",
        "2026-12-14T00:58:26Z",
        ("poteto-mode",),
    )

    run_sync(claude_home, agents_home, monkeypatch)

    assert (agents_home / "skills" / "poteto-mode").resolve() == (
        newer_plugin / "skills" / "poteto-mode"
    ).resolve()
    assert list((claude_home / "skills").iterdir()) == []


def test_should_remove_account_synced_plugin_links_when_disabled_or_removed(
    claude_home: Path, agents_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (claude_home / "settings.json").write_text(json.dumps({"enabledPlugins": {}}))
    synced_plugin = install_synced_plugin(
        claude_home,
        "org_acct",
        "pstack",
        "pstack-claude",
        "2026-12-14T00:58:26Z",
        ("poteto-mode",),
    )

    run_sync(claude_home, agents_home, monkeypatch)
    assert (agents_home / "skills" / "poteto-mode").resolve() == (
        synced_plugin / "skills" / "poteto-mode"
    ).resolve()

    (claude_home / "settings.json").write_text(
        json.dumps({"enabledPlugins": {"pstack@pstack-claude": False}})
    )
    run_sync(claude_home, agents_home, monkeypatch)
    assert not (agents_home / "skills" / "poteto-mode").is_symlink()


def test_should_repoint_account_synced_link_when_newer_synced_copy_arrives(
    claude_home: Path, agents_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (claude_home / "settings.json").write_text(json.dumps({"enabledPlugins": {}}))
    older_plugin = install_synced_plugin(
        claude_home,
        "org_old",
        "pstack",
        "pstack-claude",
        "2026-12-09T20:00:00Z",
        ("poteto-mode",),
    )

    run_sync(claude_home, agents_home, monkeypatch)
    assert (agents_home / "skills" / "poteto-mode").resolve() == (
        older_plugin / "skills" / "poteto-mode"
    ).resolve()

    newer_plugin = install_synced_plugin(
        claude_home,
        "org_new",
        "pstack",
        "pstack-claude",
        "2026-12-14T00:58:26Z",
        ("poteto-mode",),
    )
    run_sync(claude_home, agents_home, monkeypatch)
    assert (agents_home / "skills" / "poteto-mode").resolve() == (
        newer_plugin / "skills" / "poteto-mode"
    ).resolve()


def test_should_prefer_generation_suffixed_synced_folder_and_skip_malformed_manifests(
    claude_home: Path, agents_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (claude_home / "settings.json").write_text(json.dumps({"enabledPlugins": {}}))
    broken_list_dir = claude_home / "plugins" / "synced" / "org_list"
    broken_list_dir.mkdir(parents=True)
    (broken_list_dir / "manifest.json").write_text("[]", encoding="utf-8")

    broken_bytes_dir = claude_home / "plugins" / "synced" / "org_bytes"
    broken_bytes_dir.mkdir(parents=True)
    (broken_bytes_dir / "manifest.json").write_bytes(b"\xff\xfe")

    account_directory = claude_home / "plugins" / "synced" / "org_gen"
    stale_skill = account_directory / "cowork" / "skills" / "customize"
    stale_skill.mkdir(parents=True)
    (stale_skill / "SKILL.md").write_text("---\nname: customize\n---\n")

    active_skill = account_directory / "cowork~g3" / "skills" / "customize"
    active_skill.mkdir(parents=True)
    (active_skill / "SKILL.md").write_text("---\nname: customize\n---\n")
    (account_directory / "manifest.json").write_text(
        json.dumps(
            {
                "plugins": [
                    {
                        "name": "cowork",
                        "marketplaceName": "knowledge-work-plugins",
                        "updatedAt": "2026-12-14T00:58:26Z",
                        "generation": 3,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    run_sync(claude_home, agents_home, monkeypatch)

    assert (agents_home / "skills" / "customize").resolve() == active_skill.resolve()


def test_should_prefer_enabled_marketplace_cache_over_volatile_synced_copy(
    claude_home: Path, agents_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_install = install_plugin(claude_home, "0.9.155", ("poteto-mode",))
    synced_install = install_synced_plugin(
        claude_home,
        "org_acct",
        "kit",
        "market",
        "2026-12-14T00:58:26Z",
        ("poteto-mode",),
    )

    run_sync(claude_home, agents_home, monkeypatch)

    rotated_install = synced_install.with_name("kit~g2")
    synced_install.rename(rotated_install)

    poteto_link = agents_home / "skills" / "poteto-mode"
    assert poteto_link.is_symlink()
    assert (poteto_link / "SKILL.md").is_file()
    assert poteto_link.resolve() == (cache_install / "skills" / "poteto-mode").resolve()


def turn_model_invocation_off(install_path: Path, skill_name: str) -> None:
    (install_path / "skills" / skill_name / "SKILL.md").write_text(
        "---\nname: x\ndisable-model-invocation: true\n---\n"
    )


def test_should_not_link_a_plugin_skill_that_turns_model_invocation_off(
    claude_home: Path, agents_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_path = install_plugin(claude_home, "1.0.0", ("tdd", "visual-plan"))
    turn_model_invocation_off(install_path, "visual-plan")

    run_sync(claude_home, agents_home, monkeypatch)

    assert sorted(each.name for each in (agents_home / "skills").iterdir()) == ["tdd"]


def test_should_remove_an_earlier_link_once_the_plugin_skill_turns_model_invocation_off(
    claude_home: Path, agents_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_path = install_plugin(claude_home, "1.0.0", ("visual-plan",))
    run_sync(claude_home, agents_home, monkeypatch)
    assert (agents_home / "skills" / "visual-plan").is_symlink()
    turn_model_invocation_off(install_path, "visual-plan")

    run_sync(claude_home, agents_home, monkeypatch)

    assert list((agents_home / "skills").iterdir()) == []


def test_should_link_a_plugin_skill_that_names_the_flag_only_in_its_body(
    claude_home: Path, agents_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_path = install_plugin(claude_home, "1.0.0", ("how",))
    (install_path / "skills" / "how" / "SKILL.md").write_text(
        "---\nname: x\n---\ndisable-model-invocation: true\n"
    )

    run_sync(claude_home, agents_home, monkeypatch)

    assert (agents_home / "skills" / "how").is_symlink()


def test_should_skip_codex_named_links_when_codex_home_collides_with_agents_or_claude(
    claude_home: Path, agents_home: Path
) -> None:
    install_path = install_plugin(claude_home, "1.0.0", ("tdd", "visual-plan"))
    turn_model_invocation_off(install_path, "visual-plan")
    vp_policy = install_path / "skills" / "visual-plan" / "agents"
    vp_policy.mkdir(parents=True, exist_ok=True)
    (vp_policy / "openai.yaml").write_text("policy:\n  allow_implicit_invocation: false\n")

    link_plugin_skills._sync_links(claude_home, agents_home, codex_home=agents_home)
    assert sorted(each.name for each in (agents_home / "skills").iterdir()) == ["tdd"]

    link_plugin_skills._sync_links(claude_home, agents_home, codex_home=claude_home)
    assert sorted(each.name for each in (agents_home / "skills").iterdir()) == ["tdd"]
    assert not (claude_home / "skills" / "visual-plan").exists()


def test_should_honor_no_codex_home_flag_in_cli(
    claude_home: Path, agents_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_path = install_plugin(claude_home, "1.0.0", ("visual-plan",))
    turn_model_invocation_off(install_path, "visual-plan")
    vp_policy = install_path / "skills" / "visual-plan" / "agents"
    vp_policy.mkdir(parents=True, exist_ok=True)
    (vp_policy / "openai.yaml").write_text("policy:\n  allow_implicit_invocation: false\n")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "link_plugin_skills.py",
            "--claude-home",
            str(claude_home),
            "--agents-home",
            str(agents_home),
            "--no-codex-home",
        ],
    )
    assert link_plugin_skills.main() == 0
    assert not (claude_home.parent / ".codex" / "skills" / "visual-plan").exists()
