import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name("session_skills.py")


@pytest.fixture
def home(tmp_path: Path) -> Path:
    for name, body in {
        "npm": 'echo "npm notice" >&2; echo check >> "$HOME/calls"; cat "$HOME/version"',
        "npx": """
echo "$*" >> "$HOME/installs"
release=${2#*@}
mkdir -p "$HOME/.claude/skills/sync-dev-env/scripts"
mkdir -p "$HOME/.agents/skills"
ln -sfn "$HOME/.claude/skills/sync-dev-env" "$HOME/.agents/skills/sync-dev-env"
touch "$HOME/.claude/skills/sync-dev-env/SKILL.md"
touch "$HOME/.claude/skills/sync-dev-env/scripts/link_plugin_skills.py"
printf '{"package":"claude-dev-env","version":"%s","installedAt":"%s","skills":["sync-dev-env"]}' "$release" "$release" > "$HOME/.claude/.claude-dev-env-manifest.json"
""",
    }.items():
        tool = tmp_path / name
        tool.write_text("#!/bin/sh\nset -eu\n" + body)
        tool.chmod(0o700)
    (tmp_path / "version").write_text("1.0.0")
    return tmp_path


def _invoke(home: Path, *command: str | Path, check: bool = True) -> subprocess.CompletedProcess:
    env = {"HOME": str(home), "PATH": f"{home}:{os.environ['PATH']}"}
    return subprocess.run(command, cwd=home, env=env, check=check)


def test_start_commands_check_each_time_and_upgrade_once(home: Path) -> None:
    settings = home / ".claude/settings.json"
    settings.parent.mkdir()
    other = {"hooks": [{"command": "existing"}]}
    settings.write_text(json.dumps({"hooks": {"SessionStart": [other]}}))
    for _ in range(2):
        _invoke(home, sys.executable, "-I", SCRIPT, "install")
    (home / "version").write_text("1.1.0")
    for path, key in [(settings, "hooks"), (home / ".codex/hooks.json", "hooks"),
                      (home / ".gemini/config/hooks.json", "cde-session-refresh")]:
        groups = json.loads(path.read_text())[key]["SessionStart"]
        assert len(groups) == (2 if path == settings else 1)
        if path == settings:
            assert groups[1] == other
        entry = groups[0] if key != "hooks" else groups[0]["hooks"][0]
        _invoke(home, "/bin/sh", "-c", entry["command"])
    assert len((home / "calls").read_text().splitlines()) == 5
    installs = (home / "installs").read_text().splitlines()
    assert len(installs) == 2
    assert "claude-dev-env@1.1.0" in installs[-1]


def test_registry_failure_preserves_installed_skills(home: Path) -> None:
    _invoke(home, sys.executable, "-I", SCRIPT, "install")
    (home / "version").unlink()
    _invoke(home, sys.executable, "-I", SCRIPT, "codex")
    assert "Registry unavailable" in (home / ".local/share/cde-session/refresh.log").read_text()
    assert (home / ".claude/skills/sync-dev-env/SKILL.md").exists()
    assert len((home / "installs").read_text().splitlines()) == 1


@pytest.mark.parametrize("missing", [".agents/skills/sync-dev-env", ".claude/skills/sync-dev-env/scripts/link_plugin_skills.py", ".claude/.claude-dev-env-manifest.json"])
def test_current_version_repairs_missing_skills(home: Path, missing: str) -> None:
    _invoke(home, sys.executable, "-I", SCRIPT, "install")
    target = home / missing
    if target.suffix == ".json":
        target.write_text("{")
    else:
        target.unlink()
    _invoke(home, sys.executable, "-I", SCRIPT, "claude")
    assert target.exists()
    assert len((home / "installs").read_text().splitlines()) == 2


def test_cloud_install_does_not_need_checkout_or_edit_runtime_settings(home: Path) -> None:
    config = home / ".codex/config.toml"
    config.parent.mkdir()
    config.write_text("existing = 1")
    _invoke(home, sys.executable, "-I", SCRIPT, "cloud")
    assert config.read_text() == "existing = 1"
    assert not (config.parent / "hooks.json").exists()
    assert "--no-git-hooks" in (home / "installs").read_text()


def test_start_does_not_reenable_another_client(home: Path) -> None:
    _invoke(home, sys.executable, "-I", SCRIPT, "install")
    config = home / ".gemini/config/hooks.json"
    config.write_text("{}")
    _invoke(home, sys.executable, "-I", SCRIPT, "codex")
    assert json.loads(config.read_text()) == {}


