#!/usr/bin/env python3
"""Keep a named extra Claude profile linked to the main Claude home.

Each profile keeps its own sign-in and history while sharing the main home's
skills, rules, plugins, settings, and docs. Stale shared copies move into
``.replaced/<time>/``. A second run with the same name changes nothing. The
launcher is named ``claude-<profile-name>.cmd``.
"""

from __future__ import annotations

import argparse
import filecmp
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from dev_env_scripts_constants.claude_account_constants import (
    ALL_ACCOUNT_LOCAL_NAME_PREFIXES,
    ALL_ACCOUNT_LOCAL_NAMES,
    ALL_WINDOWS_RESERVED_PROFILE_NAMES,
    ALL_WINDOWS_JUNCTION_COMMAND_PREFIX,
    CHOICE_MAIN,
    CHOICE_WAIT,
    CLAUDE_LAUNCHER_PROGRAM,
    JSON_LAUNCHER_KEY,
    JSON_LINKED_KEY,
    JSON_MOVED_ASIDE_KEY,
    JSON_UNLINKED_KEY,
    ALL_LAUNCHER_DIRECTORY_RELATIVE_PARTS,
    LAUNCHER_BODY_TEMPLATE,
    LAUNCHER_REPLACED_SUFFIX,
    LauncherProgram,
    MAIN_CLAUDE_HOME_DIRECTORY_NAME,
    PROFILES_ROOT_DIRECTORY_NAME,
    PROFILES_ROOT_ENVIRONMENT_VARIABLE,
    PROFILE_NAME_PATTERN,
    REPLACED_DIRECTORY_NAME,
    REPLACED_STAMP_FORMAT,
    SECOND_ACCOUNT_PROFILE_NAME,
    TEXT_ENCODING,
    WINDOWS_EXTENDED_PATH_PREFIX,
    WINDOWS_OS_NAME,
)


@dataclass(frozen=True)
class ProfileSyncReport:
    """What one sync run changed, by top-level entry name."""

    all_linked: tuple[str, ...]
    all_moved_aside: tuple[str, ...]
    all_unlinked: tuple[str, ...]


def validate_profile_name(profile_name: str) -> str:
    """Accept a profile name safe for a directory and command launcher.

    Args:
        profile_name: The name to check.

    Returns:
        The same name.

    Raises:
        ValueError: When the name has other characters or is reserved.
    """
    reserved_names = ALL_WINDOWS_RESERVED_PROFILE_NAMES | {CHOICE_MAIN, CHOICE_WAIT}
    if (
        re.fullmatch(PROFILE_NAME_PATTERN, profile_name) is None
        or profile_name.casefold() in reserved_names
    ):
        raise ValueError("profile name must use letters, digits, hyphens, or underscores")
    return profile_name


def default_profile_home(profile_name: str = SECOND_ACCOUNT_PROFILE_NAME) -> Path:
    """Locate a named extra account's profile directory.

    Args:
        profile_name: The profile's name under the profiles root.

    Returns:
        The profile under the profiles root the environment names, else under
        the default profiles root in the user home.
    """
    profiles_root = os.environ.get(PROFILES_ROOT_ENVIRONMENT_VARIABLE)
    root = (
        Path(profiles_root)
        if profiles_root
        else Path.home() / PROFILES_ROOT_DIRECTORY_NAME
    )
    return root / validate_profile_name(profile_name)


def is_account_local(entry_name: str) -> bool:
    """Tell whether a Claude home entry belongs to one account only.

    ::

        ".credentials.json", "projects", ".claude.json.backup" -> True
        ".credentials.json.bak"                                 -> True
        "skills", "CLAUDE.md", "settings.json"                  -> False

    Args:
        entry_name: A top-level entry name in a Claude home.

    Returns:
        True when the entry holds one account's sign-in, state, or history.
    """
    return entry_name in ALL_ACCOUNT_LOCAL_NAMES or entry_name.startswith(
        ALL_ACCOUNT_LOCAL_NAME_PREFIXES
    )


