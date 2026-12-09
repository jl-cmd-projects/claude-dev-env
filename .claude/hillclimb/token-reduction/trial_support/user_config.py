"""Digest the user-level configuration a harness CLI loads, and read the CLI's version, for each trial's provenance.

A trial records only the first 12 hex digits of the digest, never a path, a
file name or a byte of the files. The digest frames each file's path relative
to the home (``provenance.framed_sha256``), so it changes when a file is added,
removed, renamed or edited::

    codex  (the Codex home the trial ran under)
        config.toml, AGENTS.md, AGENTS.override.md, hooks.json,
        every file under hooks/, rules/, agents/, memories/ and memories_v2/memories/,
        each file config.toml names in model_instructions_file or
        experimental_compact_prompt_file (named config-named/<key>),
        each existing script a hooks.json command names by path (named hooks-named/<path>),
        every skill file under skills/ and ~/.agents/skills/, the latter named
        user-home/.agents/skills/...,
        and for each plugin config.toml enables ([plugins."<name>@<marketplace>"]
        enabled = true), in every version folder under
        plugins/cache/<marketplace>/<name>/: .codex-plugin/plugin.json, .mcp.json,
        .app.json, every skill file under skills/, every file under hooks/, the
        hooks file plugin.json names, and each script its hooks name by path
    claude (the Claude home a trial runs under: CLAUDE_CONFIG_DIR, or ~/.claude)
        settings.json, CLAUDE.md, AGENTS.md, unattended-adapter.json,
        every file under hooks/, rules/, agents/, commands/, output-styles/ and _shared/unattended-adapter/,
        every skill file under skills/,
        each existing program or script a command under the "hooks" key of settings.json
        names by path (named hooks-named/<path>), such as a hook binary in another home
    agy    (~/.gemini)
        GEMINI.md, settings.json, config/hooks.json, config/config.json,
        each existing script a config/hooks.json command names by path (named hooks-named/<path>),
        settings.json of each Claude home a config/hooks.json command passes with --claude-home
        (named claude-home/settings.json) and each script its hooks name (named claude-home-named/<path>),
        mcp_config.json, antigravity-cli/settings.json,
        antigravity-cli/GEMINI.md, antigravity-cli/AGENTS.md,
        every file under antigravity-cli/agents/, antigravity-cli/rules/,
        antigravity-cli/mcp/ and config/plugins/,
        every skill file under antigravity-cli/skills/ and skills/

Two files count by the part the CLI reads, so a write the trial never sees
leaves the digest unchanged. Codex's ``config.toml`` counts as its parsed
table without the ``projects`` entries that trust another folder: an entry
counts only when it names the temporary folder or a folder above it, where
the trial's workspace is made. A Claude home's ``settings.json`` that an
Antigravity bridge reads counts as its ``hooks`` member, the only part the
bridge runs, and only the scripts those hooks name count beside it. A file
of either kind that does not parse counts by its bytes.

A Codex plugin file counts under its plugin's name without the version
folder, and its ``.codex-plugin/plugin.json`` without the ``version`` member,
so a plugin update that only moves the same files to a new version folder
leaves the digest unchanged. When two version folders hold a file of one
name, the highest version counts, compared part by part as numbers.

A skill file is a ``SKILL.md``, or the ``agents/openai.yaml`` beside one, whose
policy decides whether Codex puts the skill in the model context.

A missing file or folder adds nothing. A linked folder is read where it
points, at any depth. A plugin sync links skill folders into
``~/.agents/skills`` this way. A folder reached twice is read once.
``__pycache__`` folders and hidden folders below a tree's root are left out,
as Codex skips them when it finds skills, except ``.system``, the folder of
Codex's own skills under ``skills/``. A ``config.toml`` that does not parse
enables no plugin; its bytes still count.

The CLI version is the first line ``<cli> --version`` prints. It is None when
the CLI is not on ``PATH``, cannot start, exits non-zero, times out or prints
nothing.
"""

from __future__ import annotations

