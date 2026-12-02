"""Check the installed WebGL deck bundler's CLI contract."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest


def _run_bundler(*all_options: str) -> subprocess.CompletedProcess[str]:
    script_path = (
        Path(__file__).resolve().parents[1]
        / "packages/claude-dev-env/.agents/skills/webgl-presents/scripts/bundle_single_html.py"
    )
    return subprocess.run(
        [sys.executable, str(script_path), *all_options],
        capture_output=True,
        text=True,
        check=False,
    )


def test_bundles_and_validates_a_deck(tmp_path: Path) -> None:
    script_path = tmp_path / "deck.js"
    script_path.write_text("window.ready = true;", encoding="utf-8")
    output_path = tmp_path / "deck.html"

    build = _run_bundler("--js", str(script_path), "--output", str(output_path), "--title", "A & B")
    assert build.returncode == 0, build.stderr
    assert "<title>A &amp; B</title>" in output_path.read_text(encoding="utf-8")
    assert _run_bundler("--validate-only", str(output_path)).returncode == 0


def test_bundles_semicolonless_iifes_as_separate_statements(tmp_path: Path) -> None:
    vendor_path = tmp_path / "vendor.js"
    deck_path = tmp_path / "deck.js"
    output_path = tmp_path / "deck.html"
    vendor_path.write_text("(() => { window.vendor = true })()", encoding="utf-8")
    deck_path.write_text("(() => { window.ready = window.vendor })()", encoding="utf-8")

    build = _run_bundler("--js", str(vendor_path), str(deck_path), "--output", str(output_path))
    assert build.returncode == 0, build.stderr
    assert ")()\n;\n(() =>" in output_path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("markup", "message"),
    (
        (
            '<canvas id="stage"></canvas><div id="ui"></div><script>window.__FONTS={};</script>'
            '<img src = "https://example.com/chart.jpg">',
            "External network asset reference",
        ),
        (
            '<canvas id="stage"></canvas><div id="ui"></div><script>window.__FONTS={};</script>'
            '<img srcset="local.jpg 1x, https://example.com/chart.jpg 2x">',
            "External network asset reference",
        ),
        (
            '<template><canvas id="stage"></canvas><div id="ui"></div><script>window.__FONTS={};</script></template>',
            "Missing <canvas",
        ),
        (
            '<!-- <canvas id="stage"></canvas><div id="ui"></div><script>window.__FONTS={};</script> -->',
            "Missing <canvas",
        ),
    ),
)
def test_validate_reports_invalid_deck(tmp_path: Path, markup: str, message: str) -> None:
    output_path = tmp_path / "deck.html"
    output_path.write_text(markup, encoding="utf-8")

    validation = _run_bundler("--validate-only", str(output_path))
    assert validation.returncode == 1
    assert message in validation.stderr


@pytest.mark.parametrize(
    "script_text",
    (
        'window.example = "Example syntax: </script>";',
        "window.ready = true;\n// <!-- <script",
    ),
)
def test_bundler_rejects_javascript_that_breaks_the_script_element(tmp_path: Path, script_text: str) -> None:
    script_path = tmp_path / "deck.js"
    script_path.write_text(script_text, encoding="utf-8")
    output_path = tmp_path / "deck.html"

    build = _run_bundler("--js", str(script_path), "--output", str(output_path))
    assert build.returncode == 1
    assert "JavaScript must be safe to inline" in build.stderr
    assert not output_path.exists()


def test_accepts_text_that_does_not_close_script_or_style(tmp_path: Path) -> None:
    script_path = tmp_path / "deck.js"
    style_path = tmp_path / "deck.css"
    output_path = tmp_path / "deck.html"
    script_path.write_text('window.example = "</scripture> <!-- a note -->";', encoding="utf-8")
    style_path.write_text('body::after { content: "</stylesheet>"; }', encoding="utf-8")

    build = _run_bundler("--js", str(script_path), "--css", str(style_path), "--output", str(output_path))
    assert build.returncode == 0, build.stderr
    assert _run_bundler("--validate-only", str(output_path)).returncode == 0
