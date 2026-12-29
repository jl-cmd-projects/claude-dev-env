"""Declarative setup search space and isolated CLAUDE_CONFIG_DIR materializer."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from models import SetupConfig

HOOK_SCRIPT_RE = re.compile(r"([A-Za-z0-9_.-]+\.(?:py|mjs|js|sh|ts))")


def _hook_id(event_name: str, command: str) -> str:
    match = HOOK_SCRIPT_RE.search(command)
    script_name = match.group(1) if match else command.strip().split()[0]
    return f"{event_name}:{script_name}"


def discover_inventory(repo_root: Path) -> dict[str, tuple[str, ...]]:
    """Enumerate all hooks, rules, skills, and local plugins in claude-dev-env."""
    pkg_root = repo_root / "packages" / "claude-dev-env"
    hooks_path = pkg_root / "hooks" / "hooks.json"
    hook_ids: list[str] = []
    if hooks_path.is_file():
        data = json.loads(hooks_path.read_text(encoding="utf-8"))
        hooks_map = data.get("hooks", data)
        if isinstance(hooks_map, dict):
            for event_name, matchers in sorted(hooks_map.items()):
                if not isinstance(matchers, list):
                    continue
                for entry in matchers:
                    for hook in entry.get("hooks", []):
                        cmd = str(hook.get("command", ""))
                        if cmd:
                            hid = _hook_id(event_name, cmd)
                            if hid not in hook_ids:
                                hook_ids.append(hid)

    rules_dir = pkg_root / "rules"
    rules = tuple(sorted(p.name for p in rules_dir.glob("*.md"))) if rules_dir.is_dir() else ()

    skills_dir = pkg_root / ".agents" / "skills"
    skills = (
        tuple(sorted(p.name for p in skills_dir.iterdir() if p.is_dir() and (p / "SKILL.md").is_file()))
        if skills_dir.is_dir()
        else ()
    )

    packages_dir = repo_root / "packages"
    plugins: list[str] = []
    if packages_dir.is_dir():
        for child in sorted(packages_dir.iterdir()):
            if child.name == "claude-dev-env":
                continue
            if (child / ".claude-plugin" / "plugin.json").is_file():
                plugins.append(child.name)

    return {
        "hooks": tuple(hook_ids),
        "rules": rules,
        "skills": skills,
        "plugins": tuple(plugins),
    }


def current_default_setup(
    repo_root: Path,
    *,
    model: str = "claude-opus-5-5",
    reasoning_effort: str = "high",
) -> SetupConfig:
    """Snapshot today's full claude-dev-env setup as the primary baseline."""
    inv = discover_inventory(repo_root)
    return SetupConfig(
        name="current-default",
        model=model,
        reasoning_effort=reasoning_effort,
        built_in_tools=None,
        mcp_servers="default",
        enabled_hooks=inv["hooks"],
        enabled_rules=inv["rules"],
        enabled_skills=inv["skills"],
        enabled_plugins=inv["plugins"],
        prompt_prefix="",
        setting_sources=None,
        max_turns=40,
    )


def bare_install_setup(
    *,
    model: str = "claude-opus-5-5",
    reasoning_effort: str = "high",
) -> SetupConfig:
    """Return the bare baseline with zero hooks, rules, skills, plugins, or MCP servers."""
    return SetupConfig(
        name="bare-install",
        model=model,
        reasoning_effort=reasoning_effort,
        built_in_tools=("Read", "Edit", "Write", "Glob", "Grep", "Bash"),
        mcp_servers="none",
        enabled_hooks=(),
        enabled_rules=(),
        enabled_skills=(),
        enabled_plugins=(),
        prompt_prefix="",
        setting_sources="",
        max_turns=40,
    )