import hashlib
import json
import os
import tomllib
import shutil
import subprocess
import tempfile
from pathlib import Path

from token_table_support.config.constants import TEXT_ENCODING
from trial_support.config.user_config_constants import (
    ACCOUNT_DIGEST_PREFIX_LENGTH,
    ALL_CODEX_SHARED_SKILL_TREES,
    ALL_USER_CONFIG_LAYOUT_BY_CLI,
    ANTIGRAVITY_CLI_NAME,
    ANTIGRAVITY_HOOKS_FILE_NAME,
    ANTIGRAVITY_USER_HOME_NAME,
    BROKER_ACCOUNT_HOME_KEY,
    BROKER_ACCOUNT_NAME_KEY,
    BROKER_ACCOUNTS_ACTION,
    BROKER_ACCOUNTS_KEY,
    BROKER_ACCOUNTS_TIMEOUT_SECONDS,
    BROKER_PRODUCT_FLAG,
    CLI_VERSION_FLAG,
    CLI_VERSION_TIMEOUT_SECONDS,
    CODEX_CLI_NAME,
    ALL_CODEX_CONFIG_FILE_KEYS,
    ALL_CODEX_PLUGIN_MANIFEST_FILES,
    ALL_PLUGIN_COMPONENT_KEYS,
    ALL_PLUGIN_CONFIG_TREES,
    ALL_PLUGIN_MANIFEST_FILES,
    CLAUDE_PLUGIN_MANIFEST_PATH,
    PLUGIN_SKILL_COMPONENT_KEY,
    CODEX_CONFIG_NAMED_FILE_PREFIX,
    CODEX_HOOKS_FILE_NAME,
    ALL_HOOK_SCRIPT_SUFFIXES,
    ALL_PLUGIN_ROOT_PLACEHOLDERS,
    HOOKS_NAMED_FILE_PREFIX,
    CLAUDE_HOME_FLAG_PATTERN,
    CLAUDE_HOME_FILE_PREFIX,
    CLAUDE_HOME_NAMED_FILE_PREFIX,
    CLAUDE_CODE_CLI,
    CLAUDE_SETTINGS_FILE_NAME,
    CLAUDE_SETTINGS_HOOKS_KEY,
    CODEX_PLUGIN_HOOK_TREE,
    CODEX_PLUGIN_HOOKS_KEY,
    CODEX_PLUGIN_MANIFEST_PATH,
    CODEX_PLUGIN_VERSION_FOLDER_LABEL,
    CODEX_PLUGIN_VERSION_FOLDER_PATTERN,
    CODEX_PLUGIN_VERSION_KEY,
    VERSION_PART_SEPARATOR,
    PLUGIN_NAMED_FILE_SEGMENT,
    PLUGIN_SKILL_TREE,
    HOOK_COMMAND_PATH_PATTERN,
    QUOTED_HOOK_PATH_PATTERN,
    USER_HOME_PATH_PREFIX,
    ALL_LOADED_HIDDEN_FOLDER_NAMES,
    CODEX_CONFIG_FILE_NAME,
    CODEX_PLUGIN_CACHE_PATH,
    CODEX_PLUGIN_ENABLED_KEY,
    CODEX_PLUGIN_NAME_SEPARATOR,
    CODEX_PLUGIN_SKILL_TREE,
    CODEX_PLUGINS_TABLE_KEY,
    CODEX_PROJECTS_TABLE_KEY,
    PATH_SEPARATOR,
    WINDOWS_PATH_SEPARATOR,
    HIDDEN_NAME_PREFIX,
    NO_ROSTER_ACCOUNT_NAME,
    PYCACHE_DIRECTORY_NAME,
    SKILL_AGENT_FILE_NAME,
    SKILL_AGENT_FOLDER_NAME,
    SKILL_FILE_NAME,
    USER_CONFIG_DIGEST_LENGTH,
    USER_HOME_FILE_PREFIX,
)
from trial_support.provenance import framed_sha256