def _is_link(entry_path: Path) -> bool:
    try:
        os.readlink(entry_path)
    except OSError:
        return False
    return True


def _comparable_path(path_text: str) -> str:
    return os.path.normcase(
        os.path.abspath(path_text.removeprefix(WINDOWS_EXTENDED_PATH_PREFIX))
    )


def _link_target_text(link_path: Path) -> str:
    target_text = os.readlink(link_path)
    if os.path.isabs(target_text.removeprefix(WINDOWS_EXTENDED_PATH_PREFIX)):
        return target_text
    return os.path.join(os.path.dirname(link_path), target_text)


def links_to(link_path: Path, source_path: Path) -> bool:
    """Tell whether a profile entry already resolves to its main-home source.

    ::

        profile/rules -> main/rules      (link or junction)  -> True
        profile/CLAUDE.md, hard link to main/CLAUDE.md        -> True
        profile/rules -> old-shared/rules                     -> False
        profile/CLAUDE.md, a separate copy                    -> False

    Args:
        link_path: The entry in the profile home.
        source_path: The entry in the main home it should resolve to.

    Returns:
        True when the entry is a link to the source or the same file on disk.
    """
    if _is_link(link_path):
        return _comparable_path(_link_target_text(link_path)) == _comparable_path(
            str(source_path)
        )
    if link_path.is_file() and source_path.is_file():
        return os.path.samefile(link_path, source_path)
    return False


def _link_directory(source_path: Path, link_path: Path) -> None:
    if os.name == WINDOWS_OS_NAME:
        subprocess.run(
            [*ALL_WINDOWS_JUNCTION_COMMAND_PREFIX, str(link_path), str(source_path)],
            check=True,
            capture_output=True,
        )
        return
    os.symlink(source_path, link_path, target_is_directory=True)


def _link_file(source_path: Path, link_path: Path) -> None:
    try:
        os.symlink(source_path, link_path)
    except OSError:
        os.link(source_path, link_path)


def _create_link(source_path: Path, link_path: Path) -> None:
    if source_path.is_dir():
        _link_directory(source_path, link_path)
        return
    _link_file(source_path, link_path)


def _remove_link(link_path: Path) -> None:
    try:
        os.rmdir(link_path)
    except NotADirectoryError:
        os.unlink(link_path)


def _is_same_content_copy(entry_path: Path, source_path: Path) -> bool:
    return (
        not _is_link(entry_path)
        and entry_path.is_file()
        and source_path.is_file()
        and filecmp.cmp(entry_path, source_path, shallow=False)
    )


