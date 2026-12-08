"""Check the user configuration digest and the CLI version reader."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from trial_support import user_config
from trial_support.user_config import (
    antigravity_user_home,
    broker_account_home,
    cli_version,
    plugin_folder_files,
    shared_config_files,
    user_config_digest,
    user_config_files,
)


@pytest.fixture(autouse=True)
def isolated_user_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    user_home = tmp_path / "isolated-user-home"
    user_home.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: user_home))
    return user_home


def _codex_home(home: Path) -> Path:
    (home / "rules").mkdir(parents=True)
    (home / "skills" / "one").mkdir(parents=True)
    (home / "sessions").mkdir()
    (home / "config.toml").write_text('model = "x"\n', encoding="utf-8")
    (home / "rules" / "default.rules").write_text("allow\n", encoding="utf-8")
    (home / "skills" / "one" / "SKILL.md").write_text("# one\n", encoding="utf-8")
    (home / "skills" / "one" / "notes.md").write_text("ignored\n", encoding="utf-8")
    (home / "sessions" / "rollout.jsonl").write_text("{}\n", encoding="utf-8")
    (home / "auth.json").write_text("{}\n", encoding="utf-8")
    return home


def should_list_only_the_configuration_a_codex_session_loads(tmp_path: Path) -> None:
    home = _codex_home(tmp_path / "codex-home")
    assert [each_name for each_name, _ in user_config_files("codex", home)] == [
        "config.toml",
        "rules/default.rules",
        "skills/one/SKILL.md",
    ]


def should_change_the_digest_when_a_loaded_file_changes_and_only_then(
    tmp_path: Path,
) -> None:
    home = _codex_home(tmp_path / "codex-home")
    first_digest = user_config_digest("codex", home)
    assert len(first_digest) == 12
    (home / "sessions" / "rollout.jsonl").write_text('{"more": 1}\n', encoding="utf-8")
    (home / "skills" / "one" / "notes.md").write_text(
        "still ignored\n", encoding="utf-8"
    )
    assert user_config_digest("codex", home) == first_digest
    (home / "rules" / "default.rules").write_text("deny\n", encoding="utf-8")
    assert user_config_digest("codex", home) != first_digest


def should_keep_the_digest_when_config_toml_gains_a_trust_entry_for_another_folder(
    tmp_path: Path,
) -> None:
    home = _codex_home(tmp_path / "codex-home")
    first_digest = user_config_digest("codex", home)
    with (home / "config.toml").open("a", encoding="utf-8") as config_file:
        config_file.write("[projects.'c:\\reviews\\attempt-8285']" + chr(10) + 'trust_level = "trusted"' + chr(10))
    assert user_config_digest("codex", home) == first_digest


def should_change_the_digest_when_config_toml_trusts_a_folder_above_the_trial_workspaces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_root = tmp_path / "temp-root"
    temp_root.mkdir()
    monkeypatch.setattr(user_config.tempfile, "gettempdir", lambda: str(temp_root))
    home = _codex_home(tmp_path / "codex-home")
    first_digest = user_config_digest("codex", home)
    trusted_text = tmp_path.as_posix().replace("'", "")
    with (home / "config.toml").open("a", encoding="utf-8") as config_file:
        config_file.write(f"[projects.'{trusted_text}']" + chr(10) + 'trust_level = "trusted"' + chr(10))
    assert user_config_digest("codex", home) != first_digest


def should_change_the_digest_when_config_toml_changes_outside_the_trust_entries(
    tmp_path: Path,
) -> None:
    home = _codex_home(tmp_path / "codex-home")
    first_digest = user_config_digest("codex", home)
    (home / "config.toml").write_text('model = "y"' + chr(10), encoding="utf-8")
    assert user_config_digest("codex", home) != first_digest


def should_frame_names_relative_to_the_home_so_two_homes_with_equal_files_agree(
    tmp_path: Path,
) -> None:
    assert user_config_digest(
        "codex", _codex_home(tmp_path / "a")
    ) == user_config_digest("codex", _codex_home(tmp_path / "b"))


def should_read_the_antigravity_files_under_the_gemini_home(tmp_path: Path) -> None:
    (tmp_path / "antigravity-cli" / "skills" / "s").mkdir(parents=True)
    (tmp_path / "GEMINI.md").write_text("rules\n", encoding="utf-8")
    (tmp_path / "antigravity-cli" / "settings.json").write_text(
        "{}\n", encoding="utf-8"
    )
    (tmp_path / "antigravity-cli" / "skills" / "s" / "SKILL.md").write_text(
        "# s\n", encoding="utf-8"
    )
    (tmp_path / "antigravity-cli" / "history.jsonl").write_text(
        "{}\n", encoding="utf-8"
    )
    assert [each_name for each_name, _ in user_config_files("agy", tmp_path)] == [
        "GEMINI.md",
        "antigravity-cli/settings.json",
        "antigravity-cli/skills/s/SKILL.md",
    ]


def should_read_the_first_version_line_or_none(tmp_path: Path) -> None:
    version_script = tmp_path / "version.py"
    version_script.write_text(
        "import sys\nprint('tool 1.2.3')\nprint('more')\n", encoding="utf-8"
    )
    assert cli_version((sys.executable, str(version_script))) == "tool 1.2.3"
    failing_script = tmp_path / "failing.py"
    failing_script.write_text("import sys\nsys.exit(3)\n", encoding="utf-8")
    assert cli_version((sys.executable, str(failing_script))) is None
    assert cli_version((str(tmp_path / "no-such-cli.exe"),)) is None


def should_find_the_antigravity_home_under_the_user_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert antigravity_user_home() == tmp_path / ".gemini"


def should_add_the_shared_codex_skills_from_the_user_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _codex_home(tmp_path / "codex-home")
    user_home = tmp_path / "user"
    (user_home / ".agents" / "skills" / "two").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: user_home))
    first_digest = user_config_digest("codex", home)
    (user_home / ".agents" / "skills" / "two" / "SKILL.md").write_text(
        "# two\n", encoding="utf-8"
    )
    assert shared_config_files("codex", user_home) == [
        (
            "user-home/.agents/skills/two/SKILL.md",
            user_home / ".agents" / "skills" / "two" / "SKILL.md",
        )
    ]
    assert shared_config_files("agy", user_home) == []
    assert user_config_digest("codex", home) != first_digest


def should_read_the_agy_hooks_file(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "hooks.json").write_text("{}\n", encoding="utf-8")
    assert [each_name for each_name, _ in user_config_files("agy", tmp_path)] == [
        "config/hooks.json"
    ]


def _link_directory(link_path: Path, target_path: Path) -> None:
    try:
        link_path.symlink_to(target_path, target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            raise
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link_path), str(target_path)], check=True, capture_output=True)


def should_read_a_linked_skill_folder_once_and_stop_at_a_link_back(tmp_path: Path) -> None:
    linked_skill = tmp_path / "plugin" / "linked"
    linked_skill.mkdir(parents=True)
    (linked_skill / "SKILL.md").write_text("# linked\n", encoding="utf-8")
    skills_root = tmp_path / "user" / ".agents" / "skills"
    skills_root.mkdir(parents=True)
    _link_directory(skills_root / "linked", linked_skill)
    _link_directory(linked_skill / "back", skills_root)
    assert shared_config_files("codex", tmp_path / "user") == [
        ("user-home/.agents/skills/linked/SKILL.md", skills_root / "linked" / "SKILL.md")
    ]


def should_start_a_cli_through_the_shim_its_path_lists(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shim_folder = tmp_path / "bin"
    shim_folder.mkdir()
    if sys.platform == "win32":
        (shim_folder / "fakecli.cmd").write_text("@echo fakecli 4.5.6\r\n", encoding="utf-8")
    else:
        shim_path = shim_folder / "fakecli"
        shim_path.write_text("#!/bin/sh\necho fakecli 4.5.6\n", encoding="utf-8")
        shim_path.chmod(0o755)
    monkeypatch.setenv("PATH", str(shim_folder) + os.pathsep + os.environ.get("PATH", ""))
    assert cli_version(("fakecli",)) == "fakecli 4.5.6"
    assert cli_version(("no-such-cli-on-path",)) is None


def should_read_a_skill_agent_policy_and_skip_hidden_folders(tmp_path: Path) -> None:
    skill_folder = tmp_path / ".agents" / "skills" / "one"
    (skill_folder / "agents").mkdir(parents=True)
    (skill_folder / "SKILL.md").write_text("# one\n", encoding="utf-8")
    (skill_folder / "agents" / "openai.yaml").write_text("policy: {}\n", encoding="utf-8")
    (skill_folder / "notes.md").write_text("notes\n", encoding="utf-8")
    hidden_folder = tmp_path / ".agents" / "skills" / ".hidden" / "two"
    hidden_folder.mkdir(parents=True)
    (hidden_folder / "SKILL.md").write_text("# two\n", encoding="utf-8")
    stray_policy = tmp_path / ".agents" / "skills" / "loose" / "agents"
    stray_policy.mkdir(parents=True)
    (stray_policy / "openai.yaml").write_text("policy: {}\n", encoding="utf-8")
    assert [each_name for each_name, _ in shared_config_files("codex", tmp_path)] == [
        "user-home/.agents/skills/one/SKILL.md",
        "user-home/.agents/skills/one/agents/openai.yaml",
    ]


def should_return_at_the_timeout_when_a_shim_child_keeps_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shim_folder = tmp_path / "slow-bin"
    shim_folder.mkdir()
    sleeper = f'"{sys.executable}" -c "import time; time.sleep(30)"'
    if sys.platform == "win32":
        (shim_folder / "slowcli.cmd").write_text(f"@{sleeper}" + chr(13) + chr(10), encoding="utf-8")
    else:
        shim_path = shim_folder / "slowcli"
        shim_path.write_text("#!/bin/sh" + chr(10) + f"{sleeper}" + chr(10) + "echo done" + chr(10), encoding="utf-8")
        shim_path.chmod(0o755)
    monkeypatch.setenv("PATH", str(shim_folder) + os.pathsep + os.environ.get("PATH", ""))
    monkeypatch.setattr(user_config, "CLI_VERSION_TIMEOUT_SECONDS", 1)
    started = time.monotonic()
    assert cli_version(("slowcli",)) is None
    assert time.monotonic() - started < 15


def should_read_the_codex_system_skills_and_each_enabled_plugin(tmp_path: Path) -> None:
    home = tmp_path / "codex-home"
    (home / "skills" / ".system" / "imagegen").mkdir(parents=True)
    (home / "skills" / ".system" / "imagegen" / "SKILL.md").write_text("# imagegen" + chr(10), encoding="utf-8")
    (home / "config.toml").write_text(
        '[plugins."documents@runtime"]' + chr(10) + "enabled = true" + chr(10)
        + '[plugins."slides@runtime"]' + chr(10) + "enabled = false" + chr(10),
        encoding="utf-8",
    )
    for each_plugin in ("documents", "slides"):
        version = home / "plugins" / "cache" / "runtime" / each_plugin / "1.0.0"
        (version / ".codex-plugin").mkdir(parents=True)
        (version / ".codex-plugin" / "plugin.json").write_text("{}" + chr(10), encoding="utf-8")
        (version / "skills" / each_plugin).mkdir(parents=True)
        (version / "skills" / each_plugin / "SKILL.md").write_text("# skill" + chr(10), encoding="utf-8")
        (version / "assets").mkdir()
        (version / "assets" / "icon.png").write_bytes(b"png")
    all_names = [each_name for each_name, _ in user_config_files("codex", home)]
    assert all_names == [
        "config.toml",
        "plugins/cache/runtime/documents/1.0.0/.codex-plugin/plugin.json",
        "plugins/cache/runtime/documents/1.0.0/skills/documents/SKILL.md",
        "skills/.system/imagegen/SKILL.md",
    ]
    first_digest = user_config_digest("codex", home)
    upgraded = home / "plugins" / "cache" / "runtime" / "documents" / "1.1.0" / "skills" / "documents"
    upgraded.mkdir(parents=True)
    (upgraded / "SKILL.md").write_text("# skill 1.1" + chr(10), encoding="utf-8")
    assert user_config_digest("codex", home) != first_digest


def should_keep_the_digest_when_a_plugin_moves_to_a_new_version_folder_with_the_same_files(tmp_path: Path) -> None:
    home = tmp_path / "codex-home"
    home.mkdir()
    (home / "config.toml").write_text('[plugins."documents@runtime"]' + chr(10) + "enabled = true" + chr(10), encoding="utf-8")
    plugin_root = home / "plugins" / "cache" / "runtime" / "documents"

    def write_version(version_text: str) -> None:
        version = plugin_root / version_text
        (version / ".codex-plugin").mkdir(parents=True)
        manifest = {"name": "documents", "version": version_text, "skills": "./skills/"}
        (version / ".codex-plugin" / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
        (version / "skills" / "documents").mkdir(parents=True)
        (version / "skills" / "documents" / "SKILL.md").write_text("# skill" + chr(10), encoding="utf-8")

    write_version("26.1205.10035")
    first_digest = user_config_digest("codex", home)
    for each_path in sorted((plugin_root / "26.1205.10035").rglob("*"), reverse=True):
        each_path.unlink() if each_path.is_file() else each_path.rmdir()
    (plugin_root / "26.1205.10035").rmdir()
    write_version("26.1207.11428")
    assert user_config_digest("codex", home) == first_digest
    manifest_path = plugin_root / "26.1207.11428" / ".codex-plugin" / "plugin.json"
    manifest_path.write_text(json.dumps({"name": "documents", "version": "x", "description": "new"}), encoding="utf-8")
    assert user_config_digest("codex", home) != first_digest
    manifest_path.write_text(json.dumps({"name": "documents", "version": "x", "skills": "./skills/"}), encoding="utf-8")
    assert user_config_digest("codex", home) == first_digest
    (plugin_root / "26.1207.11428" / "skills" / "documents" / "SKILL.md").write_text("# changed" + chr(10), encoding="utf-8")
    assert user_config_digest("codex", home) != first_digest


def should_count_the_highest_numbered_version_folder_when_two_coexist(tmp_path: Path) -> None:
    home = tmp_path / "codex-home"
    home.mkdir()
    (home / "config.toml").write_text('[plugins."tools@market"]' + chr(10) + "enabled = true" + chr(10), encoding="utf-8")
    for each_version in ("1.9.0", "1.10.0"):
        skill_folder = home / "plugins" / "cache" / "market" / "tools" / each_version / "skills" / "tools"
        skill_folder.mkdir(parents=True)
        (skill_folder / "SKILL.md").write_text("# " + each_version + chr(10), encoding="utf-8")
    first_digest = user_config_digest("codex", home)
    newest_skill = home / "plugins" / "cache" / "market" / "tools" / "1.10.0" / "skills" / "tools" / "SKILL.md"
    newest_skill.write_text("# edited" + chr(10), encoding="utf-8")
    assert user_config_digest("codex", home) != first_digest


def should_read_the_files_codex_config_names_and_its_memories(tmp_path: Path) -> None:
    home = tmp_path / "codex-home"
    (home / "memories").mkdir(parents=True)
    (home / "memories" / "memory_summary.md").write_text("summary" + chr(10), encoding="utf-8")
    (home / "base.md").write_text("instructions" + chr(10), encoding="utf-8")
    (home / "config.toml").write_text('model_instructions_file = "base.md"' + chr(10), encoding="utf-8")
    all_paths = dict(user_config_files("codex", home))
    assert all_paths["config-named/model_instructions_file"] == home / "base.md"
    assert all_paths["memories/memory_summary.md"] == home / "memories" / "memory_summary.md"
    first_digest = user_config_digest("codex", home)
    (home / "base.md").write_text("other instructions" + chr(10), encoding="utf-8")
    assert user_config_digest("codex", home) != first_digest


def should_read_the_antigravity_plugin_and_mcp_files(tmp_path: Path) -> None:
    for each_relative in (
        "config/config.json",
        "mcp_config.json",
        "config/plugins/tools/plugin.json",
        "antigravity-cli/mcp/server/tools.json",
        "skills/one/SKILL.md",
    ):
        (tmp_path / each_relative).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / each_relative).write_text("{}" + chr(10), encoding="utf-8")
    assert [each_name for each_name, _ in user_config_files("agy", tmp_path)] == [
        "antigravity-cli/mcp/server/tools.json",
        "config/config.json",
        "config/plugins/tools/plugin.json",
        "mcp_config.json",
        "skills/one/SKILL.md",
    ]


def should_read_the_files_a_codex_hook_command_names(tmp_path: Path) -> None:
    home = tmp_path / "codex-home"
    home.mkdir()
    hook_script = tmp_path / "scripts" / "hook.py"
    hook_script.parent.mkdir()
    hook_script.write_text("print(1)" + chr(10), encoding="utf-8")
    command_text = "python " + hook_script.as_posix() + " PreToolUse"
    hook_fields = {"hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": command_text}]}]}}
    (home / "hooks.json").write_text(json.dumps(hook_fields), encoding="utf-8")
    all_paths = dict(user_config_files("codex", home))
    assert all_paths["hooks-named/" + hook_script.as_posix()] == hook_script
    first_digest = user_config_digest("codex", home)
    hook_script.write_text("print(2)" + chr(10), encoding="utf-8")
    assert user_config_digest("codex", home) != first_digest


def should_read_the_files_an_antigravity_hook_command_names(tmp_path: Path) -> None:
    home = tmp_path / ".gemini"
    (home / "config").mkdir(parents=True)
    hook_script = tmp_path / "scripts" / "bridge.py"
    hook_script.parent.mkdir()
    hook_script.write_text("print(1)" + chr(10), encoding="utf-8")
    command_text = "python " + hook_script.as_posix() + " --event SessionStart"
    hook_fields = {"claude-dev-env": {"SessionStart": [{"type": "command", "command": command_text}]}}
    (home / "config" / "hooks.json").write_text(json.dumps(hook_fields), encoding="utf-8")
    all_paths = dict(user_config_files("agy", home))
    assert all_paths["hooks-named/" + hook_script.as_posix()] == hook_script
    first_digest = user_config_digest("agy", home)
    hook_script.write_text("print(2)" + chr(10), encoding="utf-8")
    assert user_config_digest("agy", home) != first_digest


def should_read_the_claude_settings_and_hook_scripts_an_antigravity_bridge_runs(tmp_path: Path) -> None:
    home = tmp_path / ".gemini"
    (home / "config").mkdir(parents=True)
    claude_home = tmp_path / "claude home"
    claude_hook = claude_home / "hooks" / "gate.py"
    claude_hook.parent.mkdir(parents=True)
    claude_hook.write_text("print(1)" + chr(10), encoding="utf-8")
    claude_settings = claude_home / "settings.json"
    claude_settings.write_text(
        json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": 'python "' + claude_hook.as_posix() + '"'}]}]}}),
        encoding="utf-8",
    )
    command_text = 'python C:/bridge.py --event Stop --claude-home "' + claude_home.as_posix() + '"'
    hook_fields = {"claude-dev-env": {"Stop": [{"type": "command", "command": command_text}]}}
    (home / "config" / "hooks.json").write_text(json.dumps(hook_fields), encoding="utf-8")
    all_paths = dict(user_config_files("agy", home))
    assert all_paths["claude-home/settings.json"] == claude_settings
    assert all_paths["claude-home-named/" + claude_hook.as_posix()] == claude_hook
    first_digest = user_config_digest("agy", home)
    claude_settings.write_text(
        json.dumps({"permissions": {"allow": ["Bash(git status)"]}, **json.loads(claude_settings.read_text(encoding="utf-8"))}),
        encoding="utf-8",
    )
    assert user_config_digest("agy", home) == first_digest
    claude_settings.write_text(json.dumps({"hooks": {}}), encoding="utf-8")
    second_digest = user_config_digest("agy", home)
    assert second_digest != first_digest


def should_read_a_plugin_hooks_file_and_the_scripts_hooks_run_but_no_written_file(tmp_path: Path) -> None:
    home = tmp_path / "codex-home"
    version = home / "plugins" / "cache" / "market" / "tools" / "1.0.0"
    (version / ".codex-plugin").mkdir(parents=True)
    (version / "hooks").mkdir()
    (home / "config.toml").write_text('[plugins."tools@market"]' + chr(10) + "enabled = true" + chr(10), encoding="utf-8")
    (version / ".codex-plugin" / "plugin.json").write_text(json.dumps({"hooks": "./hooks/codex-hooks.json"}), encoding="utf-8")
    start_command = '"${CLAUDE_PLUGIN_ROOT}/hooks/start.sh" codex'
    hook_fields = {"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": start_command}]}]}}
    (version / "hooks" / "codex-hooks.json").write_text(json.dumps(hook_fields), encoding="utf-8")
    (version / "hooks" / "start.sh").write_text("echo start" + chr(10), encoding="utf-8")
    log_path = tmp_path / "hook.log"
    log_path.write_text("written by a hook" + chr(10), encoding="utf-8")
    home_hook_fields = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo done > " + log_path.as_posix()}]}]}}
    (home / "hooks.json").write_text(json.dumps(home_hook_fields), encoding="utf-8")
    all_names = [each_name for each_name, _ in user_config_files("codex", home)]
    assert "plugins/cache/market/tools/1.0.0/hooks/codex-hooks.json" in all_names
    assert "plugins/cache/market/tools/1.0.0/hooks/start.sh" in all_names
    assert not any(each_name.endswith("hook.log") for each_name in all_names)
    assert not any("/named/" in each_name for each_name in all_names)


def should_read_a_quoted_hook_script_whose_path_holds_a_space(tmp_path: Path) -> None:
    home = tmp_path / "codex-home"
    home.mkdir()
    hook_script = tmp_path / "with space" / "hook.py"
    hook_script.parent.mkdir()
    hook_script.write_text("print(1)" + chr(10), encoding="utf-8")
    command_text = 'python "' + hook_script.as_posix() + '" Stop'
    hook_fields = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": command_text}]}]}}
    (home / "hooks.json").write_text(json.dumps(hook_fields), encoding="utf-8")
    assert dict(user_config_files("codex", home))["hooks-named/" + hook_script.as_posix()] == hook_script




def _roster_broker(folder: Path, all_accounts: list[dict[str, str]]) -> tuple[str, ...]:
    folder.mkdir(parents=True, exist_ok=True)
    broker_script = folder / "roster_broker.py"
    printed = json.dumps({"accounts": all_accounts})
    broker_script.write_text(
        "import sys\n"
        "assert sys.argv[1:] == ['accounts', '--product', 'claude'], sys.argv\n"
        f"sys.stdout.write({printed!r})\n",
        encoding="utf-8",
    )
    return (sys.executable, str(broker_script))


def should_find_the_roster_home_of_an_account_digest_or_the_default_home(
    tmp_path: Path,
) -> None:
    second_digest = hashlib.sha256(b"second").hexdigest()[:12]
    default_digest = hashlib.sha256(b"default").hexdigest()[:12]
    named_words = _roster_broker(
        tmp_path / "named", [{"name": "second", "home": "C:/p/second"}]
    )
    assert broker_account_home("claude", second_digest, named_words) == Path(
        "C:/p/second"
    )
    assert broker_account_home("claude", "0" * 12, named_words) is None
    empty_words = _roster_broker(tmp_path / "empty", [])
    assert (
        broker_account_home("claude", default_digest, empty_words, tmp_path / "home")
        == tmp_path / "home"
    )
    assert (
        broker_account_home("claude", second_digest, empty_words, tmp_path / "home")
        is None
    )


def should_list_the_session_files_of_a_plugin_folder(tmp_path: Path) -> None:
    for each_relative in (".claude-plugin/plugin.json", "hooks/hooks.json", "skills/one/SKILL.md", "assets/icon.png"):
        (tmp_path / each_relative).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / each_relative).write_text("{}" + chr(10), encoding="utf-8")
    assert [each_name for each_name, _ in plugin_folder_files(tmp_path)] == [
        ".claude-plugin/plugin.json",
        "hooks/hooks.json",
        "skills/one/SKILL.md",
    ]


def should_list_the_component_paths_a_plugin_manifest_declares_inside_the_plugin_folder(tmp_path: Path) -> None:
    plugin_folder = tmp_path / "plugin"
    for each_relative in (
        "agents/main.md",
        "effort-agents/low.md",
        "effort-agents/unlisted.md",
        "extra-commands/a.md",
        "extra-commands/nested/b.md",
        "more-skills/two/SKILL.md",
        "more-skills/two/notes.txt",
        "styles/terse.md",
        "config/hooks.json",
        "assets/icon.png",
    ):
        (plugin_folder / each_relative).parent.mkdir(parents=True, exist_ok=True)
        (plugin_folder / each_relative).write_text("{}" + chr(10), encoding="utf-8")
    outside_agent = tmp_path / "outside" / "agent.md"
    outside_agent.parent.mkdir()
    outside_agent.write_text("outside" + chr(10), encoding="utf-8")
    (plugin_folder / ".claude-plugin").mkdir()
    (plugin_folder / ".claude-plugin" / "plugin.json").write_text(
        json.dumps(
            {
                "name": "tools",
                "agents": ["./agents/main.md", "./effort-agents/low.md", "../outside/agent.md", 7],
                "commands": "./extra-commands",
                "skills": ["./more-skills"],
                "outputStyles": "./styles/terse.md",
                "hooks": "./config/hooks.json",
                "mcpServers": {"server": {"command": "node", "args": ["./assets/icon.png"]}},
                "lspServers": "./missing.json",
            }
        ),
        encoding="utf-8",
    )
    all_files = plugin_folder_files(plugin_folder)
    assert [each_name for each_name, _ in all_files] == [
        ".claude-plugin/plugin.json",
        "agents/main.md",
        "config/hooks.json",
        "effort-agents/low.md",
        "extra-commands/a.md",
        "extra-commands/nested/b.md",
        "more-skills/two/SKILL.md",
        "styles/terse.md",
    ]
    assert dict(all_files)["effort-agents/low.md"] == plugin_folder / "effort-agents" / "low.md"
