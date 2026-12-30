"""End-to-end checks for the cde-session-skills command line entry point."""

import json
import os
import subprocess
import sys
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent.parent


def _prepare_sandbox(tmp_path: Path) -> tuple[Path, Path, dict[str, str]]:
    home = tmp_path / "home"
    home.mkdir()
    workdir = tmp_path / "empty-workdir"
    workdir.mkdir()
    tool_dir = tmp_path / "tools"
    tool_dir.mkdir()
    package_json = json.loads((PACKAGE_ROOT / "package.json").read_text(encoding="utf-8"))
    bin_target = (PACKAGE_ROOT / package_json["bin"]["cde-session-skills"]).resolve()
    cli_link = tool_dir / "cde-session-skills"
    cli_link.symlink_to(bin_target)
    version_file = home / "version"
    version_file.write_text("1.0.0", encoding="utf-8")
    for name, body in {
        "npm": 'echo check >> "$HOME/calls"; cat "$HOME/version"',
        "npx": """
echo "$*" >> "$HOME/installs"
release=${2#*@}
mkdir -p "$HOME/.claude/skills/sync-dev-env/scripts"
mkdir -p "$HOME/.claude/skills/named-skill/agents"
mkdir -p "$HOME/.agents/skills"
ln -sfn "$HOME/.claude/skills/sync-dev-env" "$HOME/.agents/skills/sync-dev-env"
touch "$HOME/.claude/skills/sync-dev-env/SKILL.md"
touch "$HOME/.claude/skills/named-skill/SKILL.md"
printf 'policy:\\n  allow_implicit_invocation: false\\n' > "$HOME/.claude/skills/named-skill/agents/openai.yaml"
mkdir -p "$CODEX_HOME/skills"
ln -sfn "$HOME/.claude/skills/named-skill" "$CODEX_HOME/skills/named-skill"
mkdir -p "$HOME/.gemini/config"
printf '{"entries":[{"path":"%s/.claude/skills","include_only":["named-skill"]}]}' "$HOME" > "$HOME/.gemini/config/skills.json"
cat <<'PY' > "$HOME/.claude/skills/sync-dev-env/scripts/link_plugin_skills.py"
print("0 linked, 0 skipped")
PY
printf '{"package":"claude-dev-env","version":"%s","installedAt":"%s","skills":["sync-dev-env","named-skill"]}' "$release" "$release" > "$HOME/.claude/.claude-dev-env-manifest.json"
""",
    }.items():
        tool = tool_dir / name
        tool.write_text("#!/bin/sh\nset -eu\n" + body, encoding="utf-8")
        tool.chmod(0o700)
    env = {
        "HOME": str(home),
        "PATH": f"{tool_dir}:{os.environ['PATH']}",
    }
    return home, workdir, env


def test_cli_install_upgrade_host_output_and_disable_end_to_end(tmp_path: Path) -> None:
    """Exercise install, host SessionStart hooks, upgrade, and disable through cde-session-skills."""
    home, workdir, env = _prepare_sandbox(tmp_path)
    install_result = subprocess.run(
        ["cde-session-skills", "install"],
        cwd=workdir,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert install_result.returncode == 0
    installed_script = home / ".local/share/cde-session/session_skills.py"
    assert installed_script.is_file()

    (home / "version").write_text("1.2.0", encoding="utf-8")
    host_specs = [
        ("claude", home / ".claude/settings.json", "hooks"),
        ("codex", home / ".codex/hooks.json", "hooks"),
        ("antigravity", home / ".gemini/config/hooks.json", "cde-session-refresh"),
    ]
    for host_name, config_path, key in host_specs:
        groups = json.loads(config_path.read_text(encoding="utf-8"))[key]["SessionStart"]
        entry = groups[0] if key != "hooks" else groups[0]["hooks"][0]
        run_result = subprocess.run(
            ["/bin/sh", "-c", entry["command"]],
            cwd=workdir,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        payload = json.loads(run_result.stdout)
        if host_name == "antigravity":
            message = payload["injectSteps"][0]["systemMessage"]["systemMessage"]
        else:
            message = payload["hookSpecificOutput"]["additionalContext"]
        assert "claude-dev-env 1.2.0 skills" in message
        assert "sync-dev-env" in message
        assert "named-skill" in message

    installs = (home / "installs").read_text(encoding="utf-8").splitlines()
    assert len(installs) == 2
    assert "claude-dev-env@1.2.0" in installs[-1]

    subprocess.run(
        [sys.executable, "-I", str(installed_script), "disable"],
        cwd=workdir,
        env=env,
        check=True,
    )
    assert not json.loads((home / ".claude/settings.json").read_text(encoding="utf-8"))["hooks"]["SessionStart"]
    assert not json.loads((home / ".codex/hooks.json").read_text(encoding="utf-8"))["hooks"]["SessionStart"]
    assert "cde-session-refresh" not in json.loads((home / ".gemini/config/hooks.json").read_text(encoding="utf-8"))


def test_cli_cloud_exposes_skills_without_checkout_or_hook_edits(tmp_path: Path) -> None:
    """Exercise cloud mode through cde-session-skills without modifying runtime hook settings."""
    home, workdir, env = _prepare_sandbox(tmp_path)
    codex_config = home / ".codex/config.toml"
    codex_config.parent.mkdir(parents=True)
    codex_config.write_text("existing = 1\n", encoding="utf-8")

    cloud_result = subprocess.run(
        ["cde-session-skills", "cloud"],
        cwd=workdir,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "claude-dev-env 1.0.0: 2 skills" in cloud_result.stdout
    assert codex_config.read_text(encoding="utf-8") == "existing = 1\n"
    assert not (home / ".codex/hooks.json").exists()
    assert (home / ".codex/skills/named-skill/SKILL.md").is_file()
    assert "--no-git-hooks" in (home / "installs").read_text(encoding="utf-8")