def _stamp(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime(REPLACED_STAMP_FORMAT)


def _is_inside(candidate_text: str, directory: Path) -> bool:
    comparable_directory = _comparable_path(str(directory))
    return _comparable_path(candidate_text).startswith(comparable_directory + os.sep)


def _link_target_is_present(link_path: Path) -> bool:
    try:
        link_path.stat()
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _unlink_orphaned_links(
    all_main_homes: tuple[Path, ...], profile_home: Path
) -> tuple[str, ...]:
    all_unlinked: list[str] = []
    for each_entry in sorted(profile_home.iterdir()):
        if not _is_link(each_entry) or _link_target_is_present(each_entry):
            continue
        target_text = _link_target_text(each_entry)
        if not any(_is_inside(target_text, each_home) for each_home in all_main_homes):
            continue
        _remove_link(each_entry)
        all_unlinked.append(each_entry.name)
    return tuple(all_unlinked)


def _unlink_local_names_linked_to_main(
    all_main_homes: tuple[Path, ...],
    profile_home: Path,
    is_local: Callable[[str], bool],
) -> tuple[str, ...]:
    all_unlinked: list[str] = []
    for each_entry in sorted(profile_home.iterdir()):
        if not is_local(each_entry.name):
            continue
        if not any(
            links_to(each_entry, each_home / each_entry.name)
            for each_home in all_main_homes
        ):
            continue
        _remove_link(each_entry)
        all_unlinked.append(each_entry.name)
    return tuple(all_unlinked)


def _clear_entry(entry_path: Path, source_path: Path, replaced_directory: Path) -> bool:
    if _is_same_content_copy(entry_path, source_path):
        entry_path.unlink()
        return False
    replaced_directory.mkdir(parents=True, exist_ok=True)
    os.replace(entry_path, replaced_directory / entry_path.name)
    return True


def _link_shared_entries(
    all_main_homes: tuple[Path, ...],
    profile_home: Path,
    replaced_directory: Path,
    is_local: Callable[[str], bool],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    real_main_home, *all_other_spellings = all_main_homes
    all_linked: list[str] = []
    all_moved_aside: list[str] = []
    for each_source in sorted(real_main_home.iterdir()):
        entry_path = profile_home / each_source.name
        if is_local(each_source.name) or links_to(entry_path, each_source):
            continue
        if any(
            links_to(entry_path, each_home / each_source.name)
            for each_home in all_other_spellings
        ):
            _remove_link(entry_path)
        elif os.path.lexists(entry_path) and _clear_entry(
            entry_path, each_source, replaced_directory
        ):
            all_moved_aside.append(each_source.name)
        _create_link(each_source, entry_path)
        all_linked.append(each_source.name)
    return tuple(all_linked), tuple(all_moved_aside)


def sync_profile(
    *,
    main_home: Path,
    profile_home: Path,
    now: datetime,
    is_local: Callable[[str], bool] = is_account_local,
) -> ProfileSyncReport:
    """Link every shared main-home entry into the profile home.

    Each link names the main home's real folder. A runner account whose own
    ``.claude`` is a junction to the main home still writes links that every
    account can follow::

        main_home <runner home>/.claude -> <main home>
        profile/rules -> <main home>/rules

    A dangling link or an account-local name linked through either spelling
    of the main home is removed. A shared entry linked through the other
    spelling is relinked in place and never moved aside.

    Args:
        main_home: The main account's home, or a link to it.
        profile_home: The profile account's home.
        now: The run time that names the folder stale entries move into.
        is_local: Tells whether a top-level entry belongs to one account only.

    Returns:
        The entries the run linked, moved aside, and unlinked.
    """
    real_main_home = main_home.resolve()
    all_main_homes = (real_main_home, main_home)
    profile_home.mkdir(parents=True, exist_ok=True)
    all_unlinked = tuple(
        sorted(
            _unlink_orphaned_links(all_main_homes, profile_home)
            + _unlink_local_names_linked_to_main(
                all_main_homes, profile_home, is_local
            )
        )
    )
    all_linked, all_moved_aside = _link_shared_entries(
        all_main_homes,
        profile_home,
        profile_home / REPLACED_DIRECTORY_NAME / _stamp(now),
        is_local,
    )
    return ProfileSyncReport(
        all_linked=all_linked,
        all_moved_aside=all_moved_aside,
        all_unlinked=all_unlinked,
    )


def sync_report_payload(report: ProfileSyncReport) -> dict[str, object]:
    """Turn a sync report into its JSON payload.

    Args:
        report: The entries one sync linked, moved aside, and unlinked.

    Returns:
        The linked, moved-aside, and unlinked entries as JSON lists.
    """
    return {
        JSON_LINKED_KEY: list(report.all_linked),
        JSON_MOVED_ASIDE_KEY: list(report.all_moved_aside),
        JSON_UNLINKED_KEY: list(report.all_unlinked),
    }


def move_launcher_aside(launcher_path: Path, now: datetime) -> Path:
    """Rename a launcher to ``<name>.replaced-<time>`` beside it.

    Args:
        launcher_path: The launcher to move.
        now: The run time that names the moved launcher.

    Returns:
        The moved launcher's path.
    """
    moved_path = launcher_path.with_name(
        f"{launcher_path.name}{LAUNCHER_REPLACED_SUFFIX}{_stamp(now)}"
    )
    os.replace(launcher_path, moved_path)
    return moved_path


def launcher_path(
    launcher_directory: Path, profile_name: str, launcher_program: LauncherProgram
) -> Path:
    """Name the launcher file for a profile.

    Args:
        launcher_directory: The directory on PATH that holds the launcher.
        profile_name: The name used in the launcher file name.
        launcher_program: The program the launcher runs, which names the file.

    Returns:
        The launcher path.

    Raises:
        ValueError: When the profile name is not a valid profile name.
    """
    return launcher_directory / launcher_program.file_name_template.format(
        profile_name=validate_profile_name(profile_name)
    )


def write_launcher(
    *,
    launcher_directory: Path,
    profile_home: Path,
    now: datetime,
    profile_name: str,
    launcher_program: LauncherProgram,
) -> Path:
    """Write the launcher that runs a program under a named profile.

    ::

        claude-NAME -p "fix the test"
        -> CLAUDE_CONFIG_DIR=<profile home>, then call claude -p "fix the test"
        an older claude-NAME.cmd -> claude-NAME.cmd.replaced-<time>

    Args:
        launcher_directory: The directory on PATH that holds the launcher.
        profile_home: The named account's home for the program.
        now: The run time that names a moved older launcher.
        profile_name: The name used in the launcher file name.
        launcher_program: The program to run and the variable naming its home.

    Returns:
        The launcher path.
    """
    target_path = launcher_path(launcher_directory, profile_name, launcher_program)
    launcher_text = LAUNCHER_BODY_TEMPLATE.format(
        environment_variable=launcher_program.environment_variable,
        profile_home=profile_home,
        program=launcher_program.program,
    )
    launcher_bytes = launcher_text.encode(TEXT_ENCODING)
    if target_path.is_file() and target_path.read_bytes() == launcher_bytes:
        return target_path
    if target_path.is_file():
        move_launcher_aside(target_path, now)
    launcher_directory.mkdir(parents=True, exist_ok=True)
    target_path.write_bytes(launcher_bytes)
    return target_path


def _build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Link the main Claude home into the second account's profile."
    )
    parser.add_argument(
        "--main-home", type=Path, default=Path.home() / MAIN_CLAUDE_HOME_DIRECTORY_NAME
    )
    parser.add_argument("--profile-name", default=SECOND_ACCOUNT_PROFILE_NAME)
    parser.add_argument("--profile-home", type=Path)
    parser.add_argument(
        "--launcher-directory",
        type=Path,
        default=Path.home().joinpath(*ALL_LAUNCHER_DIRECTORY_RELATIVE_PARTS),
    )
    return parser


def main(all_command_arguments: list[str]) -> int:
    """Sync the profile, write the launcher, and print what changed as JSON.

    Args:
        all_command_arguments: Command-line arguments after the program name.

    Returns:
        Zero once the profile and launcher match the main home.
    """
    parser = _build_argument_parser()
    arguments = parser.parse_args(all_command_arguments)
    try:
        validate_profile_name(arguments.profile_name)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(_sync_named_profile(arguments)))
    return 0


def _sync_named_profile(arguments: argparse.Namespace) -> dict[str, object]:
    profile_home = arguments.profile_home or default_profile_home(arguments.profile_name)
    now = datetime.now(timezone.utc)
    report = sync_profile(
        main_home=arguments.main_home, profile_home=profile_home, now=now
    )
    launcher_path = write_launcher(
        launcher_directory=arguments.launcher_directory,
        profile_home=profile_home,
        now=now,
        profile_name=arguments.profile_name,
        launcher_program=CLAUDE_LAUNCHER_PROGRAM,
    )
    return {**sync_report_payload(report), JSON_LAUNCHER_KEY: str(launcher_path)}


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
