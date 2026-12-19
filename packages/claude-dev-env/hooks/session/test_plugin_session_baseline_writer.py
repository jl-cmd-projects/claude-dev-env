"""Tests for plugin_session_baseline_writer: the SessionStart plugin baseline hook."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

_SESSION_DIR = Path(__file__).resolve().parent
_HOOKS_ROOT = _SESSION_DIR.parent
for each_sys_path_entry in (str(_SESSION_DIR), str(_HOOKS_ROOT)):
    if each_sys_path_entry not in sys.path:
        sys.path.insert(0, each_sys_path_entry)

import plugin_session_baseline
import plugin_session_baseline_writer

SESSION_ID = "session-one"
PLUGIN_ID = "deepstack@deepstack"


def _plugin_entry(version: str, install_path: str, last_updated: str) -> dict[str, str]:
    return {
        "scope": "user",
        "installPath": install_path,
        "version": version,
        "installedAt": "2026-10-21T19:00:00.000Z",
        "lastUpdated": last_updated,
    }


def write_installed_plugins(
    config_directory: Path, all_plugins: dict[str, list[dict[str, str]]]
) -> None:
    plugins_directory = config_directory / "plugins"
    plugins_directory.mkdir(parents=True, exist_ok=True)
    (plugins_directory / "installed_plugins.json").write_text(
        json.dumps({"version": 2, "plugins": all_plugins}), encoding="utf-8"
    )


def run_writer(session_id: str, source: str) -> str:
    payload_text = json.dumps(
        {"session_id": session_id, "hook_event_name": "SessionStart", "source": source}
    )
    captured_stdout = io.StringIO()
    with (
        patch("sys.stdin", io.TextIOWrapper(io.BytesIO(payload_text.encode("utf-8")))),
        patch("sys.stdout", captured_stdout),
    ):
        plugin_session_baseline_writer.main()
    return captured_stdout.getvalue()


@pytest.fixture
def config_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    claude_config_directory = tmp_path / "config"
    state_directory = tmp_path / "state"
    state_directory.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_config_directory))
    monkeypatch.setattr(
        plugin_session_baseline.tempfile, "gettempdir", lambda: str(state_directory)
    )
    return claude_config_directory


def test_startup_should_record_each_plugin_version_and_install_path(
    config_directory: Path,
) -> None:
    write_installed_plugins(
        config_directory,
        {PLUGIN_ID: [_plugin_entry("1.0.0", "/cache/deepstack/1.0.0", "a")]},
    )
    assert run_writer(SESSION_ID, "startup") == ""
    baseline_record = plugin_session_baseline.read_baseline_record(SESSION_ID)
    assert baseline_record == {
        "plugins": {
            PLUGIN_ID: [{"version": "1.0.0", "installPath": "/cache/deepstack/1.0.0"}]
        },
        "warned": [],
    }


@pytest.mark.parametrize("source", ["resume", "clear", "compact"])
def test_a_later_source_should_leave_an_existing_baseline_alone(
    config_directory: Path, source: str
) -> None:
    write_installed_plugins(
        config_directory,
        {PLUGIN_ID: [_plugin_entry("1.0.0", "/cache/deepstack/1.0.0", "a")]},
    )
    run_writer(SESSION_ID, "startup")
    baseline_path = plugin_session_baseline.baseline_record_path(SESSION_ID)
    baseline_text = baseline_path.read_text(encoding="utf-8")
    write_installed_plugins(
        config_directory,
        {PLUGIN_ID: [_plugin_entry("2.0.0", "/cache/deepstack/2.0.0", "b")]},
    )
    run_writer(SESSION_ID, source)
    assert baseline_path.read_text(encoding="utf-8") == baseline_text


def test_resume_without_a_baseline_should_write_one(config_directory: Path) -> None:
    write_installed_plugins(
        config_directory,
        {PLUGIN_ID: [_plugin_entry("1.0.0", "/cache/deepstack/1.0.0", "a")]},
    )
    run_writer(SESSION_ID, "resume")
    baseline_record = plugin_session_baseline.read_baseline_record(SESSION_ID)
    assert baseline_record is not None
    assert PLUGIN_ID in baseline_record["plugins"]


def test_a_payload_without_a_session_id_should_write_nothing(
    config_directory: Path, tmp_path: Path
) -> None:
    write_installed_plugins(
        config_directory,
        {PLUGIN_ID: [_plugin_entry("1.0.0", "/cache/deepstack/1.0.0", "a")]},
    )
    run_writer("", "startup")
    assert list((tmp_path / "state").iterdir()) == []


def test_a_missing_installed_plugins_file_should_record_an_empty_baseline(
    config_directory: Path,
) -> None:
    run_writer(SESSION_ID, "startup")
    assert plugin_session_baseline.read_baseline_record(SESSION_ID) == {
        "plugins": {},
        "warned": [],
    }


def _copy_sync_dev_env_linker(claude_home: Path) -> Path:
    repo_scripts = (
        Path(__file__).resolve().parents[2]
        / ".agents"
        / "skills"
        / "sync-dev-env"
        / "scripts"
    )
    target_scripts = claude_home / "skills" / "sync-dev-env" / "scripts"
    target_scripts.mkdir(parents=True, exist_ok=True)
    for each_relative in (
        Path("link_plugin_skills.py"),
        Path("sync_dev_env_constants/__init__.py"),
        Path("sync_dev_env_constants/config/__init__.py"),
        Path("sync_dev_env_constants/config/constants.py"),
    ):
        destination = target_scripts / each_relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes((repo_scripts / each_relative).read_bytes())
    return target_scripts / "link_plugin_skills.py"


def test_session_start_should_heal_dangling_synced_plugin_skill_links(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    claude_home = tmp_path / ".claude"
    agents_home = tmp_path / ".agents"
    state_directory = tmp_path / "state"
    state_directory.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_home))
    monkeypatch.setattr(
        plugin_session_baseline.tempfile, "gettempdir", lambda: str(state_directory)
    )

    claude_home.mkdir(parents=True, exist_ok=True)
    (claude_home / "settings.json").write_text(
        json.dumps({"enabledPlugins": {}}), encoding="utf-8"
    )
    account_directory = claude_home / "plugins" / "synced" / "org_acct"
    gen1_skill = account_directory / "pstack" / "skills" / "poteto-mode"
    gen1_skill.mkdir(parents=True)
    (gen1_skill / "SKILL.md").write_text("---\nname: poteto-mode\n---\n", encoding="utf-8")
    manifest_path = account_directory / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "plugins": [
                    {
                        "name": "pstack",
                        "marketplaceName": "pstack-claude",
                        "updatedAt": "2026-12-14T00:58:26Z",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    _copy_sync_dev_env_linker(claude_home)
    (agents_home / "skills").mkdir(parents=True, exist_ok=True)
    poteto_link = agents_home / "skills" / "poteto-mode"
    poteto_link.symlink_to(gen1_skill, target_is_directory=True)
    assert (poteto_link / "SKILL.md").is_file()

    gen2_plugin = account_directory / "pstack~g2"
    (account_directory / "pstack").rename(gen2_plugin)
    manifest_path.write_text(
        json.dumps(
            {
                "plugins": [
                    {
                        "name": "pstack",
                        "marketplaceName": "pstack-claude",
                        "updatedAt": "2026-12-15T00:09:29Z",
                        "generation": 2,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    assert poteto_link.is_symlink()
    assert not poteto_link.exists()

    assert run_writer(SESSION_ID, "startup") == ""
    assert (poteto_link / "SKILL.md").is_file()
    assert poteto_link.resolve() == (gen2_plugin / "skills" / "poteto-mode").resolve()


def test_session_start_should_skip_relink_when_no_skill_links_are_broken(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    claude_home = tmp_path / ".claude"
    agents_home = tmp_path / ".agents"
    state_directory = tmp_path / "state"
    state_directory.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_home))
    monkeypatch.setattr(
        plugin_session_baseline.tempfile, "gettempdir", lambda: str(state_directory)
    )
    _copy_sync_dev_env_linker(claude_home)
    (agents_home / "skills").mkdir(parents=True, exist_ok=True)
    healthy_target = tmp_path / "healthy-skill"
    healthy_target.mkdir()
    (agents_home / "skills" / "poteto-mode").symlink_to(
        healthy_target, target_is_directory=True
    )

    with patch("subprocess.run") as mock_run:
        assert run_writer(SESSION_ID, "startup") == ""
        mock_run.assert_not_called()


def test_session_start_should_handle_relative_claude_config_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_directory = tmp_path / "state"
    state_directory.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", ".")
    monkeypatch.setattr(
        plugin_session_baseline.tempfile, "gettempdir", lambda: str(state_directory)
    )
    assert run_writer(SESSION_ID, "startup") == ""
    assert plugin_session_baseline.read_baseline_record(SESSION_ID) == {
        "plugins": {},
        "warned": [],
    }