def test_registry_rollback_keeps_newer_skills(home: Path) -> None:
    (home / "version").write_text("1.10.0-rc.1")
    _invoke(home, sys.executable, "-I", SCRIPT, "install")
    (home / "version").write_text("1.9.0")
    _invoke(home, sys.executable, "-I", SCRIPT, "codex")
    assert len((home / "installs").read_text().splitlines()) == 1


def test_repair_preserves_newer_release(home: Path) -> None:
    _invoke(home, sys.executable, "-I", SCRIPT, "install")
    (home / "version").write_text("0.9.0")
    (home / ".agents/skills/sync-dev-env").unlink()
    _invoke(home, sys.executable, "-I", SCRIPT, "codex")
    assert "claude-dev-env@1.0.0" in (home / "installs").read_text().splitlines()[-1]


def test_personal_skill_keeps_its_name_and_package_copy(home: Path) -> None:
    _invoke(home, sys.executable, "-I", SCRIPT, "install")
    policy = home / ".claude/skills/sync-dev-env/agents/openai.yaml"
    policy.parent.mkdir()
    policy.write_text("policy:\n  allow_implicit_invocation: false\n")
    personal = home / ".codex/skills/sync-dev-env"
    personal.mkdir(parents=True)
    (personal / "SKILL.md").write_text("Personal")
    (home / ".gemini/config/skills.json").write_text(json.dumps({"entries": [None,
        {"path": str(home / ".claude/skills"), "include_only": ["sync-dev-env"]}
    ]}), encoding="utf-8-sig")
    _invoke(home, sys.executable, "-I", SCRIPT, "codex")
    assert (personal / "SKILL.md").read_text() == "Personal"
    assert len((home / "installs").read_text().splitlines()) == 1


def test_disable_and_repeated_install_with_quoted_home(home: Path) -> None:
    quoted = home / "one's home"
    quoted.mkdir()
    for name in ("npm", "npx", "version"):
        (quoted / name).symlink_to(home / name)
    for _ in range(2):
        _invoke(quoted, sys.executable, "-I", SCRIPT, "install")
    config = quoted / ".codex/hooks.json"
    assert len(json.loads(config.read_text())["hooks"]["SessionStart"]) == 1
    _invoke(quoted, sys.executable, "-I", SCRIPT, "disable")
    assert not json.loads(config.read_text())["hooks"]["SessionStart"]
    assert "cde-session-refresh" not in (quoted / ".gemini/config/hooks.json").read_text()


def test_cloud_removes_retired_owned_link_only(home: Path) -> None:
    directory = home / ".codex/skills"
    directory.mkdir(parents=True)
    (directory / "old").symlink_to(home / ".local/share/cde-session/cloud-assets/skills/old")
    (directory / "mine").symlink_to(home / "mine")
    _invoke(home, sys.executable, "-I", SCRIPT, "cloud")
    assert not (directory / "old").is_symlink()
    assert (directory / "mine").is_symlink()


def test_first_start_retries_after_offline_install(home: Path) -> None:
    (home / "version").unlink()
    assert _invoke(home, sys.executable, "-I", SCRIPT, "install", check=False).returncode
    (home / "version").write_text("1.0.0")
    _invoke(home, sys.executable, "-I", SCRIPT, "claude")
    assert (home / ".claude/skills/sync-dev-env/SKILL.md").exists()


def test_partial_external_install_requires_full_repair(home: Path) -> None:
    _invoke(home, sys.executable, "-I", SCRIPT, "install")
    manifest = home / ".claude/.claude-dev-env-manifest.json"
    manifest.write_text(json.dumps({**json.loads(manifest.read_text()), "installedAt": "new partial install"}))
    _invoke(home, sys.executable, "-I", SCRIPT, "codex")
    assert len((home / "installs").read_text().splitlines()) == 2


def test_repeated_setup_preserves_plugin_opt_out_until_explicit_opt_in(home: Path) -> None:
    command = [sys.executable, "-I", SCRIPT, "install"]
    preferences = home / ".local/share/cde-session/plugin-opt-outs.json"
    _invoke(home, "env", "CDE_INSTALL_PSTACK=0", *command)
    _invoke(home, *command)
    assert json.loads(preferences.read_text()) == ["CDE_INSTALL_PSTACK"]
    _invoke(home, "env", "CDE_INSTALL_PSTACK=1", *command)
    assert json.loads(preferences.read_text()) == []