def _is_skill_file(path: Path) -> bool:
    return path.name == SKILL_FILE_NAME or (
        path.name == SKILL_AGENT_FILE_NAME
        and path.parent.name == SKILL_AGENT_FOLDER_NAME
        and (path.parent.parent / SKILL_FILE_NAME).is_file()
    )


def _tree_files(home: Path, tree_name: str, is_skill_only: bool) -> list[tuple[str, Path]]:
    tree_root = home / tree_name
    if not tree_root.is_dir():
        return []
    all_files: list[tuple[str, Path]] = []
    all_read_directories: set[Path] = set()
    for each_directory, each_child_names, each_file_names in os.walk(tree_root, followlinks=True):
        directory_path = Path(each_directory)
        resolved_directory = directory_path.resolve()
        if resolved_directory in all_read_directories:
            each_child_names.clear()
            continue
        all_read_directories.add(resolved_directory)
        each_child_names[:] = [
            each_name
            for each_name in each_child_names
            if each_name != PYCACHE_DIRECTORY_NAME
            and (not each_name.startswith(HIDDEN_NAME_PREFIX) or each_name in ALL_LOADED_HIDDEN_FOLDER_NAMES)
        ]
        for each_file_name in each_file_names:
            each_path = directory_path / each_file_name
            if (is_skill_only and not _is_skill_file(each_path)) or not each_path.is_file():
                continue
            all_files.append((f"{tree_name}/{each_path.relative_to(tree_root).as_posix()}", each_path))
    return all_files


def _codex_config(home: Path) -> dict[str, object]:
    try:
        return tomllib.loads((home / CODEX_CONFIG_FILE_NAME).read_bytes().decode(TEXT_ENCODING))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return {}


def _codex_config_named_files(home: Path) -> list[tuple[str, Path]]:
    all_config = _codex_config(home)
    all_files: list[tuple[str, Path]] = []
    for each_key in ALL_CODEX_CONFIG_FILE_KEYS:
        named_text = all_config.get(each_key)
        if not isinstance(named_text, str) or not named_text:
            continue
        named_path = (
            Path.home() / named_text.removeprefix(USER_HOME_PATH_PREFIX)
            if named_text.startswith(USER_HOME_PATH_PREFIX)
            else home / named_text
        )
        if named_path.is_file():
            all_files.append((CODEX_CONFIG_NAMED_FILE_PREFIX + each_key, named_path))
    return all_files


def _json_strings(json_node: object) -> list[str]:
    if isinstance(json_node, str):
        return [json_node]
    if isinstance(json_node, dict):
        return [each_text for each_member in json_node.values() for each_text in _json_strings(each_member)]
    if isinstance(json_node, list):
        return [each_text for each_member in json_node for each_text in _json_strings(each_member)]
    return []


def _json_file_strings(json_path: Path) -> list[str]:
    try:
        return _json_strings(json.loads(json_path.read_bytes().decode(TEXT_ENCODING)))
    except (OSError, UnicodeDecodeError, ValueError):
        return []


def _json_object(json_path: Path) -> dict[str, object]:
    try:
        decoded = json.loads(json_path.read_bytes().decode(TEXT_ENCODING))
    except (OSError, UnicodeDecodeError, ValueError):
        return {}
    return decoded if isinstance(decoded, dict) else {}


def _json_member_strings(json_path: Path, member_key: str) -> list[str]:
    return _json_strings(_json_object(json_path).get(member_key))


