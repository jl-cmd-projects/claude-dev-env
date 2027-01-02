"""Tests for the single-source prompt-principles loader and CLI."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_MODULE_DIR = str(Path(__file__).resolve().parent)
if _MODULE_DIR not in sys.path:
    sys.path.insert(0, _MODULE_DIR)

import prompt_principles as pp


def test_load_and_has_principles_verify_every_canonical_bullet() -> None:
    text = pp.load_principles()
    assert text.startswith("## Working principles")
    all_bullets = [each_line[2:].strip() for each_line in text.splitlines() if each_line.startswith("- ")]
    assert len(all_bullets) == 4
    for each_phrase in ("hot path", "root causes", "hardware limits", "routine reversible steps"):
        assert each_phrase in text.lower()
    assert pp.has_principles(text)
    for each_bullet in all_bullets:
        assert not pp.has_principles(text.replace(each_bullet, "shortened line"))


def test_strip_and_ensure_principles_are_idempotent_and_refresh_stale_sections() -> None:
    first = pp.ensure_principles("Goal: ship the parser fix.\n")
    assert pp.has_principles(first) and first.count("## Working principles") == 1
    assert pp.ensure_principles(first) == first
    assert pp.strip_principles(first) == "Goal: ship the parser fix."
    stale = "Goal: ship the parser fix.\n\n## Working principles\n\n- Old stale bullet.\n"
    refreshed = pp.ensure_principles(stale)
    assert pp.has_principles(refreshed) and "Old stale bullet." not in refreshed
    assert refreshed.count("## Working principles") == 1


def test_cli_print_check_and_inject(tmp_path: Path) -> None:
    printed = subprocess.run([sys.executable, pp.__file__, "print"], capture_output=True, text=True, check=True)
    assert pp.has_principles(printed.stdout)
    draft, built = tmp_path / "draft.md", tmp_path / "built.md"
    draft.write_text("Goal: speed up ingestion.\n", encoding="utf-8")
    assert pp.main(["check", str(draft)]) == 1
    assert pp.main(["inject", str(draft), "-o", str(built)]) == 0
    assert pp.main(["check", str(built)]) == 0
    assert pp.has_principles(built.read_text(encoding="utf-8"))
