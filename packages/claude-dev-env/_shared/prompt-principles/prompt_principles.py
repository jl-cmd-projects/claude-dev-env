#!/usr/bin/env python3
"""Load, inject, and verify the single-source working principles block."""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

_PRINCIPLES_PATH = Path(__file__).resolve().parent / "principles.md"
_UTF8 = "utf-8"
_BULLET_PREFIX = "- "
_SECTION_PATTERN = re.compile(
    r"(?:^|\n)#{1,6}[ \t]+working principles[ \t]*\n(?:(?!^#{1,6}[ \t]+\S|^[ \t]*</details>).)*(?:\n|$)",
    re.IGNORECASE | re.MULTILINE | re.DOTALL,
)


@lru_cache
def _principles() -> tuple[str, tuple[re.Pattern[str], ...]]:
    text = _PRINCIPLES_PATH.read_text(encoding=_UTF8).strip()
    all_patterns = tuple(
        re.compile(r"\s+".join(re.escape(each_word) for each_word in each_line.removeprefix(_BULLET_PREFIX).split()), re.IGNORECASE)
        for each_line in text.splitlines()
        if each_line.startswith(_BULLET_PREFIX)
    )
    return text, all_patterns


def load_principles() -> str:
    """Read and return the canonical working principles Markdown block."""
    return _principles()[0]


def has_principles(text: str) -> bool:
    """Return whether ``text`` carries every bullet from ``principles.md``."""
    all_patterns = _principles()[1]
    return bool(all_patterns) and all(each_pattern.search(text) for each_pattern in all_patterns)


def strip_principles(text: str) -> str:
    """Remove any existing ``Working principles`` section from ``text``."""
    return re.sub(r"\n{3,}", "\n\n", _SECTION_PATTERN.sub("\n", text)).strip()


def ensure_principles(text: str) -> str:
    """Return ``text`` carrying the canonical working principles block once.

    Args:
        text: Prompt, handoff, or brief text.

    Returns:
        Text containing the canonical working principles block once.
    """
    if has_principles(text):
        return text
    block, base = load_principles(), strip_principles(text)
    if not base:
        return block + "\n"
    return f"{base}\n\n{block}" + ("\n" if text.endswith("\n") else "")


def main(all_arguments: Sequence[str]) -> int:
    """Run ``print``, ``check``, or ``inject`` and return the exit code.

    Args:
        all_arguments: CLI arguments.

    Returns:
        Zero on success, or one when ``check`` fails.
    """
    parser = argparse.ArgumentParser(description="Print, check, or inject working principles.")
    parser.add_argument("action", choices=("print", "check", "inject"))
    parser.add_argument("target", nargs="?", type=Path)
    parser.add_argument("-o", "--output", type=Path)
    parsed = parser.parse_args(all_arguments)
    if parsed.action == "print":
        sys.stdout.buffer.write((load_principles() + "\n").encode(_UTF8))
        return 0
    if parsed.target is None:
        parser.error("target is required")
    target_text = parsed.target.read_text(encoding=_UTF8)
    if parsed.action == "check":
        if has_principles(target_text):
            return 0
        sys.stderr.buffer.write(b"Missing or outdated Working principles block.\n")
        return 1
    updated = ensure_principles(target_text)
    if parsed.output is None:
        sys.stdout.buffer.write(updated.encode(_UTF8))
    else:
        parsed.output.write_text(updated, encoding=_UTF8, newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
