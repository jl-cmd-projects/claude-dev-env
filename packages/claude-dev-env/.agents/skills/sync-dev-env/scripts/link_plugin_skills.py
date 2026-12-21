#!/usr/bin/env python3
"""Link every enabled plugin's skills into the agents skills directory that Codex reads.

::

    ~/.agents/skills/tdd -> ~/.claude/plugins/cache/<market>/<plugin>/<version>/skills/tdd
    ok:   no entry named tdd           -> link created
    ok:   owned link at an old version -> link re-pointed
    ok:   owned link, skill now gone   -> link removed
    flag: a user skill named tdd       -> left in place, reported as skipped

A link is owned when it points inside the active plugin cache or at a recorded install's skill.
An owned link left in a Claude skills directory that is separate from the agents one is removed, so Claude loads each plugin skill once.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from collections.abc import Container
from pathlib import Path

scripts_directory = str(Path(__file__).resolve().parent)
if scripts_directory not in sys.path:
    sys.path.insert(0, scripts_directory)

from sync_dev_env_constants.config.constants import (
    AGENTS_HOME_DIRECTORY_NAME,
    CLAUDE_FOLDER_REMOVED_REPORT,
    CLAUDE_HOME_DIRECTORY_NAME,
    CODEX_HOME_DIRECTORY_NAME,
    CODEX_IMPLICIT_INVOCATION_OFF,
    CODEX_POLICY_RELATIVE_PATH,
    CREATED_REPORT,
    DEFAULT_CLAUDE_HOME,
    ENABLED_PLUGINS_KEY,
    FRONTMATTER_FENCE,
    INSTALL_PATH_KEY,
    INSTALLED_PLUGINS_RELATIVE_PATH,
    KEPT_OUTCOME,
    LAST_UPDATED_KEY,
    LINKED_OUTCOME,
    MODEL_INVOCATION_OFF_PATTERN,
    PLUGIN_CACHE_RELATIVE_PATH,
    PLUGIN_SKILL_SUBPATH_COMPONENTS,
    PLUGINS_KEY,
    REMOVED_OUTCOME,
    REMOVED_REPORT,
    REPOINTED_OUTCOME,
    REPOINTED_REPORT,
    SETTINGS_FILE_NAME,
    SKILL_MANIFEST_FILE_NAME,
    SKILLS_DIRECTORY_NAME,
    SKIPPED_OUTCOME,
    SKIPPED_REPORT,
    SUMMARY_REPORT,
    SYNCED_GENERATION_KEY,
    SYNCED_GENERATION_MARKER,
    SYNCED_MANIFEST_FILE_NAME,
    SYNCED_MARKETPLACE_NAME_KEY,
    SYNCED_PLUGIN_NAME_KEY,
    SYNCED_PLUGINS_RELATIVE_PATH,
    SYNCED_UPDATED_AT_KEY,
    WINDOWS_EXTENDED_PREFIX,
    WINDOWS_UNC_PREFIX,
)


def _strip_windows_extended_prefix(path_text: str) -> str:
    """Remove Windows extended-length path prefixes returned by readlink.

    Args:
        path_text: Raw path string from the operating system.

    Returns:
        The path string without leading extended-length prefixes.
    """
    if path_text.startswith(WINDOWS_UNC_PREFIX):
        return "\\\\" + path_text[len(WINDOWS_UNC_PREFIX) :]
    if path_text.startswith(WINDOWS_EXTENDED_PREFIX):
        return path_text[len(WINDOWS_EXTENDED_PREFIX) :]
    return path_text


def normalize_path_for_compare(path: Path) -> Path:
    """Normalize a path for platform-appropriate equality and prefix checks.

    Args:
        path: Path to normalize.

    Returns:
        The normalized path without Windows extended prefixes.
    """
    cleaned = _strip_windows_extended_prefix(str(path))
    return Path(os.path.normcase(os.path.normpath(cleaned)))


def read_link_target(entry: Path) -> Path:
    """Read a symlink target without Windows extended-length prefixes.

    Args:
        entry: Symlink path to inspect.

    Returns:
        The normalized target path resolved relative to the link parent.
    """
    raw_target = _strip_windows_extended_prefix(os.readlink(entry))
    return Path(os.path.normpath(entry.parent / raw_target))


def _is_plugin_cache_skill_path(target: Path) -> bool:
    """Report whether a normalized path matches a plugin cache skill directory.

    Args:
        target: Normalized symlink target path.

    Returns:
        Whether the path sits inside a Claude plugin cache skills tree.
    """
    normalized_parts = tuple(os.path.normcase(part) for part in target.parts)
    cache_parts = tuple(
        os.path.normcase(part) for part in PLUGIN_CACHE_RELATIVE_PATH.parts
    )
    skills_name = os.path.normcase(SKILLS_DIRECTORY_NAME)
    cache_start = (
        len(normalized_parts) - len(cache_parts) - PLUGIN_SKILL_SUBPATH_COMPONENTS
    )
    if cache_start < 1 or normalized_parts[-2] != skills_name:
        return False
    profile_name = normalized_parts[cache_start - 1]
    claude_name = os.path.normcase(CLAUDE_HOME_DIRECTORY_NAME)
    return (
        profile_name == claude_name or profile_name.startswith(f"{claude_name}-")
    ) and (
        normalized_parts[cache_start : cache_start + len(cache_parts)] == cache_parts
    )


def read_json_file(from_path: Path) -> dict:
    """Read one JSON settings file.

    Args:
        from_path: The JSON file to read.

    Returns:
        The parsed object, or an empty dict when the file is absent.
    """
    if not from_path.is_file():
        return {}
    return json.loads(from_path.read_text(encoding="utf-8"))


def _select_plugin_install_path(
    all_records: list[dict], normalized_cache: Path
) -> Path | None:
    """Pick the best existing install directory for one enabled plugin.

    Prefers existing installs inside the active Claude home plugin cache before
    falling back to existing installs in another profile cache.

    Args:
        all_records: Install records from installed_plugins.json.
        normalized_cache: Normalized plugin cache directory for this home.

    Returns:
        The chosen existing install directory, or None when none exist on disk.
    """
    existing_records = [
        (each_record, Path(each_record[INSTALL_PATH_KEY]))
        for each_record in all_records
        if INSTALL_PATH_KEY in each_record
        and Path(each_record[INSTALL_PATH_KEY]).is_dir()
    ]
    if not existing_records:
        return None
    in_home_records = [
        pair
        for pair in existing_records
        if normalize_path_for_compare(Path(os.path.realpath(pair[1]))).is_relative_to(
            normalized_cache
        )
    ]
    candidates = in_home_records or existing_records
    _, chosen_path = max(
        candidates,
        key=lambda pair: pair[0].get(LAST_UPDATED_KEY, ""),
    )
    return Path(os.path.realpath(chosen_path))


def _installed_records(claude_home: Path) -> dict[str, list[dict]]:
    return read_json_file(claude_home / INSTALLED_PLUGINS_RELATIVE_PATH).get(
        PLUGINS_KEY, {}
    )


def _synced_plugin_directory(
    account_directory: Path, plugin_name: str, generation: object
) -> Path | None:
    """Resolve the on-disk folder for one synced manifest entry."""
    if (
        isinstance(generation, int)
        and not isinstance(generation, bool)
        and generation > 1
    ):
        generation_directory = (
            account_directory / f"{plugin_name}{SYNCED_GENERATION_MARKER}{generation}"
        )
        if generation_directory.is_dir():
            return generation_directory
    plain_directory = account_directory / plugin_name
    return plain_directory if plain_directory.is_dir() else None


def _synced_account_candidates(
    account_directory: Path, enabled_by_plugin: dict[str, object]
) -> list[tuple[str, str, Path]]:
    """Collect enabled account-synced plugin directories from one account folder."""
    manifest_path = account_directory / SYNCED_MANIFEST_FILE_NAME
    if not manifest_path.is_file():
        return []
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(manifest, dict):
        return []
    all_plugins = manifest.get(PLUGINS_KEY)
    if not isinstance(all_plugins, list):
        return []
    synced_candidates: list[tuple[str, str, Path]] = []
    for each_plugin in all_plugins:
        if not isinstance(each_plugin, dict):
            continue
        plugin_name = each_plugin.get(SYNCED_PLUGIN_NAME_KEY)
        marketplace_name = each_plugin.get(SYNCED_MARKETPLACE_NAME_KEY)
        if not isinstance(plugin_name, str) or not isinstance(marketplace_name, str):
            continue
        identifier = f"{plugin_name}@{marketplace_name}"
        if enabled_by_plugin.get(identifier) is False:
            continue
        plugin_directory = _synced_plugin_directory(
            account_directory, plugin_name, each_plugin.get(SYNCED_GENERATION_KEY)
        )
        if plugin_directory is None:
            continue
        updated_at = each_plugin.get(SYNCED_UPDATED_AT_KEY)
        sort_key = updated_at if isinstance(updated_at, str) else ""
        synced_candidates.append(
            (identifier, sort_key, Path(os.path.realpath(plugin_directory)))
        )
    return synced_candidates


def _synced_plugin_install_paths(
    claude_home: Path, enabled_by_plugin: dict[str, object]
) -> dict[str, Path]:
    """List the newest existing account-synced install directory per plugin identifier.

    Args:
        claude_home: The Claude Code home directory.
        enabled_by_plugin: The enabledPlugins map from settings.json.

    Returns:
        Mapping from `<plugin>@<marketplace>` to its newest synced install path on disk.
    """
    synced_directory = claude_home / SYNCED_PLUGINS_RELATIVE_PATH
    if not synced_directory.is_dir():
        return {}
    candidates_by_plugin: dict[str, list[tuple[str, Path]]] = {}
    for each_account in sorted(synced_directory.iterdir()):
        if not each_account.is_dir():
            continue
        for each_identifier, each_updated_at, each_path in _synced_account_candidates(
            each_account, enabled_by_plugin
        ):
            candidates_by_plugin.setdefault(each_identifier, []).append(
                (each_updated_at, each_path)
            )
    return {
        each_identifier: max(
            each_candidates, key=lambda pair: (pair[0], str(pair[1]))
        )[1]
        for each_identifier, each_candidates in sorted(candidates_by_plugin.items())
    }


def _enabled_install_paths(
    claude_home: Path, records_by_plugin: dict[str, list[dict]]
) -> list[Path]:
    """List the newest existing install directory of every enabled plugin.

    Prefers an enabled marketplace install on disk over an account-synced copy
    under plugins/synced because account sync rotates generation folders in the
    background. Falls back to account-synced installs that are not disabled.

    Args:
        claude_home: The Claude Code home directory.
        records_by_plugin: Install records already read by the sync.

    Returns:
        One existing install directory per enabled plugin with an install on disk.
    """
    enabled_by_plugin = read_json_file(claude_home / SETTINGS_FILE_NAME).get(
        ENABLED_PLUGINS_KEY, {}
    )
    normalized_cache = normalize_path_for_compare(
        Path(os.path.realpath(claude_home / PLUGIN_CACHE_RELATIVE_PATH))
    )
    synced_by_plugin = _synced_plugin_install_paths(claude_home, enabled_by_plugin)
    all_install_paths: list[Path] = []
    seen_plugins: set[str] = set()
    for each_plugin, each_record_list in records_by_plugin.items():
        chosen_path = (
            _select_plugin_install_path(each_record_list, normalized_cache)
            if enabled_by_plugin.get(each_plugin) is True and each_record_list
            else None
        )
        if chosen_path is None:
            chosen_path = synced_by_plugin.get(each_plugin)
        if chosen_path is not None:
            all_install_paths.append(chosen_path)
            seen_plugins.add(each_plugin)
    for each_plugin, each_path in synced_by_plugin.items():
        if each_plugin not in seen_plugins:
            all_install_paths.append(each_path)
    return all_install_paths


def _is_model_invocation_disabled(skill_directory: Path) -> bool:
    """Tell whether a skill's SKILL.md frontmatter turns model invocation off.

    Claude Code loads such a skill from its plugin and honors the flag there.
    Antigravity Desktop ``hub-2.42.0`` omits skills with this flag from
    ``<skills>``. Named-only plugin skills stay out of the agents skills folder
    for Codex and other scanners that ignore the flag.

    Args:
        skill_directory: The skill directory that holds SKILL.md.

    Returns:
        True when the frontmatter sets disable-model-invocation to true.
    """
    try:
        manifest_text = (skill_directory / SKILL_MANIFEST_FILE_NAME).read_text(
            encoding="utf-8"
        )
    except (OSError, UnicodeDecodeError):
        return False
    all_lines = manifest_text.splitlines()
    if not all_lines or all_lines[0].strip() != FRONTMATTER_FENCE:
        return False
    for each_line in all_lines[1:]:
        if each_line.strip() == FRONTMATTER_FENCE:
            return False
        if re.match(MODEL_INVOCATION_OFF_PATTERN, each_line):
            return True
    return False


def skill_directories_of(install_path: Path) -> list[Path]:
    """List the skill directories one plugin install ships for the agents folder.

    Args:
        install_path: The plugin install directory.

    Returns:
        Each subdirectory of the install's skills directory that holds a SKILL.md
        and leaves model invocation on.
    """
    skills_root = install_path / SKILLS_DIRECTORY_NAME
    if not skills_root.is_dir():
        return []
    return [
        each_directory
        for each_directory in sorted(skills_root.iterdir())
        if (each_directory / SKILL_MANIFEST_FILE_NAME).is_file()
        and not _is_model_invocation_disabled(each_directory)
    ]


def _has_codex_implicit_invocation_disabled(skill_directory: Path) -> bool:
    """Tell whether agents/openai.yaml disables implicit invocation in Codex."""
    policy_path = skill_directory / CODEX_POLICY_RELATIVE_PATH
    try:
        normalized = policy_path.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except (OSError, UnicodeDecodeError):
        return False
    return normalized == CODEX_IMPLICIT_INVOCATION_OFF


def named_only_codex_skill_directories_of(install_path: Path) -> list[Path]:
    """List plugin skill folders that turn model invocation off and disable Codex implicit invocation.

    Args:
        install_path: The plugin install directory.

    Returns:
        Sorted subdirectories holding SKILL.md that turn model invocation off and opt out of Codex implicit invocation.
    """
    skills_root = install_path / SKILLS_DIRECTORY_NAME
    if not skills_root.is_dir():
        return []
    return [
        each_directory
        for each_directory in sorted(skills_root.iterdir())
        if (each_directory / SKILL_MANIFEST_FILE_NAME).is_file()
        and _is_model_invocation_disabled(each_directory)
        and _has_codex_implicit_invocation_disabled(each_directory)
    ]


def _desired_codex_named_skill_targets(
    claude_home: Path, records_by_plugin: dict[str, list[dict]]
) -> dict[str, Path]:
    """Map each named-only plugin skill that opts out of Codex implicit invocation to its directory."""
    target_by_name: dict[str, Path] = {}
    for each_install_path in _enabled_install_paths(claude_home, records_by_plugin):
        for each_directory in named_only_codex_skill_directories_of(each_install_path):
            target_by_name.setdefault(each_directory.name, each_directory)
    return target_by_name


def _desired_skill_targets(
    claude_home: Path, records_by_plugin: dict[str, list[dict]]
) -> dict[str, Path]:
    """Map each enabled plugin skill name to the directory its link points at.

    Args:
        claude_home: The Claude Code home directory.
        records_by_plugin: Install records already read by the sync.

    Returns:
        The target directory by skill name. The first plugin to ship a name keeps it.
    """
    target_by_name: dict[str, Path] = {}
    for each_install_path in _enabled_install_paths(claude_home, records_by_plugin):
        for each_directory in skill_directories_of(each_install_path):
            target_by_name.setdefault(each_directory.name, each_directory)
    return target_by_name


def _is_owned_link(
    entry: Path,
    plugin_cache: Path,
    recorded_roots: Container[Path],
    synced_root: Path | None = None,
) -> bool:
    """Report whether an entry is a symlink managed for a plugin skill.

    Args:
        entry: One entry of the skills directory.
        plugin_cache: The resolved plugin cache directory.
        recorded_roots: Known plugin install roots, including disabled ones.
        synced_root: Optional resolved account-synced plugins directory.

    Returns:
        Whether the entry is a symlink pointing into a managed plugin store.
    """
    if not entry.is_symlink():
        return False
    return _is_managed_target(
        read_link_target(entry), plugin_cache, recorded_roots, synced_root
    )


def _is_managed_target(
    link_target: Path,
    plugin_cache: Path,
    recorded_roots: Container[Path],
    synced_root: Path | None = None,
) -> bool:
    normalized_target = normalize_path_for_compare(link_target)
    normalized_cache = normalize_path_for_compare(plugin_cache)
    if normalized_target.is_relative_to(normalized_cache):
        return True
    resolved_target = normalize_path_for_compare(Path(os.path.realpath(link_target)))
    if resolved_target.is_relative_to(normalized_cache):
        return True
    if synced_root is not None:
        normalized_synced = normalize_path_for_compare(synced_root)
        if normalized_target.is_relative_to(
            normalized_synced
        ) or resolved_target.is_relative_to(normalized_synced):
            return True
    return any(
        each_path.parent.name == SKILLS_DIRECTORY_NAME
        and each_path.parent.parent in recorded_roots
        for each_path in (normalized_target, resolved_target)
    )


def _recorded_install_roots(records_by_plugin: dict[str, list[dict]]) -> set[Path]:
    all_roots: set[Path] = set()
    for each_record_list in records_by_plugin.values():
        for each_record in each_record_list:
            install_path = each_record.get(INSTALL_PATH_KEY)
            if isinstance(install_path, str) and Path(install_path).is_absolute():
                all_roots.add(normalize_path_for_compare(Path(install_path)))
                all_roots.add(
                    normalize_path_for_compare(Path(os.path.realpath(install_path)))
                )
    return all_roots


def remove_owned_links(
    skills_directory: Path,
    plugin_cache: Path,
    wanted_names: Container[str],
    report_template: str,
    recorded_roots: Container[Path] = (),
    synced_root: Path | None = None,
) -> int:
    """Remove each owned link in a skills directory whose name is not wanted.

    Args:
        skills_directory: The skills directory to clean.
        plugin_cache: The resolved plugin cache directory.
        wanted_names: The skill names whose owned links stay in place.
        report_template: The line printed for each removed link, with a name field.
        recorded_roots: Known plugin install roots, including disabled ones.
        synced_root: Optional resolved account-synced plugins directory.

    Returns:
        The number of links removed.
    """
    removed_count = 0
    for each_entry in sorted(skills_directory.iterdir()):
        if each_entry.name not in wanted_names and _is_owned_link(
            each_entry, plugin_cache, recorded_roots, synced_root
        ):
            each_entry.unlink()
            print(report_template.format(name=each_entry.name))
            removed_count += 1
    return removed_count


def _converge_skill_directory(
    skills_directory: Path,
    target_by_name: dict[str, Path],
    plugin_cache: Path,
    all_recorded_roots: Container[Path],
    synced_root: Path,
    outcome_counts: Counter,
) -> None:
    skills_directory.mkdir(parents=True, exist_ok=True)
    outcome_counts[REMOVED_OUTCOME] += remove_owned_links(
        skills_directory,
        plugin_cache,
        target_by_name,
        REMOVED_REPORT,
        all_recorded_roots,
        synced_root,
    )
    for each_name, each_target in sorted(target_by_name.items()):
        outcome_counts[
            _link_one_skill(
                skills_directory / each_name,
                each_target,
                plugin_cache,
                all_recorded_roots,
                synced_root,
            )
        ] += 1


def _sync_codex_named_links(
    claude_home: Path,
    codex_home: Path | None,
    agents_skills_directory: Path,
    claude_skills_directory: Path,
    plugin_cache: Path,
    records_by_plugin: dict[str, list[dict]],
    all_recorded_roots: Container[Path],
    synced_root: Path,
    outcome_counts: Counter,
) -> None:
    if codex_home is None:
        return
    codex_skills_directory = (codex_home / SKILLS_DIRECTORY_NAME).resolve()
    if codex_skills_directory in (agents_skills_directory, claude_skills_directory):
        return
    _converge_skill_directory(
        codex_skills_directory,
        _desired_codex_named_skill_targets(claude_home, records_by_plugin),
        plugin_cache,
        all_recorded_roots,
        synced_root,
        outcome_counts,
    )


def _sync_links(
    claude_home: Path, agents_home: Path, codex_home: Path | None = None
) -> Counter:
    """Converge the agents and optional Codex skills folders on enabled plugin skills.

    Model-invocable plugin skills link into the agents skills directory.
    Named-only plugin skills stay out of the agents skills directory for Codex
    and other scanners that ignore ``disable-model-invocation`` (Antigravity
    Desktop ``hub-2.42.0`` omits them from ``<skills>``); those that also
    disable Codex implicit invocation link into the Codex skills directory alone.
    The Claude skills directory gets no plugin links. An owned link left there
    is removed, unless that directory is the agents skills directory itself.

    Args:
        claude_home: The Claude Code home directory.
        agents_home: The agents home directory that Codex and Antigravity read.
        codex_home: Optional Codex home directory for named-only plugin links.

    Returns:
        The count of each outcome name across every entry the run touched.
    """
    agents_skills_directory = (agents_home / SKILLS_DIRECTORY_NAME).resolve()
    claude_skills_directory = (claude_home / SKILLS_DIRECTORY_NAME).resolve()
    plugin_cache = Path(os.path.realpath(claude_home / PLUGIN_CACHE_RELATIVE_PATH))
    synced_root = Path(os.path.realpath(claude_home / SYNCED_PLUGINS_RELATIVE_PATH))
    records_by_plugin = _installed_records(claude_home)
    all_recorded_roots = _recorded_install_roots(records_by_plugin)
    outcome_counts: Counter = Counter()
    _converge_skill_directory(
        agents_skills_directory,
        _desired_skill_targets(claude_home, records_by_plugin),
        plugin_cache,
        all_recorded_roots,
        synced_root,
        outcome_counts,
    )
    _sync_codex_named_links(
        claude_home,
        codex_home,
        agents_skills_directory,
        claude_skills_directory,
        plugin_cache,
        records_by_plugin,
        all_recorded_roots,
        synced_root,
        outcome_counts,
    )
    if claude_skills_directory.is_dir() and claude_skills_directory != agents_skills_directory:
        outcome_counts[REMOVED_OUTCOME] += remove_owned_links(
            claude_skills_directory, plugin_cache, (), CLAUDE_FOLDER_REMOVED_REPORT, all_recorded_roots, synced_root
        )
    return outcome_counts


def _link_one_skill(
    link_path: Path,
    target: Path,
    plugin_cache: Path,
    recorded_roots: Container[Path],
    synced_root: Path | None = None,
) -> str:
    """Create or re-point one owned link, leaving any other entry of that name alone.

    Args:
        link_path: Where the link belongs in the skills directory.
        target: The plugin skill directory the link points at.
        plugin_cache: The resolved plugin cache directory.
        recorded_roots: Known plugin install roots, including disabled ones.
        synced_root: Optional resolved account-synced plugins directory.

    Returns:
        The outcome name: linked, repointed, kept, or skipped.
    """
    if link_path.is_symlink():
        previous_target = read_link_target(link_path)
        normalized_previous = normalize_path_for_compare(previous_target)
        if normalized_previous == normalize_path_for_compare(target):
            return KEPT_OUTCOME
        if not _is_managed_target(
            previous_target, plugin_cache, recorded_roots, synced_root
        ) and (
            link_path.exists()
            or normalized_previous.name != os.path.normcase(link_path.name)
            or not _is_plugin_cache_skill_path(normalized_previous)
        ):
            print(SKIPPED_REPORT.format(name=link_path.name))
            return SKIPPED_OUTCOME
        link_path.unlink()
        link_path.symlink_to(target, target_is_directory=True)
        print(REPOINTED_REPORT.format(name=link_path.name, target=target))
        return REPOINTED_OUTCOME
    if link_path.exists():
        print(SKIPPED_REPORT.format(name=link_path.name))
        return SKIPPED_OUTCOME
    link_path.symlink_to(target, target_is_directory=True)
    print(CREATED_REPORT.format(name=link_path.name, target=target))
    return LINKED_OUTCOME


def default_agents_home(claude_home: Path) -> Path:
    """Pick the agents home that pairs with a Claude home.

    Args:
        claude_home: The Claude Code home directory.

    Returns:
        The sibling `.agents` folder for a `.claude` home (matched without regard to case on Windows), or a sibling `<root-name>.agents` for any other home.
    """
    if os.path.normcase(claude_home.name) == os.path.normcase(
        CLAUDE_HOME_DIRECTORY_NAME
    ):
        return claude_home.with_name(AGENTS_HOME_DIRECTORY_NAME)
    return claude_home.with_name(f"{claude_home.name}{AGENTS_HOME_DIRECTORY_NAME}")


def default_codex_home(claude_home: Path) -> Path | None:
    """Pick the Codex home paired with a standard .claude home.

    Args:
        claude_home: The Claude Code home directory.

    Returns:
        The sibling .codex folder when claude_home is named .claude, else None.
    """
    if os.path.normcase(claude_home.name) == os.path.normcase(
        CLAUDE_HOME_DIRECTORY_NAME
    ):
        return claude_home.with_name(CODEX_HOME_DIRECTORY_NAME)
    return None


def main() -> int:
    """Parse the homes from the command line, sync the links, and print a summary.

    Returns:
        0 after printing the summary line.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--claude-home", type=Path, default=DEFAULT_CLAUDE_HOME)
    parser.add_argument("--agents-home", type=Path, default=None)
    parser.add_argument("--codex-home", type=Path, default=None)
    parser.add_argument("--no-codex-home", action="store_true")
    parsed_arguments = parser.parse_args()
    claude_home = Path(os.path.abspath(parsed_arguments.claude_home))
    agents_home = parsed_arguments.agents_home or default_agents_home(claude_home)
    codex_home = (
        None
        if parsed_arguments.no_codex_home
        else parsed_arguments.codex_home or default_codex_home(claude_home)
    )
    outcome_counts = _sync_links(claude_home, agents_home, codex_home=codex_home)
    print(
        SUMMARY_REPORT.format(
            linked=outcome_counts[LINKED_OUTCOME],
            repointed=outcome_counts[REPOINTED_OUTCOME],
            removed=outcome_counts[REMOVED_OUTCOME],
            skipped=outcome_counts[SKIPPED_OUTCOME],
            kept=outcome_counts[KEPT_OUTCOME],
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