def filter_hooks_json(hooks_data: dict[str, object], enabled_hooks: set[str]) -> dict[str, object]:
    """Return a hooks.json structure containing only enabled hook IDs."""
    source_hooks = hooks_data.get("hooks", hooks_data)
    filtered_events: dict[str, list[dict[str, object]]] = {}
    if isinstance(source_hooks, dict):
        for event_name, matchers in source_hooks.items():
            if not isinstance(matchers, list):
                continue
            kept_matchers: list[dict[str, object]] = []
            for entry in matchers:
                kept_cmds = [
                    hook
                    for hook in entry.get("hooks", [])
                    if _hook_id(event_name, str(hook.get("command", ""))) in enabled_hooks
                ]
                if kept_cmds:
                    new_entry = dict(entry)
                    new_entry["hooks"] = kept_cmds
                    kept_matchers.append(new_entry)
            if kept_matchers:
                filtered_events[event_name] = kept_matchers
    return {
        "description": str(hooks_data.get("description", "Filtered hooks for nightly training")),
        "hooks": filtered_events,
    }


def materialize_setup(repo_root: Path, config: SetupConfig, target_dir: Path) -> Path:
    """Materialize a SetupConfig into an isolated CLAUDE_CONFIG_DIR."""
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    pkg_root = repo_root / "packages" / "claude-dev-env"
    enabled_hooks = set(config.enabled_hooks)
    hooks_src = pkg_root / "hooks" / "hooks.json"
    if enabled_hooks and hooks_src.is_file():
        filtered = filter_hooks_json(json.loads(hooks_src.read_text(encoding="utf-8")), enabled_hooks)
        hooks_out = target_dir / "hooks"
        hooks_out.mkdir(parents=True, exist_ok=True)
        (hooks_out / "hooks.json").write_text(json.dumps(filtered, indent=2) + "\n", encoding="utf-8")

    rules_src = pkg_root / "rules"
    if config.enabled_rules and rules_src.is_dir():
        rules_out = target_dir / "rules"
        rules_out.mkdir(parents=True, exist_ok=True)
        for rule_name in config.enabled_rules:
            src_file = rules_src / rule_name
            if src_file.is_file():
                shutil.copy2(src_file, rules_out / rule_name)

    skills_src = pkg_root / ".agents" / "skills"
    if config.enabled_skills and skills_src.is_dir():
        skills_out = target_dir / "skills"
        skills_out.mkdir(parents=True, exist_ok=True)
        for skill_name in config.enabled_skills:
            src_dir = skills_src / skill_name
            if src_dir.is_dir():
                shutil.copytree(src_dir, skills_out / skill_name)

    plugins_out = target_dir / "plugins"
    if config.enabled_plugins:
        plugins_out.mkdir(parents=True, exist_ok=True)
        for plugin_name in config.enabled_plugins:
            src_plugin = repo_root / "packages" / plugin_name
            if src_plugin.is_dir():
                shutil.copytree(
                    src_plugin,
                    plugins_out / plugin_name,
                    ignore=shutil.ignore_patterns("node_modules", "__pycache__", ".git"),
                )

    (target_dir / "setup-config.json").write_text(
        json.dumps(config.to_dict(), indent=2) + "\n",
        encoding="utf-8",
    )
    return target_dir


def build_claude_cli_args(config: SetupConfig, prompt: str) -> list[str]:
    """Build headless claude CLI arguments for a SetupConfig."""
    full_prompt = f"{config.prompt_prefix}{prompt}" if config.prompt_prefix else prompt
    args = [
        "claude",
        "-p",
        full_prompt,
        "--output-format",
        "stream-json",
        "--verbose",
        "--model",
        config.model,
        "--effort",
        config.reasoning_effort,
        "--max-turns",
        str(config.max_turns),
    ]
    if config.built_in_tools is not None:
        args.extend(["--tools", ",".join(config.built_in_tools)])
    if config.mcp_servers == "none":
        args.extend(["--mcp-config", '{"mcpServers":{}}', "--strict-mcp-config"])
    if config.setting_sources is not None:
        args.extend(["--setting-sources", config.setting_sources])
    return args
