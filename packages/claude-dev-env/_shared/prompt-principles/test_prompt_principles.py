"""Tests for the single-source prompt-principles loader and CLI."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_MODULE_DIR = str(Path(__file__).resolve().parent)
if _MODULE_DIR not in sys.path:
    sys.path.insert(0, _MODULE_DIR)

import prompt_principles as pp


def test_principles_path_and_load_read_single_source_file() -> None:
    resolved = pp.principles_path()
    assert resolved.name == "principles.md"
    assert resolved.is_file()
    text = pp.load_principles()
    assert text.startswith(pp.PRINCIPLES_HEADING)
    bullets = pp.required_bullets()
    assert len(bullets) == 4
    assert any("hot path" in each.lower() for each in bullets)
    assert any("root causes" in each.lower() for each in bullets)
    assert any("hardware limits" in each.lower() for each in bullets)
    assert any("routine reversible steps" in each.lower() for each in bullets)


def test_has_principles_fails_when_any_bullet_is_dropped() -> None:
    full_text = pp.load_principles()
    assert pp.has_principles(full_text)
    for each_bullet in pp.required_bullets():
        mutated = full_text.replace(each_bullet, "shortened line")
        assert not pp.has_principles(mutated)


def test_strip_and_ensure_principles_are_idempotent_and_refresh_stale_sections() -> None:
    draft = "Goal: ship the parser fix.\n"
    first = pp.ensure_principles(draft)
    assert pp.has_principles(first)
    assert first.count(pp.PRINCIPLES_HEADING) == 1
    assert pp.ensure_principles(first) == first
    assert pp.strip_principles(first) == "Goal: ship the parser fix."

    stale = "Goal: ship the parser fix.\n\n## Working principles\n\n- Old stale bullet.\n"
    refreshed = pp.ensure_principles(stale)
    assert pp.has_principles(refreshed)
    assert "Old stale bullet." not in refreshed
    assert refreshed.count(pp.PRINCIPLES_HEADING) == 1


def test_cli_print_check_and_inject(tmp_path: Path) -> None:
    script = Path(pp.__file__)
    printed = subprocess.run(
        [sys.executable, str(script), "print"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert pp.has_principles(printed.stdout)

    draft = tmp_path / "draft.md"
    built = tmp_path / "built.md"
    draft.write_text("Goal: speed up ingestion.\n", encoding="utf-8")

    assert pp.main(["check", str(draft)]) == 1
    assert pp.main(["inject", str(draft), "-o", str(built)]) == 0
    assert pp.main(["check", str(built)]) == 0
    assert pp.has_principles(built.read_text(encoding="utf-8"))
