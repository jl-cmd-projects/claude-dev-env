#!/usr/bin/env python3
"""Link every enabled plugin's skills into the agents skills directory that Codex reads.

::

    ~/.agents/skills/tdd -> ~/.claude/plugins/cache/<market>/<plugin>/<version>/skills/tdd
    ok:   no entry named tdd           -> link created
    ok:   owned link at an old version -> link re-pointed
    ok:   owned link, skill now gone   -> link removed
    flag: a user skill named tdd       -> left in place, reported as skipped

A link is owned when it points inside the plugin cache.
An owned link left in a Claude skills directory that is separate from the agents one is removed, so Claude loads each plugin skill once.
"""

from __future__ import annotations

import argparse
import json
import os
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
    CREATED_REPORT,
    DEFAULT_CLAUDE_HOME,
    ENABLED_PLUGINS_KEY,
    INSTALL_PATH_KEY,
    INSTALLED_PLUGINS_RELATIVE_PATH,
    KEPT_OUTCOME,
    LAST_UPDATED_KEY,
    LINKED_OUTCOME,
    PLUGIN_CACHE_RELATIVE_PATH,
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
    WINDOWS_EXTENDED_PREFIX,
    WINDOWS_UNC_PREFIX,
)


def strip_windows_extended_prefix(path_text: str) -> str:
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
    cleaned = strip_windows_extended_prefix(str(path))
    return Path(os.path.normcase(os.path.normpath(cleaned)))


def read_link_target(entry: Path) -> Path:
    """Read a symlink target without Windows extended-length prefixes.

    Args:
        entry: Symlink path to inspect.

    Returns:
        The normalized target path resolved relative to the link parent.
    """
    raw_target = strip_windows_extended_prefix(os.readlink(entry))
    return Path(os.path.normpath(entry.parent / raw_target))