def _named_scripts(all_texts: list[str], plugin_root: Path | None) -> list[tuple[str, Path]]:
    all_named_paths: set[str] = set()
    for each_text in all_texts:
        command_text = each_text
        for each_placeholder in ALL_PLUGIN_ROOT_PLACEHOLDERS:
            if plugin_root is not None:
                command_text = command_text.replace(each_placeholder, plugin_root.as_posix())
        all_named_paths.update(HOOK_COMMAND_PATH_PATTERN.findall(command_text))
        all_named_paths.update(QUOTED_HOOK_PATH_PATTERN.findall(command_text))
    all_scripts: list[tuple[str, Path]] = []
    for each_named in sorted(all_named_paths):
        if not each_named.casefold().endswith(ALL_HOOK_SCRIPT_SUFFIXES):
            continue
        named_path = (
            Path.home() / each_named.removeprefix(USER_HOME_PATH_PREFIX)
            if each_named.startswith(USER_HOME_PATH_PREFIX)
            else Path(each_named)
        )
        if named_path.is_file():
            all_scripts.append((each_named, named_path))
    return all_scripts


def _hook_named_files(home: Path, hooks_file_name: str, member_key: str | None = None) -> list[tuple[str, Path]]:
    all_texts = (
        _json_file_strings(home / hooks_file_name)
        if member_key is None
        else _json_member_strings(home / hooks_file_name, member_key)
    )
    return [(HOOKS_NAMED_FILE_PREFIX + each_named, each_path) for each_named, each_path in _named_scripts(all_texts, None)]


def _bridged_claude_files(home: Path) -> list[tuple[str, Path]]:
    all_claude_homes = {
        Path(quoted or bare)
        for each_text in _json_file_strings(home / ANTIGRAVITY_HOOKS_FILE_NAME)
        for quoted, bare in CLAUDE_HOME_FLAG_PATTERN.findall(each_text)
    }
    all_files: list[tuple[str, Path]] = []
    for each_claude_home in sorted(all_claude_homes):
        settings_path = each_claude_home / CLAUDE_SETTINGS_FILE_NAME
        if not settings_path.is_file():
            continue
        all_files.append((CLAUDE_HOME_FILE_PREFIX + CLAUDE_SETTINGS_FILE_NAME, settings_path))
        all_files.extend(
            (CLAUDE_HOME_NAMED_FILE_PREFIX + each_named, each_path)
            for each_named, each_path in _named_scripts(
                _json_member_strings(settings_path, CLAUDE_SETTINGS_HOOKS_KEY), None
            )
        )
    return all_files


def _plugin_hook_files(version_folder: Path, version_name: str) -> list[tuple[str, Path]]:
    all_files = [
        (f"{version_name}/{each_name}", each_path)
        for each_name, each_path in _tree_files(version_folder, CODEX_PLUGIN_HOOK_TREE, False)
    ]
    all_texts = _json_file_strings(version_folder / CODEX_PLUGIN_MANIFEST_PATH)
    try:
        declared_hooks = json.loads(
            (version_folder / CODEX_PLUGIN_MANIFEST_PATH).read_bytes().decode(TEXT_ENCODING)
        ).get(CODEX_PLUGIN_HOOKS_KEY)
    except (OSError, UnicodeDecodeError, ValueError, AttributeError):
        declared_hooks = None
    if isinstance(declared_hooks, str) and (version_folder / declared_hooks).is_file():
        declared_path = version_folder / declared_hooks
        all_files.append((f"{version_name}/{declared_path.relative_to(version_folder).as_posix()}", declared_path))
        all_texts.extend(_json_file_strings(declared_path))
    for each_named, each_path in _named_scripts(all_texts, version_folder):
        if each_path.resolve().is_relative_to(version_folder.resolve()):
            relative_name = each_path.resolve().relative_to(version_folder.resolve()).as_posix()
            all_files.append((f"{version_name}/{relative_name}", each_path))
        else:
            all_files.append((f"{version_name}/{PLUGIN_NAMED_FILE_SEGMENT}{each_named}", each_path))
    return all_files


def _enabled_codex_plugins(home: Path) -> list[tuple[str, str]]:
    all_plugins = _codex_config(home).get(CODEX_PLUGINS_TABLE_KEY)
    if not isinstance(all_plugins, dict):
        return []
    return sorted(
        tuple(each_key.rsplit(CODEX_PLUGIN_NAME_SEPARATOR, 1))
        for each_key, each_table in all_plugins.items()
        if CODEX_PLUGIN_NAME_SEPARATOR in each_key
        and isinstance(each_table, dict)
        and each_table.get(CODEX_PLUGIN_ENABLED_KEY) is True
    )