def test_partial_restore_repairs_instead_of_disabling(home: Path) -> None:
    _invoke(home, sys.executable, "-I", SCRIPT, "install")
    (home / ".claude/.claude-dev-env-manifest.json").unlink()
    (home / ".claude/skills/sync-dev-env/scripts/link_plugin_skills.py").unlink()
    _invoke(home, sys.executable, "-I", SCRIPT, "codex")
    assert (home / ".claude/.claude-dev-env-manifest.json").exists()
    assert json.loads((home / ".codex/hooks.json").read_text())["hooks"]["SessionStart"]


@pytest.mark.parametrize("bad_stamp", ["{", "[]"])
def test_corrupt_full_install_stamp_repairs(home: Path, bad_stamp: str) -> None:
    _invoke(home, sys.executable, "-I", SCRIPT, "install")
    stamp = home / ".local/share/cde-session/full-install.json"
    stamp.write_text(bad_stamp)
    _invoke(home, sys.executable, "-I", SCRIPT, "codex")
    assert len((home / "installs").read_text().splitlines()) == 2
    assert json.loads(stamp.read_text())["installedAt"]


def test_missing_installed_at_triggers_repair(home: Path) -> None:
    _invoke(home, sys.executable, "-I", SCRIPT, "install")
    manifest = home / ".claude/.claude-dev-env-manifest.json"
    manifest_json = json.loads(manifest.read_text())
    manifest_json.pop("installedAt", None)
    manifest.write_text(json.dumps(manifest_json))
    (home / ".local/share/cde-session/full-install.json").write_text(json.dumps({"installedAt": None}))
    _invoke(home, sys.executable, "-I", SCRIPT, "codex")
    assert len((home / "installs").read_text().splitlines()) == 2


@pytest.mark.parametrize("bad_opt_outs", ["{", "null", "[123]"])
def test_corrupt_plugin_opt_outs_does_not_crash(home: Path, bad_opt_outs: str) -> None:
    preferences = home / ".local/share/cde-session/plugin-opt-outs.json"
    preferences.parent.mkdir(parents=True, exist_ok=True)
    preferences.write_text(bad_opt_outs)
    _invoke(home, sys.executable, "-I", SCRIPT, "install")
    assert json.loads(preferences.read_text()) == []


def test_register_tolerates_session_start_group_without_hooks(home: Path) -> None:
    settings = home / ".claude/settings.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(json.dumps({"hooks": {"SessionStart": [{"matcher": "startup"}]}}))
    _invoke(home, sys.executable, "-I", SCRIPT, "install")
    groups = json.loads(settings.read_text())["hooks"]["SessionStart"]
    assert any(SCRIPT.name in str(each_group) for each_group in groups)


@pytest.mark.parametrize("bad_skills", ["{", "[]", '{"entries": null}', '{"entries": [{"path": "__SKILLS__", "include_only": "my-sync-dev-env-extra"}]}'])
def test_malformed_gemini_skills_json_triggers_repair(home: Path, bad_skills: str) -> None:
    _invoke(home, sys.executable, "-I", SCRIPT, "install")
    policy = home / ".claude/skills/sync-dev-env/agents/openai.yaml"
    policy.parent.mkdir()
    policy.write_text("policy:\n  allow_implicit_invocation: false\n")
    personal = home / ".codex/skills/sync-dev-env"
    personal.mkdir(parents=True)
    (personal / "SKILL.md").write_text("Personal")
    gemini_skills = home / ".gemini/config/skills.json"
    gemini_skills.parent.mkdir(parents=True, exist_ok=True)
    gemini_skills.write_text(bad_skills.replace("__SKILLS__", str(home / ".claude/skills")))
    codex_run = _invoke(home, sys.executable, "-I", SCRIPT, "codex", check=False)
    assert codex_run.returncode != 0
    assert len((home / "installs").read_text().splitlines()) == 2
    assert "Incomplete installation of 1.0.0" in (home / ".local/share/cde-session/refresh.log").read_text()


def test_subprocess_stderr_is_recorded_in_refresh_log(home: Path) -> None:
    npm = home / "npm"
    npm.write_text('#!/bin/sh\necho "registry exploded" >&2\nexit 1\n')
    npm.chmod(0o700)
    install_run = _invoke(home, sys.executable, "-I", SCRIPT, "install", check=False)
    assert install_run.returncode != 0
    assert "registry exploded" in (home / ".local/share/cde-session/refresh.log").read_text()

