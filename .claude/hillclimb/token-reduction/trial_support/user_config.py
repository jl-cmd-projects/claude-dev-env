"""Digest the user-level configuration a harness CLI loads, and read the CLI's version, for each trial's provenance.

A trial records only the first 12 hex digits of the digest, never a path, a
file name or a byte of the files. The digest frames each file's path relative
to the home (``provenance.framed_sha256``), so it changes when a file is added,
removed, renamed or edited::

    codex  (the Codex home the trial ran under)
        config.toml, AGENTS.md, AGENTS.override.md, hooks.json,
        every file under hooks/, rules/ and agents/,
        every SKILL.md under skills/, and every SKILL.md under ~/.agents/skills/,
        named user-home/.agents/skills/...
    agy    (~/.gemini)
        GEMINI.md, settings.json, config/hooks.json, antigravity-cli/settings.json,
        antigravity-cli/GEMINI.md, antigravity-cli/AGENTS.md,
        every file under antigravity-cli/agents/ and antigravity-cli/rules/,
        every SKILL.md under antigravity-cli/skills/

A missing file or folder adds nothing. A folder that is a link is read where
it points; a link inside it is not followed. ``__pycache__`` folders are left
out. The CLI version is the first line ``<cli> --version`` prints, or None
when the CLI cannot be started, times out or prints nothing.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from token_table_support.config.constants import TEXT_ENCODING
from trial_support.config.user_config_constants import (
    ALL_CODEX_SHARED_SKILL_TREES,
    ALL_USER_CONFIG_LAYOUT_BY_CLI,
    ANTIGRAVITY_USER_HOME_NAME,
    CLI_VERSION_FLAG,
    CLI_VERSION_TIMEOUT_SECONDS,
    CODEX_CLI_NAME,
    PYCACHE_DIRECTORY_NAME,
    SKILL_FILE_NAME,
    USER_CONFIG_DIGEST_LENGTH,
    USER_HOME_FILE_PREFIX,
)
from trial_support.provenance import framed_sha256


def _tree_files(home: Path, tree_name: str, is_skill_only: bool) -> list[tuple[str, Path]]:
    tree_root = home / tree_name
    if not tree_root.is_dir():
        return []
    resolved_root = tree_root.resolve()
    all_files: list[tuple[str, Path]] = []
    for each_path in resolved_root.rglob("*"):
        relative_path = each_path.relative_to(resolved_root)
        if PYCACHE_DIRECTORY_NAME in relative_path.parts or not each_path.is_file():
            continue
        if is_skill_only and each_path.name != SKILL_FILE_NAME:
            continue
        all_files.append((f"{tree_name}/{relative_path.as_posix()}", each_path))
    return all_files


def user_config_files(cli: str, home: Path) -> list[tuple[str, Path]]:
    """Return the user-level configuration files a CLI loads from a home, with their home-relative names.

    Args:
        cli: ``codex`` or ``agy``.
        home: The Codex home the trial ran under, or the user's home for ``agy``.

    Returns:
        ``(relative name, path)`` pairs sorted by name.
    """
    all_file_names, all_tree_names, all_skill_tree_names = ALL_USER_CONFIG_LAYOUT_BY_CLI[cli]
    all_files = [(each_name, home / each_name) for each_name in all_file_names if (home / each_name).is_file()]
    for each_tree_name in all_tree_names:
        all_files.extend(_tree_files(home, each_tree_name, False))
    for each_tree_name in all_skill_tree_names:
        all_files.extend(_tree_files(home, each_tree_name, True))
    return sorted(all_files)


def shared_config_files(cli: str, user_home: Path) -> list[tuple[str, Path]]:
    """Return the configuration files a CLI loads from the user's own home, outside its home folder.

    Args:
        cli: ``codex`` or ``agy``.
        user_home: The user's home folder.

    Returns:
        For ``codex``, every ``SKILL.md`` under ``~/.agents/skills``, named
        ``user-home/.agents/skills/...``; nothing for ``agy``.
    """
    all_tree_names = ALL_CODEX_SHARED_SKILL_TREES if cli == CODEX_CLI_NAME else ()
    return sorted(
        (USER_HOME_FILE_PREFIX + each_name, each_path)
        for each_tree_name in all_tree_names
        for each_name, each_path in _tree_files(user_home, each_tree_name, True)
    )


def user_config_digest(cli: str, home: Path) -> str:
    """Return the first 12 hex digits of the framed SHA-256 over the CLI's user-level configuration.

    Args:
        cli: ``codex`` or ``agy``.
        home: The Codex home the trial ran under, or the user's home for ``agy``.

    Returns:
        The digest.

    Raises:
        OSError: A listed file cannot be read.
    """
    all_files = [*user_config_files(cli, home), *shared_config_files(cli, Path.home())]
    all_inputs = [(each_name, each_path.read_bytes()) for each_name, each_path in all_files]
    return framed_sha256(all_inputs)[:USER_CONFIG_DIGEST_LENGTH]


def antigravity_user_home() -> Path:
    """Return the folder ``agy`` reads its user configuration from.

    Returns:
        ``~/.gemini``.
    """
    return Path.home() / ANTIGRAVITY_USER_HOME_NAME


def cli_version(all_executable_words: tuple[str, ...]) -> str | None:
    """Return the first line a CLI prints for ``--version``.

    Args:
        all_executable_words: The words that start the CLI, such as ``("codex",)``.

    Returns:
        The stripped first line, or None when the CLI cannot start, exits
        non-zero, times out, or prints nothing.
    """
    try:
        completed = subprocess.run(
            [*all_executable_words, CLI_VERSION_FLAG],
            capture_output=True,
            timeout=CLI_VERSION_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    all_lines = completed.stdout.decode(TEXT_ENCODING, "replace").strip().splitlines()
    if completed.returncode != 0 or not all_lines:
        return None
    return all_lines[0].strip()