def _codex_plugin_files(home: Path) -> list[tuple[str, Path]]:
    """Return the manifest and skill files of every plugin the Codex home's ``config.toml`` enables.

    ::

        [plugins."documents@openai-primary-runtime"] enabled = true
            -> plugins/cache/openai-primary-runtime/documents/<version>/.codex-plugin/plugin.json,
               .../<version>/skills/documents/SKILL.md, ...
        enabled = false, or no such table                 -> nothing

    Args:
        home: The Codex home the trial ran under.

    Returns:
        ``(home-relative name, path)`` pairs sorted by name.
    """
    all_files: list[tuple[str, Path]] = []
    for each_plugin_name, each_marketplace in _enabled_codex_plugins(home):
        plugin_root = home / CODEX_PLUGIN_CACHE_PATH / each_marketplace / each_plugin_name
        if not plugin_root.is_dir():
            continue
        for each_version in sorted(each_path for each_path in plugin_root.iterdir() if each_path.is_dir()):
            version_name = each_version.relative_to(home).as_posix()
            all_files.extend(
                (f"{version_name}/{each_manifest}", each_version / each_manifest)
                for each_manifest in ALL_CODEX_PLUGIN_MANIFEST_FILES
                if (each_version / each_manifest).is_file()
            )
            all_files.extend(
                (f"{version_name}/{each_name}", each_path)
                for each_name, each_path in _tree_files(each_version, CODEX_PLUGIN_SKILL_TREE, True)
            )
            all_files.extend(_plugin_hook_files(each_version, version_name))
    return sorted(dict(all_files).items())


def _declared_component_files(plugin_folder: Path) -> list[tuple[str, Path]]:
    plugin_root = plugin_folder.resolve()
    all_manifest = _json_object(plugin_folder / CLAUDE_PLUGIN_MANIFEST_PATH)
    all_files: list[tuple[str, Path]] = []
    for each_key in ALL_PLUGIN_COMPONENT_KEYS:
        declared = all_manifest.get(each_key)
        all_declared = [declared] if isinstance(declared, str) else declared if isinstance(declared, list) else []
        for each_text in all_declared:
            if not isinstance(each_text, str):
                continue
            declared_path = (plugin_folder / each_text).resolve()
            if not declared_path.is_relative_to(plugin_root) or declared_path == plugin_root:
                continue
            relative_name = declared_path.relative_to(plugin_root).as_posix()
            if declared_path.is_file():
                all_files.append((relative_name, plugin_folder / relative_name))
            elif declared_path.is_dir():
                all_files.extend(_tree_files(plugin_folder, relative_name, each_key == PLUGIN_SKILL_COMPONENT_KEY))
    return all_files


def plugin_folder_files(plugin_folder: Path) -> list[tuple[str, Path]]:
    """Return the files of one installed plugin folder that shape a session, with folder-relative names.

    ::

        <folder>/.claude-plugin/plugin.json, <folder>/.mcp.json   -> listed
        every file under hooks/, agents/, commands/, output-styles/ -> listed
        every skill file under skills/                            -> listed
        a file plugin.json names in agents, commands, hooks,
        outputStyles, skills, mcpServers or lspServers            -> listed
        every file under a folder those fields name (every skill
        file under one ``skills`` names)                          -> listed
        such a path outside the folder or naming the folder
        itself, or an inline object                               -> left out
        assets/icon.png, node_modules/...                         -> left out

    A field holds one path or a list of paths, relative to the folder, such as
    ``"agents": ["./effort-agents/effort-low.md", ...]``. A path that is
    missing or resolves outside the folder adds nothing.

    Args:
        plugin_folder: The plugin's install folder.

    Returns:
        ``(relative name, path)`` pairs sorted by name.
    """
    all_files = [
        (each_name, plugin_folder / each_name)
        for each_name in ALL_PLUGIN_MANIFEST_FILES
        if (plugin_folder / each_name).is_file()
    ]
    for each_tree_name in ALL_PLUGIN_CONFIG_TREES:
        all_files.extend(_tree_files(plugin_folder, each_tree_name, False))
    all_files.extend(_tree_files(plugin_folder, PLUGIN_SKILL_TREE, True))
    all_files.extend(_declared_component_files(plugin_folder))
    return sorted(dict(all_files).items())


