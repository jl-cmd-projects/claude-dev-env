"""Settings shared by the WebGL presentation bundler and validator."""

import re
from collections.abc import Mapping

ALL_FONT_MIME_BY_SUFFIX: Mapping[str, str] = {
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
}

ALL_ASSET_MIME_BY_SUFFIX: Mapping[str, str] = {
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

ALL_REQUIRED_STAGE_MARKERS: tuple[tuple[str, str], ...] = (
    ('id="stage"', "Missing <canvas id=\"stage\"> element"),
    ('id="ui"', "Missing <div id=\"ui\"> presenter container"),
)

INLINE_SEPARATOR = "\n"
