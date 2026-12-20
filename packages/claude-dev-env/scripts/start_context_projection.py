#!/usr/bin/env python3
"""Measure the start context this package projects into every Claude Code session.

::

    python start_context_projection.py            print each block and the total
    python start_context_projection.py --check    exit 1 when the total is over the ceiling

Four blocks load at the start of every session, before any file is read:

- the ``dev-env-session`` agent body, which the ``agent`` setting loads as the system prompt
- ``AGENTS.md`` and each rule file whose frontmatter has no ``paths:`` key
- one skill listing line per shipped skill that the model may load on its own
- one agent listing line per shipped agent

The total is the sum of their characters. ``--check`` compares it with
``START_CONTEXT_CHARACTER_CEILING``, so a change that grows the always-loaded
text fails until it moves behind a path rule or an on-demand file, or raises
the ceiling on purpose.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from dev_env_scripts_constants.start_context_projection_constants import (
    AGENT_INSTRUCTIONS_FILE_NAME,
    AGENT_LISTING_BLOCK,
    BYTE_ORDER_MARK,
    ALL_AGENTS_DIRECTORY_PARTS,
    ALL_BLOCK_SCALAR_MARKERS,
    ALL_QUOTE_CHARACTERS,
    ALL_SKILLS_DIRECTORY_PARTS,
    BLOCK_LINE_TEMPLATE,
    CHECK_FLAG,
    CHECK_HELP,
    COMMAND_DESCRIPTION,
    DESCRIPTION_KEY,
    FAILURE_EXIT_CODE,
    FRONTMATTER_FENCE,
    INSTRUCTION_FILES_BLOCK,
    LINE_SEPARATOR,
    LISTING_LINE_TEMPLATE,
    MISSING_SESSION_AGENT_TEMPLATE,
    MARKDOWN_GLOB,
    MODEL_INVOCATION_OFF_KEY,
    NAME_KEY,
    OVER_CEILING_TEMPLATE,
    PACKAGE_ROOT_FLAG,
    PACKAGE_ROOT_HELP,
    PATHS_KEY,
    RULES_DIRECTORY_NAME,
    SESSION_AGENT_FILE_NAME,
    SKILL_LISTING_BLOCK,
    SKILL_MANIFEST_FILE_NAME,
    START_CONTEXT_CHARACTER_CEILING,
    SUCCESS_EXIT_CODE,
    SYSTEM_PROMPT_BLOCK,
    TOTAL_LINE_TEMPLATE,
    TRUE_TEXT,
    UTF8_ENCODING,
)


def _frontmatter_fields(all_frontmatter_lines: list[str]) -> dict[str, str]:
    all_fields: dict[str, str] = {}
    current_key = ""
    for each_line in all_frontmatter_lines:
        is_continuation = each_line[:1].isspace()
        if is_continuation and current_key:
            joined_text = f"{all_fields[current_key]} {each_line.strip()}"
            all_fields[current_key] = joined_text.strip().strip(ALL_QUOTE_CHARACTERS)
        key, separator, field_text = each_line.partition(":")
        if is_continuation or not separator:
            continue
        current_key = key.strip()
        stripped_field_text = field_text.strip()
        if stripped_field_text in ALL_BLOCK_SCALAR_MARKERS:
            stripped_field_text = ""
        all_fields[current_key] = stripped_field_text.strip(ALL_QUOTE_CHARACTERS)
    return all_fields


def _split_frontmatter(markdown_text: str) -> tuple[dict[str, str], str]:
    all_lines = markdown_text.lstrip(BYTE_ORDER_MARK).splitlines()
    all_fence_indexes = [
        each_index
        for each_index, each_line in enumerate(all_lines)
        if each_line.strip() == FRONTMATTER_FENCE
    ]
    if len(all_fence_indexes) < 2 or all_fence_indexes[0] != 0:
        return {}, markdown_text
    closing_index = all_fence_indexes[1]
    body = LINE_SEPARATOR.join(all_lines[closing_index + 1 :])
    return _frontmatter_fields(all_lines[1:closing_index]), body


def _listing_line(all_frontmatter_fields: dict[str, str]) -> str:
    return LISTING_LINE_TEMPLATE.format(
        name=all_frontmatter_fields.get(NAME_KEY, ""),
        description=all_frontmatter_fields.get(DESCRIPTION_KEY, ""),
    )


def _system_prompt_characters(package_root: Path) -> int:
    agent_path = package_root.joinpath(*ALL_AGENTS_DIRECTORY_PARTS, SESSION_AGENT_FILE_NAME)
    return len(_split_frontmatter(agent_path.read_text(encoding=UTF8_ENCODING))[1])


def _instruction_file_characters(package_root: Path) -> int:
    all_paths = [package_root / AGENT_INSTRUCTIONS_FILE_NAME]
    all_paths.extend(sorted((package_root / RULES_DIRECTORY_NAME).rglob(MARKDOWN_GLOB)))
    total_characters = 0
    for each_path in all_paths:
        if not each_path.is_file():
            continue
        each_text = each_path.read_text(encoding=UTF8_ENCODING)
        if PATHS_KEY not in _split_frontmatter(each_text)[0]:
            total_characters += len(each_text)
    return total_characters


def _skill_listing_characters(package_root: Path) -> int:
    all_manifests = package_root.joinpath(*ALL_SKILLS_DIRECTORY_PARTS).glob(
        f"*/{SKILL_MANIFEST_FILE_NAME}"
    )
    total_characters = 0
    for each_manifest in sorted(all_manifests):
        all_fields = _split_frontmatter(each_manifest.read_text(encoding=UTF8_ENCODING))[0]
        if all_fields.get(MODEL_INVOCATION_OFF_KEY, "").lower() != TRUE_TEXT:
            total_characters += len(_listing_line(all_fields))
    return total_characters


def _agent_listing_characters(package_root: Path) -> int:
    all_agents = package_root.joinpath(*ALL_AGENTS_DIRECTORY_PARTS).glob(MARKDOWN_GLOB)
    total_characters = 0
    for each_agent in sorted(all_agents):
        if each_agent.name == AGENT_INSTRUCTIONS_FILE_NAME:
            continue
        all_fields = _split_frontmatter(each_agent.read_text(encoding=UTF8_ENCODING))[0]
        if NAME_KEY in all_fields:
            total_characters += len(_listing_line(all_fields))
    return total_characters


def projection_by_block(package_root: Path) -> dict[str, int]:
    """Return the characters of each always-loaded block the package projects.

    A folded or literal frontmatter description counts as its lines joined by spaces,
    the way the skill listing shows it.

    Args:
        package_root: The claude-dev-env package folder.

    Returns:
        Each block name with its character count.
    """
    return {
        SYSTEM_PROMPT_BLOCK: _system_prompt_characters(package_root),
        INSTRUCTION_FILES_BLOCK: _instruction_file_characters(package_root),
        SKILL_LISTING_BLOCK: _skill_listing_characters(package_root),
        AGENT_LISTING_BLOCK: _agent_listing_characters(package_root),
    }


def main(all_arguments: Sequence[str]) -> int:
    """Print the projection, and with ``--check`` exit 1 when it is over the ceiling.

    Args:
        all_arguments: The command-line arguments after the program name.

    Returns:
        The process exit code.
    """
    parser = argparse.ArgumentParser(description=COMMAND_DESCRIPTION)
    parser.add_argument(CHECK_FLAG, action="store_true", help=CHECK_HELP)
    parser.add_argument(
        PACKAGE_ROOT_FLAG,
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help=PACKAGE_ROOT_HELP,
    )
    parsed = parser.parse_args(all_arguments)
    session_agent_path = parsed.package_root.joinpath(
        *ALL_AGENTS_DIRECTORY_PARTS, SESSION_AGENT_FILE_NAME
    )
    if not session_agent_path.is_file():
        print(MISSING_SESSION_AGENT_TEMPLATE.format(path=session_agent_path))
        return FAILURE_EXIT_CODE
    all_blocks = projection_by_block(parsed.package_root)
    total_characters = sum(all_blocks.values())
    print(TOTAL_LINE_TEMPLATE.format(total=total_characters, ceiling=START_CONTEXT_CHARACTER_CEILING))
    for each_block, each_characters in all_blocks.items():
        print(BLOCK_LINE_TEMPLATE.format(block=each_block, characters=each_characters))
    if parsed.check and total_characters > START_CONTEXT_CHARACTER_CEILING:
        print(OVER_CEILING_TEMPLATE.format(excess=total_characters - START_CONTEXT_CHARACTER_CEILING))
        return FAILURE_EXIT_CODE
    return SUCCESS_EXIT_CODE


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
