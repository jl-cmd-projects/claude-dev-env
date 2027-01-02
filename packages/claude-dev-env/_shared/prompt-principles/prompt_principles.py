#!/usr/bin/env python3
"""Load, inject, and verify the single-source working principles block.

Every prompt generator reads ``principles.md`` beside this module so generated
prompts, handoffs, and worker briefs carry the standing principles from one
authoritative file with zero copied text.

::

    load_principles()             -> "## Working principles\\n\\n- **Hot paths:** ..."
    ensure_principles("Goal: X")  -> "Goal: X\\n\\n## Working principles\\n\\n..."
    has_principles(built_text)    -> True
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Sequence
from pathlib import Path

_MODULE_DIR = str(Path(__file__).resolve().parent)
if _MODULE_DIR not in sys.path:
    sys.path.insert(0, _MODULE_DIR)

from prompt_principles_constants.config.constants import (
    ALL_SHARED_RELATIVE_PARTS,
    BULLET_PREFIX,
    CLAUDE_CONFIG_DIR_ENV,
    CLAUDE_DEV_ENV_ROOT_ENV,
    DEFAULT_CLAUDE_DIR_NAME,
    FAILURE_EXIT_CODE,
    MISSING_PRINCIPLES_MESSAGE,
    NEWLINE,
    PARAGRAPH_BREAK,
    PRINCIPLES_FILENAME,
    PRINCIPLES_HEADING,
    PRINCIPLES_SECTION_PATTERN,
    SUCCESS_EXIT_CODE,
    UTF8_ENCODING,
    WHITESPACE_PATTERN,
)


def _candidate_paths() -> list[Path]:
    all_candidates: list[Path] = [Path(__file__).resolve().parent / PRINCIPLES_FILENAME]
    env_dev_root = os.environ.get(CLAUDE_DEV_ENV_ROOT_ENV, "").strip()
    if env_dev_root:
        all_candidates.append(Path(env_dev_root).joinpath(*ALL_SHARED_RELATIVE_PARTS, PRINCIPLES_FILENAME))
    env_config_dir = os.environ.get(CLAUDE_CONFIG_DIR_ENV, "").strip()
    if env_config_dir:
        all_candidates.append(Path(env_config_dir).joinpath(*ALL_SHARED_RELATIVE_PARTS, PRINCIPLES_FILENAME))
    all_candidates.append(
        Path.home().joinpath(DEFAULT_CLAUDE_DIR_NAME, *ALL_SHARED_RELATIVE_PARTS, PRINCIPLES_FILENAME)
    )
    return all_candidates


def principles_path() -> Path:
    """Return the first existing path to the single-source ``principles.md`` file.

    Returns:
        Path to ``principles.md``.

    Raises:
        FileNotFoundError: When no copy of ``principles.md`` exists on disk.
    """
    for each_path in _candidate_paths():
        if each_path.is_file():
            return each_path
    raise FileNotFoundError(f"Could not locate {PRINCIPLES_FILENAME} under _shared/prompt-principles")


def load_principles() -> str:
    """Read and return the canonical working principles Markdown block.

    Returns:
        The trimmed Markdown text of ``principles.md``.
    """
    return principles_path().read_text(encoding=UTF8_ENCODING).strip()


def _normalized(text: str) -> str:
    return WHITESPACE_PATTERN.sub(" ", text).strip().lower()


def required_bullets() -> tuple[str, ...]:
    """Parse each required bullet body from ``principles.md``.

    Returns:
        Tuple of each bullet body text in file order.
    """
    return tuple(
        each_line[len(BULLET_PREFIX) :].strip()
        for each_line in load_principles().splitlines()
        if each_line.startswith(BULLET_PREFIX)
    )


def has_principles(text: str) -> bool:
    """Return whether ``text`` carries every bullet from ``principles.md``.

    Args:
        text: Prompt, handoff, or brief text to inspect.

    Returns:
        True when every canonical bullet appears with normalized spacing.
    """
    normalized_text = _normalized(text)
    all_bullets = required_bullets()
    return bool(all_bullets) and all(
        _normalized(each_bullet) in normalized_text for each_bullet in all_bullets
    )


def strip_principles(text: str) -> str:
    """Remove any existing ``Working principles`` section from ``text``.

    Args:
        text: Document text that may hold a ``Working principles`` section.

    Returns:
        The text with that section removed and excess blank lines collapsed.
    """
    cleaned = PRINCIPLES_SECTION_PATTERN.sub(NEWLINE, text)
    return re.sub(r"\n{3,}", PARAGRAPH_BREAK, cleaned).strip()


def ensure_principles(text: str) -> str:
    """Return ``text`` carrying the current canonical working principles block once.

    Args:
        text: Prompt, handoff, or brief text.

    Returns:
        Text containing the canonical ``Working principles`` block once.
    """
    canonical_block = load_principles()
    if has_principles(text):
        return text
    base_text = strip_principles(text)
    if not base_text:
        return canonical_block + NEWLINE
    trailing_newline = NEWLINE if text.endswith(NEWLINE) else ""
    return base_text + PARAGRAPH_BREAK + canonical_block + trailing_newline


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Print, check, or inject working principles.")
    subparsers = parser.add_subparsers(dest="action", required=True)
    subparsers.add_parser("print", help="Print the canonical working principles block.")
    check_parser = subparsers.add_parser("check", help="Exit 0 if a file carries the principles.")
    check_parser.add_argument("target", type=Path)
    inject_parser = subparsers.add_parser("inject", help="Ensure a file carries the principles.")
    inject_parser.add_argument("target", type=Path)
    inject_parser.add_argument("-o", "--output", type=Path, default=None)
    return parser


def _write_stdout(text: str) -> None:
    sys.stdout.buffer.write(text.encode(UTF8_ENCODING))
    sys.stdout.buffer.flush()


def _write_stderr(text: str) -> None:
    sys.stderr.buffer.write(text.encode(UTF8_ENCODING))
    sys.stderr.buffer.flush()


def main(all_arguments: Sequence[str]) -> int:
    """Run ``print``, ``check``, or ``inject`` and return the process exit code.

    Args:
        all_arguments: CLI argument sequence.

    Returns:
        Zero on success, or ``FAILURE_EXIT_CODE`` when ``check`` fails.
    """
    parsed = _build_parser().parse_args(all_arguments)
    if parsed.action == "print":
        _write_stdout(load_principles() + NEWLINE)
        return SUCCESS_EXIT_CODE
    target_text = parsed.target.read_text(encoding=UTF8_ENCODING)
    if parsed.action == "check":
        if has_principles(target_text):
            return SUCCESS_EXIT_CODE
        _write_stderr(MISSING_PRINCIPLES_MESSAGE + NEWLINE)
        return FAILURE_EXIT_CODE
    updated = ensure_principles(target_text)
    if parsed.output is None:
        _write_stdout(updated)
    else:
        parsed.output.write_text(updated, encoding=UTF8_ENCODING, newline=NEWLINE)
    return SUCCESS_EXIT_CODE


__all__ = [
    "PRINCIPLES_HEADING",
    "ensure_principles",
    "has_principles",
    "load_principles",
    "main",
    "principles_path",
    "required_bullets",
    "strip_principles",
]


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