def user_config_files(cli: str, home: Path) -> list[tuple[str, Path]]:
    """Return the user-level configuration files a CLI loads from a home, with their home-relative names.

    Args:
        cli: ``codex``, ``agy`` or ``claude``.
        home: The Codex home the trial ran under, ``~/.gemini`` for ``agy``,
            or the Claude home for ``claude``.

    Returns:
        ``(relative name, path)`` pairs sorted by name.
    """
    all_file_names, all_tree_names, all_skill_tree_names = ALL_USER_CONFIG_LAYOUT_BY_CLI[cli]
    all_files = [(each_name, home / each_name) for each_name in all_file_names if (home / each_name).is_file()]
    for each_tree_name in all_tree_names:
        all_files.extend(_tree_files(home, each_tree_name, False))
    for each_tree_name in all_skill_tree_names:
        all_files.extend(_tree_files(home, each_tree_name, True))
    if cli == CODEX_CLI_NAME:
        all_files.extend(_codex_plugin_files(home))
        all_files.extend(_codex_config_named_files(home))
        all_files.extend(_hook_named_files(home, CODEX_HOOKS_FILE_NAME))
    elif cli == CLAUDE_CODE_CLI:
        all_files.extend(_hook_named_files(home, CLAUDE_SETTINGS_FILE_NAME, CLAUDE_SETTINGS_HOOKS_KEY))
    else:
        all_files.extend(_hook_named_files(home, ANTIGRAVITY_HOOKS_FILE_NAME))
        all_files.extend(_bridged_claude_files(home))
    return sorted(all_files)


def shared_config_files(cli: str, user_home: Path) -> list[tuple[str, Path]]:
    """Return the configuration files a CLI loads from the user's own home, outside its home folder.

    Args:
        cli: ``codex`` or ``agy``.
        user_home: The user's home folder.

    Returns:
        For ``codex``, every skill file under ``~/.agents/skills`` (each
        ``SKILL.md`` and the ``agents/openai.yaml`` beside one), named
        ``user-home/.agents/skills/...``; nothing for ``agy``.
    """
    all_tree_names = ALL_CODEX_SHARED_SKILL_TREES if cli == CODEX_CLI_NAME else ()
    return sorted(
        (USER_HOME_FILE_PREFIX + each_name, each_path)
        for each_tree_name in all_tree_names
        for each_name, each_path in _tree_files(user_home, each_tree_name, True)
    )


def _trusts_trial_workspaces(project_text: str) -> bool:
    project_folder = project_text.replace(WINDOWS_PATH_SEPARATOR, PATH_SEPARATOR).rstrip(PATH_SEPARATOR).casefold()
    temporary_path = Path(tempfile.gettempdir())
    return any(
        each_folder == project_folder or each_folder.startswith(project_folder + PATH_SEPARATOR)
        for each_folder in {
            each_path.as_posix().rstrip(PATH_SEPARATOR).casefold()
            for each_path in (temporary_path, temporary_path.resolve())
        }
    )


def _canonical_json_bytes(json_node: object) -> bytes:
    return json.dumps(json_node, sort_keys=True, ensure_ascii=False, default=str).encode(TEXT_ENCODING)


