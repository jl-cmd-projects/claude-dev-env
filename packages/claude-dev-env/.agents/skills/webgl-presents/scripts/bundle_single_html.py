"""Packager and validator for single-file offline WebGL2 HTML data decks."""

from __future__ import annotations

import argparse
import base64
import json
import sys
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from typing import Mapping

from config.webgl_bundle import (
    ALL_ASSET_MIME_BY_SUFFIX,
    ALL_FONT_MIME_BY_SUFFIX,
    ALL_NETWORK_ASSET_ATTRIBUTES,
    ALL_NETWORK_URL_PREFIXES,
    ALL_REQUIRED_STAGE_ELEMENTS,
    ALL_SRCSET_ATTRIBUTES,
    INLINE_SEPARATOR,
    JAVASCRIPT_SEPARATOR,
    SRCSET_NETWORK_URL,
    UNSAFE_SCRIPT_MARKUP,
    UNSAFE_STYLE_MARKUP,
)


class _DeckMarkup(HTMLParser):
    """Collect the deck's stage elements and external asset references."""

    def __init__(self) -> None:
        super().__init__()
        self.stage_elements: set[tuple[str, str]] = set()
        self.external_references: list[str] = []
        self.has_font_registry = False
        self._in_script = False
        self._template_depth = 0
        setattr(self, "handle_data", self._inspect_text)

    def _collect_element(self, tag: str, all_attributes: list[tuple[str, str | None]]) -> None:
        if tag == "template":
            self._template_depth += 1
        if self._template_depth:
            return
        self._in_script = tag == "script"
        all_by_name = dict(reversed(all_attributes))
        element_id = all_by_name.get("id")
        if element_id is not None:
            self.stage_elements.add((tag, element_id))
        for each_name in ALL_NETWORK_ASSET_ATTRIBUTES.get(tag, ()):
            url = all_by_name.get(each_name) or ""
            if each_name in ALL_SRCSET_ATTRIBUTES:
                is_network_url = SRCSET_NETWORK_URL.search(url) is not None
            else:
                is_network_url = url.lstrip().lower().startswith(ALL_NETWORK_URL_PREFIXES)
            if is_network_url:
                self.external_references.append(url)

    def _close_element(self, tag: str) -> None:
        if tag == "template" and self._template_depth:
            self._template_depth -= 1
        self._in_script = False

    def _inspect_text(self, text: str) -> None:
        if self._in_script and "window.__FONTS" in text:
            self.has_font_registry = True

    handle_starttag = _collect_element
    handle_endtag = _close_element


def _encode_inline_assets(
    directory: Path | None,
    all_mime_types: Mapping[str, str],
) -> dict[str, str]:
    """Encode matching files in a directory into a filename-to-data-URI dictionary."""
    if directory is None or not directory.exists():
        return {}
    encoded: dict[str, str] = {}
    for each_file_path in sorted(directory.iterdir()):
        if not each_file_path.is_file():
            continue
        mime_type = all_mime_types.get(each_file_path.suffix.lower())
        if mime_type is None:
            continue
        payload = base64.b64encode(each_file_path.read_bytes()).decode("ascii")
        encoded[each_file_path.name] = f"data:{mime_type};base64,{payload}"
    return encoded


def _build_single_file_html(
    title: str,
    all_css_paths: list[Path],
    all_js_paths: list[Path],
    fonts_dir: Path | None,
    assets_dir: Path | None,
) -> str:
    """Assemble CSS, base64 font/asset maps, and JS bundles into one HTML document."""
    css_text = INLINE_SEPARATOR.join(path.read_text(encoding="utf-8") for path in all_css_paths)
    js_text = JAVASCRIPT_SEPARATOR.join(path.read_text(encoding="utf-8") for path in all_js_paths)
    if UNSAFE_SCRIPT_MARKUP.search(js_text):
        raise ValueError("JavaScript must be safe to inline in a script element. Rebuild it with esbuild's inline-script support.")
    if UNSAFE_STYLE_MARKUP.search(css_text):
        raise ValueError("CSS must be safe to inline in a style element. Escape the literal closing style tag.")
    fonts_map = _encode_inline_assets(fonts_dir, ALL_FONT_MIME_BY_SUFFIX)
    assets_map = _encode_inline_assets(assets_dir, ALL_ASSET_MIME_BY_SUFFIX)
    fonts_json = json.dumps(fonts_map, separators=(",", ":")).replace("<", r"\u003c")
    assets_json = json.dumps(assets_map, separators=(",", ":")).replace("<", r"\u003c")

    return (
        "<!doctype html><html><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1,viewport-fit=cover\">"
        f"<title>{escape(title)}</title>\n"
        f"<style>\n{css_text}\n</style>\n"
        "</head><body>\n"
        "<canvas id=\"stage\" tabindex=\"0\" aria-label=\"The presentation\"></canvas>\n"
        "<div id=\"ui\"></div>\n"
        f"<script>window.__FONTS={fonts_json};window.__ASSETS={assets_json};</script>\n"
        f"<script>\n{js_text}\n</script>\n"
        "</body></html>\n"
    )


def _validate_html_bundle(html_text: str) -> list[str]:
    """Return a list of structural or offline-portability errors found in an HTML deck."""
    markup = _DeckMarkup()
    markup.feed(html_text)
    markup.close()
    errors = [
        each_message
        for each_element, each_message in ALL_REQUIRED_STAGE_ELEMENTS.items()
        if each_element not in markup.stage_elements
    ]
    errors.extend(
        f"External network asset reference detected: {each_url}"
        for each_url in markup.external_references
    )
    if not markup.has_font_registry:
        errors.append("Missing window.__FONTS inline font registry")
    return errors


def _parse_options() -> argparse.Namespace:
    """Parse CLI flags for building or validating a single-file HTML presentation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate-only", type=Path, help="Validate an existing HTML bundle")
    parser.add_argument("--title", default="Data Presentation", help="HTML document title")
    parser.add_argument("--css", type=Path, nargs="*", default=[], help="CSS files to inline")
    parser.add_argument("--js", type=Path, nargs="*", default=[], help="JS files to inline in order")
    parser.add_argument("--fonts-dir", type=Path, help="Directory of .woff2/.woff/.ttf/.otf fonts")
    parser.add_argument("--assets-dir", type=Path, help="Directory of raster/SVG/JSON assets")
    parser.add_argument("--output", type=Path, help="Destination single-file .html path")
    return parser.parse_args()


def _report_validation(html_text: str) -> bool:
    """Print validation failures and report whether the document passed."""
    issues = _validate_html_bundle(html_text)
    for each_issue in issues:
        print(f"FAIL: {each_issue}", file=sys.stderr)
    return not issues


def _main() -> int:
    """Run the bundler or validator requested on the command line."""
    options = _parse_options()
    if options.validate_only is not None:
        content = options.validate_only.read_text(encoding="utf-8")
        if not _report_validation(content):
            return 1
        print(f"OK: {options.validate_only} ({len(content):,} chars, offline-clean)")
        return 0

    if options.output is None or not options.js:
        print("FAIL: --output and at least one --js file are required when building", file=sys.stderr)
        return 1

    try:
        html_out = _build_single_file_html(
            title=options.title,
            all_css_paths=options.css,
            all_js_paths=options.js,
            fonts_dir=options.fonts_dir,
            assets_dir=options.assets_dir,
        )
    except (OSError, ValueError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    if not _report_validation(html_out):
        return 1

    options.output.parent.mkdir(parents=True, exist_ok=True)
    options.output.write_text(html_out, encoding="utf-8")
    print(f"WROTE: {options.output} ({len(html_out):,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
