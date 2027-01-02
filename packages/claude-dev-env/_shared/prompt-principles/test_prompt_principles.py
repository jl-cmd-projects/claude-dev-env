"""Tests for prompt_principles."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prompt_principles as pp


def test_prompt_principles(tmp_path: Path) -> None:
    text = pp.load_principles()
    all_bullets = [each[2:] for each in text.splitlines() if each.startswith("- ")]
    assert text.startswith("## Working principles") and len(all_bullets) == 4
    assert all(each in text.lower() for each in ("hot path", "root causes", "hardware limits", "routine reversible steps"))
    assert pp.has_principles(text) and not any(pp.has_principles(text.replace(each, "x")) for each in all_bullets)
    first = pp.ensure_principles("Goal.\n")
    assert pp.has_principles(first) and first.count("## Working principles") == 1 and pp.ensure_principles(first) == first
    assert pp.strip_principles(first) == "Goal."
    stale = pp.ensure_principles("Goal.\n\n## Working principles\n\n- Old.\n")
    assert pp.has_principles(stale) and "Old." not in stale and stale.count("## Working principles") == 1
    assert pp.has_principles(subprocess.check_output([sys.executable, pp.__file__, "print"], text=True))
    draft, built = tmp_path / "a.md", tmp_path / "b.md"
    draft.write_text("Goal.\n", encoding="utf-8")
    assert pp.main(["check", str(draft)]) == 1
    assert pp.main(["inject", str(draft), "-o", str(built)]) == 0
    assert pp.main(["check", str(built)]) == 0 and pp.has_principles(built.read_text(encoding="utf-8"))