def _codex_config_bytes(config_path: Path) -> bytes:
    raw_bytes = config_path.read_bytes()
    try:
        all_config = tomllib.loads(raw_bytes.decode(TEXT_ENCODING))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        return raw_bytes
    all_projects = all_config.pop(CODEX_PROJECTS_TABLE_KEY, None)
    if isinstance(all_projects, dict):
        all_projects = {
            each_folder: each_entry
            for each_folder, each_entry in all_projects.items()
            if _trusts_trial_workspaces(each_folder)
        }
    if all_projects:
        all_config[CODEX_PROJECTS_TABLE_KEY] = all_projects
    return _canonical_json_bytes(all_config)


def _bridged_settings_bytes(settings_path: Path) -> bytes:
    raw_bytes = settings_path.read_bytes()
    try:
        decoded = json.loads(raw_bytes.decode(TEXT_ENCODING))
    except (UnicodeDecodeError, ValueError):
        return raw_bytes
    if not isinstance(decoded, dict):
        return raw_bytes
    return _canonical_json_bytes(decoded.get(CLAUDE_SETTINGS_HOOKS_KEY))


def _plugin_manifest_bytes(manifest_path: Path) -> bytes:
    raw_bytes = manifest_path.read_bytes()
    try:
        decoded = json.loads(raw_bytes.decode(TEXT_ENCODING))
    except (UnicodeDecodeError, ValueError):
        return raw_bytes
    if not isinstance(decoded, dict):
        return raw_bytes
    decoded.pop(CODEX_PLUGIN_VERSION_KEY, None)
    return _canonical_json_bytes(decoded)


def _digest_name(cli: str, name: str) -> str:
    if cli != CODEX_CLI_NAME:
        return name
    return CODEX_PLUGIN_VERSION_FOLDER_PATTERN.sub(CODEX_PLUGIN_VERSION_FOLDER_LABEL, name)


def _version_order(cli: str, name: str) -> tuple[tuple[int, int | str], ...]:
    if cli != CODEX_CLI_NAME:
        return ()
    folder_match = CODEX_PLUGIN_VERSION_FOLDER_PATTERN.match(name)
    if folder_match is None:
        return ()
    version_text = name[folder_match.end(1) : folder_match.end()].rstrip(PATH_SEPARATOR)
    return tuple(
        (0, int(each_part)) if each_part.isdigit() else (1, each_part)
        for each_part in version_text.split(VERSION_PART_SEPARATOR)
    )


def _digested_bytes(cli: str, name: str, path: Path) -> bytes:
    if cli == CODEX_CLI_NAME and name == CODEX_CONFIG_FILE_NAME:
        return _codex_config_bytes(path)
    if (
        cli == CODEX_CLI_NAME
        and CODEX_PLUGIN_VERSION_FOLDER_PATTERN.match(name)
        and name.endswith(PATH_SEPARATOR + CODEX_PLUGIN_MANIFEST_PATH)
    ):
        return _plugin_manifest_bytes(path)
    if cli == ANTIGRAVITY_CLI_NAME and name == CLAUDE_HOME_FILE_PREFIX + CLAUDE_SETTINGS_FILE_NAME:
        return _bridged_settings_bytes(path)
    return path.read_bytes()


def user_config_digest(cli: str, home: Path) -> str:
    """Return the first 12 hex digits of the framed SHA-256 over the CLI's user-level configuration.

    Args:
        cli: ``codex`` or ``agy``.
        home: The Codex home the trial ran under, or ``~/.gemini`` for ``agy``.

    Returns:
        The digest.

    Raises:
        OSError: A listed file cannot be read.
    """
    all_files = [*user_config_files(cli, home), *shared_config_files(cli, Path.home())]
    all_ordered_files = sorted(
        all_files, key=lambda each_file: (_digest_name(cli, each_file[0]), _version_order(cli, each_file[0]))
    )
    all_inputs_by_name = {
        _digest_name(cli, each_name): _digested_bytes(cli, each_name, each_path)
        for each_name, each_path in all_ordered_files
    }
    return framed_sha256(sorted(all_inputs_by_name.items()))[:USER_CONFIG_DIGEST_LENGTH]


