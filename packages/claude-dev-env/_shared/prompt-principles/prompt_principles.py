#!/usr/bin/env python3
"""Single-source working principles loader and CLI."""

from __future__ import annotations

import re
import sys
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

_FILE = Path(__file__).resolve().parent / "principles.md"
_UTF8 = "utf-8"
_BULLET = "- "
_SECTION = re.compile(r"(?ims)^#+ +working principles.*?(?=^#+ |^</details>|\Z)")


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


@lru_cache
def _principles() -> tuple[str, tuple[str, ...]]:
    text = _FILE.read_text(encoding=_UTF8).strip()
    return text, tuple(_norm(each.removeprefix(_BULLET)) for each in text.splitlines() if each.startswith(_BULLET))


def load_principles() -> str:
    """Return the working principles block."""
    return _principles()[0]


def has_principles(text: str) -> bool:
    """Return whether text holds every principle bullet.

    Args:
        text: Prompt or handoff text.

    Returns:
        True when every canonical bullet is present.
    """
    block, all_bullets = _principles()
    if block in text:
        return True
    norm = _norm(text)
    return bool(all_bullets) and all(each in norm for each in all_bullets)


def strip_principles(text: str) -> str:
    """Remove any working principles section from text.

    Args:
        text: Prompt or handoff text.

    Returns:
        Text without its working principles section.
    """
    return re.sub(r"\n{3,}", "\n\n", _SECTION.sub("", text)).strip()


def ensure_principles(text: str) -> str:
    """Return text carrying the working principles block once.

    Args:
        text: Prompt or handoff text.

    Returns:
        Text carrying the canonical block once.
    """
    if has_principles(text):
        return text
    block, base = load_principles(), strip_principles(text)
    return f"{base}\n\n{block}" + ("\n" if text.endswith("\n") else "") if base else f"{block}\n"


def main(all_arguments: Sequence[str]) -> int:
    """Run print, check, or inject and return exit code.

    Args:
        all_arguments: Command arguments.

    Returns:
        Zero on success, or one when check fails.

    Raises:
        SystemExit: On invalid arguments.
    """
    match list(all_arguments):
        case ["print"]:
            sys.stdout.buffer.write((load_principles() + "\n").encode(_UTF8))
            return 0
        case ["check", target]:
            return 0 if has_principles(Path(target).read_text(encoding=_UTF8)) else 1
        case ["inject", target]:
            sys.stdout.buffer.write(ensure_principles(Path(target).read_text(encoding=_UTF8)).encode(_UTF8))
            return 0
        case ["inject", target, "-o" | "--output", output]:
            Path(output).write_text(ensure_principles(Path(target).read_text(encoding=_UTF8)), encoding=_UTF8, newline="\n")
            return 0
        case _:
            raise SystemExit(2)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
