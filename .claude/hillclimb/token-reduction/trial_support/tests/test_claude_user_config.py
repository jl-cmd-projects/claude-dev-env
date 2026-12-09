"""Check which Claude homes, opt-in file and adapter sources the Claude Code configuration digest reads."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

from trial_support import claude_user_config
from trial_support.config.user_config_constants import ALL_REPOSITORY_ADAPTER_SOURCES
from trial_support.definitions import TrialRunFatal
from trial_support.claude_user_config import (
    claude_config_digest,
    claude_config_files,
    live_claude_config_digest,
    managed_claude_home,
)


def _claude_home(home: Path) -> Path:
    (home / "hooks" / "session").mkdir(parents=True)
    (home / "skills" / "one").mkdir(parents=True)
    (home / "projects").mkdir()
    (home / "settings.json").write_text("{}\n", encoding="utf-8")
    (home / "hooks" / "session" / "start.py").write_text("print(1)\n", encoding="utf-8")
    (home / "skills" / "one" / "SKILL.md").write_text("# one\n", encoding="utf-8")
    (home / "projects" / "transcript.jsonl").write_text("{}\n", encoding="utf-8")
    return home


def _package_root(root: Path) -> Path:
    for each_relative in ALL_REPOSITORY_ADAPTER_SOURCES:
        (root / each_relative).parent.mkdir(parents=True, exist_ok=True)
        (root / each_relative).write_text("ADAPTER = 1\n", encoding="utf-8")
    return root


def should_read_the_account_home_the_opt_in_file_and_the_adapter_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE", raising=False)
    home = _claude_home(tmp_path / "home")
    (home / "unattended-adapter.json").write_text(
        '{"enabled": true}\n', encoding="utf-8"
    )
    all_names = [
        each_name
        for each_name, _ in claude_config_files(
            home, home, _package_root(tmp_path / "package")
        )
    ]
    assert all_names == [
        "account/hooks/session/start.py",
        "account/settings.json",
        "account/skills/one/SKILL.md",
        "account/unattended-adapter.json",
        "opt-in/unattended-adapter.json",
        *sorted(f"repository/{each_relative}" for each_relative in ALL_REPOSITORY_ADAPTER_SOURCES),
    ]


def should_read_the_child_account_home_and_only_the_broker_opt_in_from_the_runner_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE", raising=False)
    account_home = _claude_home(tmp_path / "account")
    managed_home = _claude_home(tmp_path / "managed")
    (account_home / "_shared" / "unattended-adapter").mkdir(parents=True)
    (account_home / "_shared" / "unattended-adapter" / "unattended.json").write_text("{}\n", encoding="utf-8")
    (account_home / "unattended-adapter.json").write_text('{"enabled": true}\n', encoding="utf-8")
    (managed_home / "unattended-adapter.json").write_text('{"enabled": false}\n', encoding="utf-8")
    package_root = _package_root(tmp_path / "package")
    all_paths = dict(claude_config_files(account_home, managed_home, package_root))
    assert all_paths["account/hooks/session/start.py"] == account_home / "hooks" / "session" / "start.py"
    assert all_paths["account/unattended-adapter.json"] == account_home / "unattended-adapter.json"
    assert all_paths["account/_shared/unattended-adapter/unattended.json"] == (
        account_home / "_shared" / "unattended-adapter" / "unattended.json"
    )
    assert all_paths["opt-in/unattended-adapter.json"] == managed_home / "unattended-adapter.json"
    assert not any(managed_home in each_path.parents for each_name, each_path in all_paths.items() if each_name != "opt-in/unattended-adapter.json")
    first_digest = claude_config_digest(account_home, managed_home, package_root, account_home / ".claude.json")
    (managed_home / "hooks" / "session" / "start.py").write_text("print(2)\n", encoding="utf-8")
    assert claude_config_digest(account_home, managed_home, package_root, account_home / ".claude.json") == first_digest
    (account_home / "hooks" / "session" / "start.py").write_text("print(2)\n", encoding="utf-8")
    assert claude_config_digest(account_home, managed_home, package_root, account_home / ".claude.json") != first_digest


def should_change_the_digest_when_the_opt_in_turns_on_and_only_then(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opt_in_path = tmp_path / "opt-in.json"
    monkeypatch.setenv("CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE", str(opt_in_path))
    home = _claude_home(tmp_path / "home")
    first_digest = claude_config_digest(home, home, _package_root(tmp_path / "package"), home / ".claude.json")
    (home / "projects" / "transcript.jsonl").write_text(
        '{"more": 1}\n', encoding="utf-8"
    )
    assert claude_config_digest(home, home, _package_root(tmp_path / "package"), home / ".claude.json") == first_digest
    opt_in_path.write_text('{"enabled": true}\n', encoding="utf-8")
    assert claude_config_digest(home, home, _package_root(tmp_path / "package"), home / ".claude.json") != first_digest


def should_use_the_configured_claude_home_or_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "configured"))
    assert managed_claude_home() == tmp_path / "configured"
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert managed_claude_home() == tmp_path / ".claude"


def _fake_broker(tmp_path: Path, all_accounts: list[dict[str, str]]) -> tuple[str, ...]:
    broker_script = tmp_path / "fake_broker.py"
    printed = json.dumps({"accounts": all_accounts})
    broker_script.write_text(
        "import sys\n"
        "assert sys.argv[1:] == ['accounts', '--product', 'claude'], sys.argv\n"
        f"sys.stdout.write({printed!r})\n",
        encoding="utf-8",
    )
    return (sys.executable, str(broker_script))


def should_digest_the_pinned_account_home_the_broker_lists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    account_home = _claude_home(tmp_path / "account")
    managed_home = _claude_home(tmp_path / "managed")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(managed_home))
    monkeypatch.setattr(claude_user_config, "PACKAGE_ROOT", _package_root(tmp_path / "package"))
    all_broker_words = _fake_broker(
        tmp_path, [{"name": "second", "home": str(account_home)}]
    )
    digest = hashlib.sha256(b"second").hexdigest()[:12]
    assert live_claude_config_digest(
        all_broker_words, digest, False
    ) == claude_config_digest(account_home, managed_home, _package_root(tmp_path / "package"), account_home / ".claude.json")
    assert live_claude_config_digest(all_broker_words, "0" * 12, False) is None
    assert live_claude_config_digest(all_broker_words, None, False) is None
    assert live_claude_config_digest(
        all_broker_words, None, True
    ) == claude_config_digest(managed_home, managed_home, _package_root(tmp_path / "package"), managed_home / ".claude.json")


def should_cover_every_file_of_the_unattended_adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE", raising=False)
    home = tmp_path / "home"
    package_root = tmp_path / "package"
    all_installed = (
        "unattended-adapter.json",
        "hooks/hooks_constants/unattended_session.py",
        "hooks/session/working_style_prompt.py",
        "hooks/blocking/open_tasks_stop_gate.py",
        "_shared/unattended-adapter/unattended.json",
        "_shared/unattended-adapter/scripts/unattended_adapter.py",
    )
    all_repository = (
        "_shared/unattended-adapter/unattended.json",
        "_shared/unattended-adapter/scripts/unattended_adapter.py",
        "_shared/unattended-adapter/scripts/process_command_line.py",
        "_shared/unattended-adapter/scripts/config/unattended_adapter_scripts_constants/unattended_adapter_constants.py",
        "scripts/account_broker_unattended.py",
        "scripts/dev_env_scripts_constants/account_broker_unattended_constants.py",
    )
    for each_root, all_relative in ((home, all_installed), (package_root, all_repository)):
        for each_relative in all_relative:
            (each_root / each_relative).parent.mkdir(parents=True, exist_ok=True)
            (each_root / each_relative).write_text("{}\n", encoding="utf-8")
    all_names = {each_name for each_name, _ in claude_config_files(home, home, package_root)}
    assert all_names == {
        *(f"account/{each_relative}" for each_relative in all_installed),
        "opt-in/unattended-adapter.json",
        *(f"repository/{each_relative}" for each_relative in all_repository),
    }
    first_digest = claude_config_digest(home, home, package_root, home / ".claude.json")
    (package_root / "_shared/unattended-adapter/scripts/unattended_adapter.py").write_text("LIMIT = 6\n", encoding="utf-8")
    assert claude_config_digest(home, home, package_root, home / ".claude.json") != first_digest


def should_refuse_a_digest_whose_repository_adapter_file_is_missing(tmp_path: Path) -> None:
    home = _claude_home(tmp_path / "home")
    package_root = _package_root(tmp_path / "package")
    (package_root / "_shared/unattended-adapter/unattended.json").unlink()
    with pytest.raises(TrialRunFatal, match="_shared/unattended-adapter/unattended.json"):
        claude_config_digest(home, home, package_root, home / ".claude.json")


def should_read_the_files_a_memory_file_imports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE", raising=False)
    home = tmp_path / ".claude"
    home.mkdir()
    (home / "CLAUDE.md").write_text("@../.agents/AGENTS.md\nWrite to @someone about it.\n", encoding="utf-8")
    (tmp_path / ".agents").mkdir()
    (tmp_path / ".agents" / "AGENTS.md").write_text("Rules.\n@extra/more.md\n", encoding="utf-8")
    (tmp_path / ".agents" / "extra").mkdir()
    (tmp_path / ".agents" / "extra" / "more.md").write_text("More rules.\n", encoding="utf-8")
    package_root = _package_root(tmp_path / "package")
    all_names = [each_name for each_name, _ in claude_config_files(home, home, package_root)]
    assert "account/CLAUDE.md@../.agents/AGENTS.md" in all_names
    assert "account/CLAUDE.md@../.agents/AGENTS.md@extra/more.md" in all_names
    assert not any("someone" in each_name for each_name in all_names)
    first_digest = claude_config_digest(home, home, package_root, home / ".claude.json")
    (tmp_path / ".agents" / "extra" / "more.md").write_text("Other rules.\n", encoding="utf-8")
    assert claude_config_digest(home, home, package_root, home / ".claude.json") != first_digest


def should_read_each_enabled_plugin_and_resolve_imports_from_a_linked_memory_file(tmp_path: Path) -> None:
    home = tmp_path / "profile"
    (home / "plugins").mkdir(parents=True)
    plugin_folder = tmp_path / "cache" / "tools" / "1.0.0"
    (plugin_folder / "hooks").mkdir(parents=True)
    (plugin_folder / "hooks" / "start.sh").write_text("echo start" + chr(10), encoding="utf-8")
    (home / "settings.json").write_text(
        json.dumps({"enabledPlugins": {"tools@market": True, "off@market": False}}), encoding="utf-8"
    )
    (home / "plugins" / "installed_plugins.json").write_text(
        json.dumps({"plugins": {"tools@market": [{"scope": "user", "installPath": str(plugin_folder)}]}}),
        encoding="utf-8",
    )
    package_root = _package_root(tmp_path / "package")
    all_names = [each_name for each_name, _ in claude_config_files(home, home, package_root)]
    assert "plugin/tools@market/hooks/start.sh" in all_names
    main_home = tmp_path / "main" / ".claude"
    main_home.mkdir(parents=True)
    (tmp_path / "main" / ".agents").mkdir()
    (tmp_path / "main" / ".agents" / "AGENTS.md").write_text("rules" + chr(10), encoding="utf-8")
    (main_home / "CLAUDE.md").write_text("@../.agents/AGENTS.md" + chr(10), encoding="utf-8")
    try:
        (home / "CLAUDE.md").symlink_to(main_home / "CLAUDE.md")
    except OSError:
        pytest.skip("this host cannot create a file link")
    all_linked_names = [each_name for each_name, _ in claude_config_files(home, home, package_root)]
    assert "account/CLAUDE.md@../.agents/AGENTS.md" in all_linked_names


def _write_installs(home: Path, all_installs: list[dict[str, str]]) -> None:
    (home / "plugins" / "installed_plugins.json").write_text(
        json.dumps({"version": 2, "plugins": {"tools@market": all_installs}}), encoding="utf-8"
    )


def should_read_only_the_user_install_of_a_plugin_once_whatever_project_installs_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE", raising=False)
    home = tmp_path / "profile"
    (home / "plugins").mkdir(parents=True)
    (home / "settings.json").write_text(json.dumps({"enabledPlugins": {"tools@market": True}}), encoding="utf-8")
    current_folder = tmp_path / "cache" / "tools" / "2.0.0"
    old_folder = tmp_path / "cache" / "tools" / "1.0.0"
    for each_folder, each_hook in ((current_folder, "start.sh"), (old_folder, "old.sh")):
        (each_folder / "hooks").mkdir(parents=True)
        (each_folder / "hooks" / each_hook).write_text("echo " + each_hook + chr(10), encoding="utf-8")
    user_install = {"scope": "user", "installPath": str(current_folder)}
    all_project_installs = [
        {"scope": "project", "projectPath": str(tmp_path / "first"), "installPath": str(current_folder)},
        {"scope": "local", "projectPath": str(tmp_path / "second"), "installPath": str(old_folder)},
        {"scope": "project", "projectPath": str(tmp_path / "third"), "installPath": str(old_folder)},
    ]
    _write_installs(home, [*all_project_installs, user_install, dict(user_install)])
    package_root = _package_root(tmp_path / "package")
    all_plugin_names = [
        each_name for each_name, _ in claude_config_files(home, home, package_root) if each_name.startswith("plugin/")
    ]
    assert all_plugin_names == ["plugin/tools@market/hooks/start.sh"]
    first_digest = claude_config_digest(home, home, package_root, home / ".claude.json")
    _write_installs(home, [user_install, all_project_installs[1]])
    assert claude_config_digest(home, home, package_root, home / ".claude.json") == first_digest
    (old_folder / "hooks" / "old.sh").unlink()
    assert claude_config_digest(home, home, package_root, home / ".claude.json") == first_digest
    (current_folder / "hooks" / "start.sh").write_text("echo changed" + chr(10), encoding="utf-8")
    assert claude_config_digest(home, home, package_root, home / ".claude.json") != first_digest


def should_read_each_program_a_settings_hook_command_names_outside_the_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE", raising=False)
    home = _claude_home(tmp_path / "account")
    hook_program = tmp_path / "main" / ".claude" / "bin" / "cde-hooks.exe"
    sync_script = tmp_path / "skill sync" / "sync_skills.py"
    allowed_script = tmp_path / "allowed" / "tool.py"
    for each_path in (hook_program, sync_script, allowed_script):
        each_path.parent.mkdir(parents=True)
        each_path.write_bytes(b"first" + bytes([10]))
    hook_command = {"type": "command", "command": f"{hook_program.as_posix()} claude SessionStart"}
    sync_command = {"type": "command", "command": f'python "{sync_script.as_posix()}"'}
    (home / "settings.json").write_text(
        json.dumps(
            {
                "hooks": {"SessionStart": [{"hooks": [hook_command, sync_command]}]},
                "permissions": {"allow": [f"Bash(python {allowed_script.as_posix()})"]},
            }
        ),
        encoding="utf-8",
    )
    package_root = _package_root(tmp_path / "package")
    all_paths = dict(claude_config_files(home, home, package_root))
    assert all_paths["account/hooks-named/" + hook_program.as_posix()] == hook_program
    assert all_paths["account/hooks-named/" + sync_script.as_posix()] == sync_script
    assert allowed_script not in all_paths.values()
    first_digest = claude_config_digest(home, home, package_root, home / ".claude.json")
    allowed_script.write_bytes(b"second" + bytes([10]))
    assert claude_config_digest(home, home, package_root, home / ".claude.json") == first_digest
    for each_path in (hook_program, sync_script):
        before_digest = claude_config_digest(home, home, package_root, home / ".claude.json")
        each_path.write_bytes(b"second" + bytes([10]))
        assert claude_config_digest(home, home, package_root, home / ".claude.json") != before_digest


def should_digest_the_user_mcp_servers_of_the_account_state_file_and_nothing_else_in_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE", str(tmp_path / "opt-in.json"))
    home = _claude_home(tmp_path / "home")
    package_root = _package_root(tmp_path / "package")
    state_path = home / ".claude.json"
    one_server = {"probe-one": {"command": "probe", "args": []}}
    state_path.write_text(json.dumps({"numStartups": 1, "mcpServers": one_server}), encoding="utf-8")
    first_digest = claude_config_digest(home, home, package_root, home / ".claude.json")
    state_path.write_text(json.dumps({"numStartups": 2, "mcpServers": one_server}), encoding="utf-8")
    assert claude_config_digest(home, home, package_root, home / ".claude.json") == first_digest
    two_servers = {**one_server, "probe-two": {"command": "probe", "args": ["2"]}}
    state_path.write_text(json.dumps({"numStartups": 2, "mcpServers": two_servers}), encoding="utf-8")
    assert claude_config_digest(home, home, package_root, home / ".claude.json") != first_digest


def should_digest_the_home_state_file_a_direct_child_loads_when_no_config_folder_is_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setenv("CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE", str(tmp_path / "opt-in.json"))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    claude_home = _claude_home(tmp_path / ".claude")
    one_server = {"probe-one": {"command": "probe", "args": []}}
    (claude_home / ".claude.json").write_text(json.dumps({"mcpServers": one_server}), encoding="utf-8")
    home_state = tmp_path / ".claude.json"
    home_state.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    first_digest = live_claude_config_digest((), None, True)
    home_state.write_text(json.dumps({"mcpServers": one_server}), encoding="utf-8")
    second_digest = live_claude_config_digest((), None, True)
    assert second_digest != first_digest
    (claude_home / ".claude.json").write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    assert live_claude_config_digest((), None, True) == second_digest