def _roster(product: str, all_broker_words: tuple[str, ...]) -> list[object]:
    try:
        completed = subprocess.run(
            [*all_broker_words, BROKER_ACCOUNTS_ACTION, BROKER_PRODUCT_FLAG, product],
            capture_output=True,
            timeout=BROKER_ACCOUNTS_TIMEOUT_SECONDS,
            check=False,
        )
        all_listed = json.loads(completed.stdout.decode(TEXT_ENCODING)).get(BROKER_ACCOUNTS_KEY)
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError, ValueError, AttributeError):
        return []
    return all_listed if isinstance(all_listed, list) else []


def _name_digest(account_name: str) -> str | None:
    try:
        name_bytes = account_name.encode(TEXT_ENCODING)
    except UnicodeEncodeError:
        return None
    return hashlib.sha256(name_bytes).hexdigest()[:ACCOUNT_DIGEST_PREFIX_LENGTH]


def broker_account_home(
    product: str, account_digest: str, all_broker_words: tuple[str, ...], default_home: Path | None = None
) -> Path | None:
    """Return the home of the broker roster account whose name has this digest.

    ::

        broker accounts --product claude  ->  {"accounts": [{"name": "a", "home": "C:/p/a", ...}, ...]}
        sha256("a")[:12] == account_digest  ->  Path("C:/p/a")

    Args:
        product: The broker product, ``claude`` or ``codex``.
        account_digest: The 12-hex-digit account digest the trials are pinned to.
        all_broker_words: The interpreter and broker script, such as ``(python, account_broker.py)``.
        default_home: The home of the broker's ``default`` account, which it uses when no roster is configured.

    Returns:
        The home; ``default_home`` when the roster is empty and the digest names
        ``default``; None when the broker cannot list its accounts or exactly one
        account does not have that digest.
    """
    all_listed = _roster(product, all_broker_words)
    if not all_listed and account_digest == _name_digest(NO_ROSTER_ACCOUNT_NAME):
        return default_home
    all_homes = [
        each_account.get(BROKER_ACCOUNT_HOME_KEY)
        for each_account in all_listed
        if isinstance(each_account, dict)
        and isinstance(each_account.get(BROKER_ACCOUNT_NAME_KEY), str)
        and _name_digest(each_account[BROKER_ACCOUNT_NAME_KEY]) == account_digest
    ]
    if len(all_homes) != 1 or not isinstance(all_homes[0], str):
        return None
    return Path(all_homes[0])


def antigravity_user_home() -> Path:
    """Return the folder ``agy`` reads its user configuration from.

    Returns:
        ``~/.gemini``.
    """
    return Path.home() / ANTIGRAVITY_USER_HOME_NAME


def cli_version(all_executable_words: tuple[str, ...]) -> str | None:
    """Return the first line a CLI prints for ``--version``.

    The first word is looked up on ``PATH`` with ``shutil.which``, so the npm
    ``codex.cmd`` shim on Windows starts. The output goes to a temporary file,
    so the timeout returns even when the shim's own child keeps running.

    Args:
        all_executable_words: The words that start the CLI, such as ``("codex",)``.

    Returns:
        The stripped first line, or None when the CLI is not on ``PATH``, cannot
        start, exits non-zero, times out, or prints nothing.
    """
    executable_path = shutil.which(all_executable_words[0])
    if executable_path is None:
        return None
    try:
        with tempfile.TemporaryFile() as version_capture_file:
            completed = subprocess.run(
                [executable_path, *all_executable_words[1:], CLI_VERSION_FLAG],
                stdin=subprocess.DEVNULL,
                stdout=version_capture_file,
                stderr=subprocess.DEVNULL,
                timeout=CLI_VERSION_TIMEOUT_SECONDS,
                check=False,
            )
            version_capture_file.seek(0)
            version_bytes = version_capture_file.read()
    except (OSError, subprocess.SubprocessError):
        return None
    all_lines = version_bytes.decode(TEXT_ENCODING, "replace").strip().splitlines()
    if completed.returncode != 0 or not all_lines:
        return None
    return all_lines[0].strip()