def is_plugin_cache_skill_path(target: Path) -> bool:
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
    cache_len = len(cache_parts)
    if len(normalized_parts) < cache_len + 4 or normalized_parts[-2] != skills_name:
        return False
    return any(
        normalized_parts[index : index + cache_len] == cache_parts
        for index in range(len(normalized_parts) - cache_len - 3)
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


def select_plugin_install_path(
    record_list: list[dict], normalized_cache: Path
) -> Path | None:
    """Pick the best existing install directory for one enabled plugin.

    Prefers existing installs inside the active Claude home plugin cache before
    falling back to existing installs in another profile cache.

    Args:
        record_list: Install records from installed_plugins.json.
        normalized_cache: Normalized plugin cache directory for this home.

    Returns:
        The chosen existing install directory, or None when none exist on disk.
    """
    existing_records = [
        (each_record, Path(each_record[INSTALL_PATH_KEY]))
        for each_record in record_list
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


def enabled_install_paths(claude_home: Path) -> list[Path]:
    """List the newest existing install directory of every enabled plugin.

    Args:
        claude_home: The Claude Code home directory.

    Returns:
        One existing install directory per enabled plugin with an install on disk.
    """
    enabled_by_plugin = read_json_file(claude_home / SETTINGS_FILE_NAME).get(
        ENABLED_PLUGINS_KEY, {}
    )
    records_by_plugin = read_json_file(
        claude_home / INSTALLED_PLUGINS_RELATIVE_PATH
    ).get(PLUGINS_KEY, {})
    normalized_cache = normalize_path_for_compare(
        Path(os.path.realpath(claude_home / PLUGIN_CACHE_RELATIVE_PATH))
    )
    all_install_paths = []
    for each_plugin, each_record_list in records_by_plugin.items():
        if enabled_by_plugin.get(each_plugin) is not True or not each_record_list:
            continue
        chosen_path = select_plugin_install_path(each_record_list, normalized_cache)
        if chosen_path is not None:
            all_install_paths.append(chosen_path)
    return all_install_paths


def skill_directories_of(install_path: Path) -> list[Path]:
    """List the skill directories one plugin install ships.

    Args:
        install_path: The plugin install directory.

    Returns:
        Each subdirectory of the install's skills directory that holds a SKILL.md.
    """
    skills_root = install_path / SKILLS_DIRECTORY_NAME
    if not skills_root.is_dir():
        return []
    return [
        each_directory
        for each_directory in sorted(skills_root.iterdir())
        if (each_directory / SKILL_MANIFEST_FILE_NAME).is_file()
    ]


def desired_skill_targets(claude_home: Path) -> dict[str, Path]:
    """Map each enabled plugin skill name to the directory its link points at.

    Args:
        claude_home: The Claude Code home directory.

    Returns:
        The target directory by skill name. The first plugin to ship a name keeps it.
    """
    target_by_name: dict[str, Path] = {}
    for each_install_path in enabled_install_paths(claude_home):
        for each_directory in skill_directories_of(each_install_path):
            target_by_name.setdefault(each_directory.name, each_directory)
    return target_by_name


def is_owned_link(entry: Path, plugin_cache: Path) -> bool:
    """Report whether an entry is a symlink managed for a plugin cache skill.

    Args:
        entry: One entry of the skills directory.
        plugin_cache: The resolved plugin cache directory.

    Returns:
        Whether the entry is a symlink pointing into a plugin cache.
    """
    if not entry.is_symlink():
        return False
    link_target = read_link_target(entry)
    normalized_target = normalize_path_for_compare(link_target)
    normalized_cache = normalize_path_for_compare(plugin_cache)
    if normalized_target.is_relative_to(normalized_cache):
        return True
    resolved_target = normalize_path_for_compare(Path(os.path.realpath(link_target)))
    if resolved_target.is_relative_to(normalized_cache):
        return True
    return is_plugin_cache_skill_path(normalized_target)


def remove_owned_links(
    skills_directory: Path,
    plugin_cache: Path,
    wanted_names: Container[str],
    report_template: str,
) -> int:
    """Remove each owned link in a skills directory whose name is not wanted.

    Args:
        skills_directory: The skills directory to clean.
        plugin_cache: The resolved plugin cache directory.
        wanted_names: The skill names whose owned links stay in place.
        report_template: The line printed for each removed link, with a name field.

    Returns:
        The number of links removed.
    """
    removed_count = 0
    for each_entry in sorted(skills_directory.iterdir()):
        if each_entry.name not in wanted_names and is_owned_link(
            each_entry, plugin_cache
        ):
            each_entry.unlink()
            print(report_template.format(name=each_entry.name))
            removed_count += 1
    return removed_count


def sync_links(claude_home: Path, agents_home: Path) -> Counter:
    """Converge the agents skills directory on one link per enabled plugin skill.

    The Claude skills directory gets no plugin links. An owned link left there is removed,
    unless that directory is the agents skills directory itself.

    Args:
        claude_home: The Claude Code home directory.
        agents_home: The agents home directory that Codex reads.

    Returns:
        The count of each outcome name across every entry the run touched.
    """
    agents_skills_directory = (agents_home / SKILLS_DIRECTORY_NAME).resolve()
    agents_skills_directory.mkdir(parents=True, exist_ok=True)
    plugin_cache = Path(os.path.realpath(claude_home / PLUGIN_CACHE_RELATIVE_PATH))
    target_by_name = desired_skill_targets(claude_home)
    outcome_counts: Counter = Counter()
    claude_skills_directory = (claude_home / SKILLS_DIRECTORY_NAME).resolve()
    outcome_counts[REMOVED_OUTCOME] += remove_owned_links(
        agents_skills_directory, plugin_cache, target_by_name, REMOVED_REPORT
    )
    for each_name, each_target in sorted(target_by_name.items()):
        outcome_counts[
            link_one_skill(
                agents_skills_directory / each_name, each_target, plugin_cache
            )
        ] += 1
    if (
        claude_skills_directory.is_dir()
        and claude_skills_directory != agents_skills_directory
    ):
        outcome_counts[REMOVED_OUTCOME] += remove_owned_links(
            claude_skills_directory, plugin_cache, (), CLAUDE_FOLDER_REMOVED_REPORT
        )
    return outcome_counts


def link_one_skill(link_path: Path, target: Path, plugin_cache: Path) -> str:
    """Create or re-point one owned link, leaving any other entry of that name alone.

    Args:
        link_path: Where the link belongs in the skills directory.
        target: The plugin skill directory the link points at.
        plugin_cache: The resolved plugin cache directory.

    Returns:
        The outcome name: linked, repointed, kept, or skipped.
    """
    if is_owned_link(link_path, plugin_cache):
        if normalize_path_for_compare(
            read_link_target(link_path)
        ) == normalize_path_for_compare(target):
            return KEPT_OUTCOME
        link_path.unlink()
        link_path.symlink_to(target, target_is_directory=True)
        print(REPOINTED_REPORT.format(name=link_path.name, target=target))
        return REPOINTED_OUTCOME
    if link_path.exists() or link_path.is_symlink():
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


def main() -> int:
    """Parse the homes from the command line, sync the links, and print a summary.

    Returns:
        0 after printing the summary line.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--claude-home", type=Path, default=DEFAULT_CLAUDE_HOME)
    parser.add_argument("--agents-home", type=Path, default=None)
    parsed_arguments = parser.parse_args()
    claude_home = Path(os.path.abspath(parsed_arguments.claude_home))
    agents_home = parsed_arguments.agents_home or default_agents_home(claude_home)
    outcome_counts = sync_links(claude_home, agents_home)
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
