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

ALL_NETWORK_ASSET_ATTRIBUTES = {
    "audio": ("src",),
    "embed": ("src",),
    "iframe": ("src",),
    "img": ("src", "srcset"),
    "input": ("src",),
    "link": ("href", "imagesrcset"),
    "object": ("data",),
    "script": ("src",),
    "source": ("src", "srcset"),
    "track": ("src",),
    "video": ("src", "poster"),
}

ALL_NETWORK_URL_PREFIXES = ("http://", "https://", "//")
ALL_REQUIRED_STAGE_ELEMENTS = {
    ("canvas", "stage"): 'Missing <canvas id="stage"> element',
    ("div", "ui"): 'Missing <div id="ui"> presenter container',
}

INLINE_SEPARATOR = "\n"
JAVASCRIPT_SEPARATOR = "\n;\n"

UNSAFE_SCRIPT_MARKUP = re.compile(
    r"</script(?=[\t\n\f\r />]|\Z)|<!--(?:(?!-->).)*?<script(?=[\t\n\f\r />]|\Z)",
    re.IGNORECASE | re.DOTALL,
)
UNSAFE_STYLE_MARKUP = re.compile(r"</style(?=[\t\n\f\r />]|\Z)", re.IGNORECASE)
SRCSET_NETWORK_URL = re.compile(r"(?:^|,)\s*(?:https?:)?//", re.IGNORECASE)
ALL_SRCSET_ATTRIBUTES = frozenset(("srcset", "imagesrcset"))
