"""Packager and validator for single-file offline WebGL2 HTML data decks."""

from __future__ import annotations

import argparse
import base64
import json
import re
import sys
from pathlib import Path
from typing import Mapping

FONT_MIME_BY_SUFFIX: Mapping[str, str] = {
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
}

ASSET_MIME_BY_SUFFIX: Mapping[str, str] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".json": "application/json",
    ".bin": "application/octet-stream",
}

EXTERNAL_TAG_PATTERN = re.compile(
    r'<(?:script|link|img|audio|video)\b[^>]+(?:src|href)=["\'](https?:)?//',
    re.IGNORECASE,
)

REQUIRED_STAGE_MARKERS: tuple[tuple[str, str], ...] = (
    ('id="stage"', "Missing <canvas id=\"stage\"> element"),
    ('id="ui"', "Missing <div id=\"ui\"> presenter container"),
)


def encode_directory_as_data_uris(
    directory: Path | None,
    mime_map: Mapping[str, str],
) -> dict[str, str]:
    """Encode matching files in a directory into a filename-to-data-URI dictionary."""
    if directory is None or not directory.exists():
        return {}
    encoded: dict[str, str] = {}
    for file_path in sorted(directory.iterdir()):
        if not file_path.is_file():
            continue
        mime_type = mime_map.get(file_path.suffix.lower())
        if mime_type is None:
            continue
        payload = base64.b64encode(file_path.read_bytes()).decode("ascii")
        encoded[file_path.name] = f"data:{mime_type};base64,{payload}"
    return encoded


def build_single_file_html(
    title: str,
    css_paths: list[Path],
    js_paths: list[Path],
    fonts_dir: Path | None = None,
    assets_dir: Path | None = None,
) -> str:
    """Assemble CSS, base64 font/asset maps, and JS bundles into one HTML document."""
    css_text = "\n".join(path.read_text(encoding="utf-8") for path in css_paths)
    js_text = "\n".join(path.read_text(encoding="utf-8") for path in js_paths)
    fonts_map = encode_directory_as_data_uris(fonts_dir, FONT_MIME_BY_SUFFIX)
    assets_map = encode_directory_as_data_uris(assets_dir, ASSET_MIME_BY_SUFFIX)
    fonts_json = json.dumps(fonts_map, separators=(",", ":"))
    assets_json = json.dumps(assets_map, separators=(",", ":"))

    return (
        "<!doctype html><html><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1,viewport-fit=cover\">"
        f"<title>{title}</title>\n"
        f"<style>\n{css_text}\n</style>\n"
        "</head><body>\n"
        "<canvas id=\"stage\" tabindex=\"0\" aria-label=\"The presentation\"></canvas>\n"
        "<div id=\"ui\"></div>\n"
        f"<script>window.__FONTS={fonts_json};window.__ASSETS={assets_json};</script>\n"
        f"<script>\n{js_text}\n</script>\n"
        "</body></html>\n"
    )


def validate_html_bundle(html_text: str) -> list[str]:
    """Return a list of structural or offline-portability errors found in an HTML deck."""
    errors: list[str] = []
    for marker, message in REQUIRED_STAGE_MARKERS:
        if marker not in html_text:
            errors.append(message)
    external_match = EXTERNAL_TAG_PATTERN.search(html_text)
    if external_match is not None:
        errors.append(f"External network asset reference detected: {external_match.group(0)}")
    if "window.__FONTS" not in html_text:
        errors.append("Missing window.__FONTS inline font registry")
    return errors


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI flags for building or validating a single-file HTML presentation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate-only", type=Path, help="Validate an existing HTML bundle")
    parser.add_argument("--title", default="Data Presentation", help="HTML document title")
    parser.add_argument("--css", type=Path, nargs="*", default=[], help="CSS files to inline")
    parser.add_argument("--js", type=Path, nargs="*", default=[], help="JS files to inline in order")
    parser.add_argument("--fonts-dir", type=Path, help="Directory of .woff2/.woff/.ttf fonts")
    parser.add_argument("--assets-dir", type=Path, help="Directory of raster/SVG/JSON assets")
    parser.add_argument("--output", type=Path, help="Destination single-file .html path")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run CLI bundling or validation and exit with status code 0 on success."""
    args = parse_args(argv)
    if args.validate_only is not None:
        content = args.validate_only.read_text(encoding="utf-8")
        issues = validate_html_bundle(content)
        if issues:
            for issue in issues:
                print(f"FAIL: {issue}", file=sys.stderr)
            return 1
        print(f"OK: {args.validate_only} ({len(content):,} chars, offline-clean)")
        return 0

    if args.output is None or not args.js:
        print("FAIL: --output and at least one --js file are required when building", file=sys.stderr)
        return 1

    html_out = build_single_file_html(
        title=args.title,
        css_paths=args.css,
        js_paths=args.js,
        fonts_dir=args.fonts_dir,
        assets_dir=args.assets_dir,
    )
    issues = validate_html_bundle(html_out)
    if issues:
        for issue in issues:
            print(f"FAIL: {issue}", file=sys.stderr)
        return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(html_out, encoding="utf-8")
    print(f"WROTE: {args.output} ({len(html_out):,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
