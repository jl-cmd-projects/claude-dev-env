#!/usr/bin/env python3
"""Load, inject, and verify the single-source working principles block."""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

_PRINCIPLES_FILENAME = "principles.md"
_UTF8 = "utf-8"
_BULLET_PREFIX = "- "
_SECTION_PATTERN = re.compile(
    r"(?:^|\n)#{1,6}[ \t]+working principles[ \t]*\n"
    r"(?:(?!^#{1,6}[ \t]+\S|^[ \t]*</details>).)*(?:\n|$)",
    re.IGNORECASE | re.MULTILINE | re.DOTALL,
)


def _principles_path() -> Path:
    all_roots = [
        Path(__file__).resolve().parent,
        *(
            Path(os.environ[each_key].strip()) / "_shared" / "prompt-principles"
            for each_key in ("CLAUDE_DEV_ENV_ROOT", "CLAUDE_CONFIG_DIR")
            if os.environ.get(each_key, "").strip()
        ),
        Path.home() / ".claude" / "_shared" / "prompt-principles",
    ]
    for each_root in all_roots:
        candidate = each_root / _PRINCIPLES_FILENAME
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(f"Could not locate {_PRINCIPLES_FILENAME} under _shared/prompt-principles")


@lru_cache
def _cached_principles(path: Path) -> tuple[str, tuple[str, ...]]:
    text = path.read_text(encoding=_UTF8).strip()
    all_bullets = tuple(
        " ".join(each_line.removeprefix(_BULLET_PREFIX).lower().split())
        for each_line in text.splitlines()
        if each_line.startswith(_BULLET_PREFIX)
    )
    return text, all_bullets


def load_principles() -> str:
    """Read and return the canonical working principles Markdown block."""
    return _cached_principles(_principles_path())[0]


def has_principles(text: str) -> bool:
    """Return whether ``text`` carries every bullet from ``principles.md``."""
    all_bullets = _cached_principles(_principles_path())[1]
    normalized_text = " ".join(text.lower().split())
    return bool(all_bullets) and all(each_bullet in normalized_text for each_bullet in all_bullets)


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
    canonical_block = load_principles()
    base_text = strip_principles(text)
    if not base_text:
        return canonical_block + "\n"
    trailing_newline = "\n" if text.endswith("\n") else ""
    return f"{base_text}\n\n{canonical_block}{trailing_newline}"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Print, check, or inject working principles.")
    subparsers = parser.add_subparsers(dest="action", required=True)
    subparsers.add_parser("print")
    for each_action in ("check", "inject"):
        subparser = subparsers.add_parser(each_action)
        subparser.add_argument("target", type=Path)
        if each_action == "inject":
            subparser.add_argument("-o", "--output", type=Path, default=None)
    return parser


def main(all_arguments: Sequence[str]) -> int:
    """Run ``print``, ``check``, or ``inject`` and return the exit code.

    Args:
        all_arguments: CLI arguments.

    Returns:
        Zero on success, or one when ``check`` fails.
    """
    parsed = _build_parser().parse_args(all_arguments)
    if parsed.action == "print":
        sys.stdout.buffer.write((load_principles() + "\n").encode(_UTF8))
        return 0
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
