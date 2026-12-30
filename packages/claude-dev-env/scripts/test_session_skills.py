import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


SCRIPT = Path(__file__).with_name("session_skills.py")


@pytest.fixture
def home(tmp_path):
    for name, body in {
        "npm": 'echo "npm notice" >&2; echo check >> "$HOME/calls"; cat "$HOME/version"',
        "npx": """
echo "$*" >> "$HOME/installs"
mkdir -p "$HOME/.claude/skills/sync-dev-env/scripts"
mkdir -p "$HOME/.agents/skills"
ln -sfn "$HOME/.claude/skills/sync-dev-env" "$HOME/.agents/skills/sync-dev-env"
touch "$HOME/.claude/skills/sync-dev-env/SKILL.md"
touch "$HOME/.claude/skills/sync-dev-env/scripts/link_plugin_skills.py"
printf '{"package":"claude-dev-env","version":"%s","skills":["sync-dev-env"]}' "$(cat "$HOME/version")" > "$HOME/.claude/.claude-dev-env-manifest.json"
""",
    }.items():
        tool = tmp_path / name
        tool.write_text("#!/bin/sh\nset -eu\n" + body)
        tool.chmod(0o700)
    (tmp_path / "version").write_text("1.0.0")
    return tmp_path


def invoke(home, *args, check=True):
    env = dict(HOME=str(home), PATH=f"{home}:{os.environ['PATH']}")
    return subprocess.run(args, cwd=home, env=env, check=check)


def test_start_commands_check_each_time_and_upgrade_once(home):
    settings = home / ".claude/settings.json"
    settings.parent.mkdir()
    other = {"hooks": [{"command": "existing"}]}
    settings.write_text(json.dumps({"hooks": {"SessionStart": [other]}}))
    for _ in range(2):
        invoke(home, sys.executable, "-I", SCRIPT, "install")
    (home / "version").write_text("1.1.0")
    for path, key in [(settings, "hooks"), (home / ".codex/hooks.json", "hooks"),
                      (home / ".gemini/config/hooks.json", "cde-session-refresh")]:
        groups = json.loads(path.read_text())[key]["SessionStart"]
        assert len(groups) == (2 if path == settings else 1)
        if path == settings:
            assert groups[1] == other
        entry = groups[0] if key != "hooks" else groups[0]["hooks"][0]
        invoke(home, "/bin/sh", "-c", entry["command"])
    assert len((home / "calls").read_text().splitlines()) == 5
    installs = (home / "installs").read_text().splitlines()
    assert len(installs) == 2
    assert "claude-dev-env@1.1.0" in installs[-1]


def test_registry_failure_preserves_installed_skills(home):
    invoke(home, sys.executable, "-I", SCRIPT, "install")
    (home / "version").unlink()
    assert invoke(home, sys.executable, "-I", SCRIPT, "codex", check=False).returncode
    assert (home / ".claude/skills/sync-dev-env/SKILL.md").exists()
    assert len((home / "installs").read_text().splitlines()) == 1


@pytest.mark.parametrize("missing", [".agents/skills/sync-dev-env", ".claude/skills/sync-dev-env/scripts/link_plugin_skills.py", ".claude/.claude-dev-env-manifest.json"])
def test_current_version_repairs_missing_skills(home, missing):
    invoke(home, sys.executable, "-I", SCRIPT, "install")
    target = home / missing
    if target.suffix == ".json":
        target.write_text("{")
    else:
        target.unlink()
    invoke(home, sys.executable, "-I", SCRIPT, "claude")
    assert target.exists()
    assert len((home / "installs").read_text().splitlines()) == 2


def test_cloud_install_does_not_need_checkout_or_edit_runtime_settings(home):
    config = home / ".codex/config.toml"
    config.parent.mkdir()
    config.write_text("existing = 1")
    invoke(home, sys.executable, "-I", SCRIPT, "cloud")
    assert config.read_text() == "existing = 1"
    assert not (config.parent / "hooks.json").exists()
    assert "--no-git-hooks" in (home / "installs").read_text()


def test_start_does_not_reenable_another_client(home):
    invoke(home, sys.executable, "-I", SCRIPT, "install")
    config = home / ".gemini/config/hooks.json"
    config.write_text("{}")
    invoke(home, sys.executable, "-I", SCRIPT, "codex")
    assert json.loads(config.read_text()) == {}


def test_registry_rollback_keeps_newer_skills(home):
    (home / "version").write_text("1.10.0-rc.1")
    invoke(home, sys.executable, "-I", SCRIPT, "install")
    (home / "version").write_text("1.9.0")
    invoke(home, sys.executable, "-I", SCRIPT, "codex")
    assert len((home / "installs").read_text().splitlines()) == 1
