"""Declarative setup search space and isolated candidate setup materializer."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from config.nightly_training_constants import (
    AGENTS_DIR_NAME,
    ALL_CORE_BUILT_IN_TOOLS,
    ALL_STRICT_MCP_CLI_FLAGS,
    COMMA_SEPARATOR,
    DEFAULT_MAX_TURNS,
    DOUBLE_NEWLINE_SEPARATOR,
    GIT_DIR_NAME,
    HOOK_SCRIPT_RE,
    JSON_INDENT,
    MODEL_OPUS,
)
from models import ReasoningEffort, SetupConfig


def _hook_id(event_name: str, command: str) -> str:
    match = HOOK_SCRIPT_RE.search(command)
    script_name = match.group(1) if match else command.strip().split()[0]
    return f"{event_name}:{script_name}"


def discover_inventory(repo_root: Path) -> dict[str, tuple[str, ...]]:
    """Enumerate all hooks, rules, skills, and local plugins in claude-dev-env.

    Args:
        repo_root: Path to the ``claude-dev-env`` repository root.

    Returns:
        Mapping from component kind to sorted tuple of discovered names.
    """
    pkg_root = repo_root / "packages" / "claude-dev-env"
    hooks_path = pkg_root / "hooks" / "hooks.json"
    hook_ids: list[str] = []
    if hooks_path.is_file():
        hooks_payload = json.loads(hooks_path.read_text(encoding="utf-8"))
        hooks_map = hooks_payload.get("hooks", hooks_payload)
        if isinstance(hooks_map, dict):
            for each_event_name, each_matchers in sorted(hooks_map.items()):
                if not isinstance(each_matchers, list):
                    continue
                for each_entry in each_matchers:
                    for each_hook in each_entry.get("hooks", []):
                        cmd = str(each_hook.get("command", ""))
                        if cmd:
                            hid = _hook_id(each_event_name, cmd)
                            if hid not in hook_ids:
                                hook_ids.append(hid)

    rules_dir = pkg_root / "rules"
    rules = (
        tuple(sorted(each_path.name for each_path in rules_dir.glob("*.md")))
        if rules_dir.is_dir()
        else ()
    )

    skills_dir = pkg_root / AGENTS_DIR_NAME / "skills"
    skills = (
        tuple(
            sorted(
                each_path.name
                for each_path in skills_dir.iterdir()
                if each_path.is_dir() and (each_path / "SKILL.md").is_file()
            )
        )
        if skills_dir.is_dir()
        else ()
    )

    packages_dir = repo_root / "packages"
    plugins: list[str] = []
    if packages_dir.is_dir():
        for each_child in sorted(packages_dir.iterdir()):
            if each_child.name == "claude-dev-env":
                continue
            if (each_child / ".claude-plugin" / "plugin.json").is_file():
                plugins.append(each_child.name)

    return {
        "hooks": tuple(hook_ids),
        "rules": rules,
        "skills": skills,
        "plugins": tuple(plugins),
    }


def current_default_setup(
    repo_root: Path,
    *,
    model: str = MODEL_OPUS,
    reasoning_effort: ReasoningEffort = "high",
) -> SetupConfig:
    """Snapshot today's full claude-dev-env setup as the primary baseline.

    Args:
        repo_root: Repository root holding installed components.
        model: Model identifier for the baseline.
        reasoning_effort: Reasoning effort level for the baseline.

    Returns:
        SetupConfig enabling all discovered hooks, rules, skills, and plugins.
    """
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
        max_turns=DEFAULT_MAX_TURNS,
    )


def bare_install_setup(
    *,
    model: str = MODEL_OPUS,
    reasoning_effort: ReasoningEffort = "high",
) -> SetupConfig:
    """Return the bare baseline with zero hooks, rules, skills, plugins, or MCP servers.

    Args:
        model: Model identifier for the bare baseline.
        reasoning_effort: Reasoning effort level for the bare baseline.

    Returns:
        Minimal SetupConfig with core built-in tools and no customizations.
    """
    return SetupConfig(
        name="bare-install",
        model=model,
        reasoning_effort=reasoning_effort,
        built_in_tools=ALL_CORE_BUILT_IN_TOOLS,
        mcp_servers="none",
        enabled_hooks=(),
        enabled_rules=(),
        enabled_skills=(),
        enabled_plugins=(),
        prompt_prefix="",
        setting_sources="",
        max_turns=DEFAULT_MAX_TURNS,
    )


def filter_hooks_json(
    all_hooks_spec: dict[str, object],
    all_enabled_hooks: set[str],
    *,
    plugin_root_replacement: str | None = None,
) -> dict[str, object]:
    """Return a hooks.json structure containing only enabled hook IDs.

    Args:
        all_hooks_spec: Decoded ``hooks.json`` mapping.
        all_enabled_hooks: Set of ``event:script`` hook IDs to retain.
        plugin_root_replacement: Optional path substituting ``${CLAUDE_PLUGIN_ROOT}``.

    Returns:
        Filtered ``hooks.json`` dictionary.
    """
    source_hooks = all_hooks_spec.get("hooks", all_hooks_spec)
    filtered_events: dict[str, list[dict[str, object]]] = {}
    if isinstance(source_hooks, dict):
        for each_event_name, each_matchers in source_hooks.items():
            if not isinstance(each_matchers, list):
                continue
            kept_matchers: list[dict[str, object]] = []
            for each_entry in each_matchers:
                kept_cmds: list[dict[str, object]] = []
                for each_hook in each_entry.get("hooks", []):
                    cmd = str(each_hook.get("command", ""))
                    if _hook_id(each_event_name, cmd) not in all_enabled_hooks:
                        continue
                    hook_copy = dict(each_hook)
                    if (
                        plugin_root_replacement is not None
                        and "${CLAUDE_PLUGIN_ROOT}" in cmd
                    ):
                        hook_copy["command"] = cmd.replace(
                            "${CLAUDE_PLUGIN_ROOT}", plugin_root_replacement
                        )
                    kept_cmds.append(hook_copy)
                if kept_cmds:
                    new_entry = dict(each_entry)
                    new_entry["hooks"] = kept_cmds
                    kept_matchers.append(new_entry)
            if kept_matchers:
                filtered_events[each_event_name] = kept_matchers
    return {
        "description": str(
            all_hooks_spec.get("description", "Filtered hooks for nightly training")
        ),
        "hooks": filtered_events,
    }


def _write_filtered_hooks(
    pkg_root: Path, plugin_root: Path, config: SetupConfig
) -> None:
    enabled_hooks = set(config.enabled_hooks)
    hooks_src = pkg_root / "hooks" / "hooks.json"
    if not (enabled_hooks and hooks_src.is_file()):
        return
    filtered = filter_hooks_json(
        json.loads(hooks_src.read_text(encoding="utf-8")),
        enabled_hooks,
        plugin_root_replacement=pkg_root.resolve().as_posix(),
    )
    plugin_hooks_out = plugin_root / "hooks"
    plugin_hooks_out.mkdir(parents=True, exist_ok=True)
    (plugin_hooks_out / "hooks.json").write_text(
        json.dumps(filtered, indent=JSON_INDENT) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _write_rules_prompt(
    pkg_root: Path, target_dir: Path, config: SetupConfig
) -> None:
    rules_src = pkg_root / "rules"
    if not (config.enabled_rules and rules_src.is_dir()):
        return
    rule_sections: list[str] = []
    for each_rule_name in config.enabled_rules:
        src_file = rules_src / each_rule_name
        if src_file.is_file():
            rule_body = src_file.read_text(encoding="utf-8").strip()
            rule_sections.append(f"# Rule: {each_rule_name}\n\n{rule_body}")
    if rule_sections:
        (target_dir / "rules_prompt.md").write_text(
            DOUBLE_NEWLINE_SEPARATOR.join(rule_sections) + "\n",
            encoding="utf-8",
            newline="\n",
        )


def _copy_enabled_skills(
    pkg_root: Path, plugin_root: Path, config: SetupConfig
) -> None:
    skills_src = pkg_root / AGENTS_DIR_NAME / "skills"
    if not (config.enabled_skills and skills_src.is_dir()):
        return
    plugin_skills_out = plugin_root / "skills"
    plugin_skills_out.mkdir(parents=True, exist_ok=True)
    for each_skill_name in config.enabled_skills:
        src_dir = skills_src / each_skill_name
        if src_dir.is_dir():
            shutil.copytree(src_dir, plugin_skills_out / each_skill_name)


def _copy_enabled_plugins(
    repo_root: Path, target_dir: Path, config: SetupConfig
) -> None:
    if not config.enabled_plugins:
        return
    plugins_out = target_dir / "plugins"
    plugins_out.mkdir(parents=True, exist_ok=True)
    for each_plugin_name in config.enabled_plugins:
        src_plugin = repo_root / "packages" / each_plugin_name
        if src_plugin.is_dir():
            shutil.copytree(
                src_plugin,
                plugins_out / each_plugin_name,
                ignore=shutil.ignore_patterns(
                    "node_modules", "__pycache__", GIT_DIR_NAME
                ),
            )


def materialize_setup(repo_root: Path, config: SetupConfig, target_dir: Path) -> Path:
    """Materialize a SetupConfig into an isolated candidate setup directory.

    Args:
        repo_root: Repository root holding source hooks, rules, skills, and plugins.
        config: Candidate SetupConfig to materialize.
        target_dir: Destination directory recreated for this setup.

    Returns:
        Path to the materialized setup directory.
    """
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    pkg_root = repo_root / "packages" / "claude-dev-env"
    plugin_root = target_dir / "plugin"
    plugin_manifest_dir = plugin_root / ".claude-plugin"
    plugin_manifest_dir.mkdir(parents=True, exist_ok=True)
    plugin_manifest = {
        "name": "cde-trial-setup",
        "version": "0.1.0",
        "description": "Materialized nightly training candidate",
    }
    (plugin_manifest_dir / "plugin.json").write_text(
        json.dumps(plugin_manifest, indent=JSON_INDENT) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    _write_filtered_hooks(pkg_root, plugin_root, config)
    _write_rules_prompt(pkg_root, target_dir, config)
    _copy_enabled_skills(pkg_root, plugin_root, config)
    _copy_enabled_plugins(repo_root, target_dir, config)

    (target_dir / "setup-config.json").write_text(
        json.dumps(config.to_dict(), indent=JSON_INDENT) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return target_dir


def build_claude_cli_args(
    config: SetupConfig,
    prompt: str,
    *,
    materialized_dir: Path | None = None,
) -> list[str]:
    """Build headless claude CLI arguments for a SetupConfig.

    Args:
        config: Candidate SetupConfig to encode as CLI flags.
        prompt: Task prompt passed to ``claude -p``.
        materialized_dir: Optional materialized setup directory for plugins and rules.

    Returns:
        Argument list starting with ``claude``.
    """
    full_prompt = f"{config.prompt_prefix}{prompt}" if config.prompt_prefix else prompt
    setting_sources = (
        config.setting_sources if config.setting_sources is not None else ""
    )
    cli_tokens = [
        "claude",
        "-p",
        full_prompt,
        "--output-format",
        "stream-json",
        "--verbose",
        "--dangerously-skip-permissions",
        "--model",
        config.model,
        "--effort",
        config.reasoning_effort,
        "--max-turns",
        str(config.max_turns),
        "--setting-sources",
        setting_sources,
    ]
    if config.built_in_tools is not None:
        cli_tokens.extend(["--tools", COMMA_SEPARATOR.join(config.built_in_tools)])
    if config.mcp_servers == "none":
        cli_tokens.extend(ALL_STRICT_MCP_CLI_FLAGS)
    if materialized_dir is not None:
        plugin_dir = materialized_dir / "plugin"
        if (plugin_dir / ".claude-plugin" / "plugin.json").is_file() and (
            config.enabled_hooks or config.enabled_skills
        ):
            cli_tokens.extend(["--plugin-dir", str(plugin_dir)])
        for each_plugin_name in config.enabled_plugins:
            sibling_dir = materialized_dir / "plugins" / each_plugin_name
            if sibling_dir.is_dir():
                cli_tokens.extend(["--plugin-dir", str(sibling_dir)])
        rules_prompt = materialized_dir / "rules_prompt.md"
        if rules_prompt.is_file():
            cli_tokens.extend(["--append-system-prompt-file", str(rules_prompt)])
    return cli_tokens
