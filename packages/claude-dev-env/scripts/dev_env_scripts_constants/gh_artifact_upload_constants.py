"""Constants for the gh_artifact_upload script.

Per the project's configuration conventions, script-level scalar constants
live in dev_env_scripts_constants alongside timing.py.
"""

ARTIFACTS_RELEASE_TAG: str = "artifacts"
"""Release tag that holds durable post artifacts."""

ARTIFACTS_ROLLOVER_TAG_TEMPLATE: str = "{tag}-{ordinal}"
"""Tag of the second and later artifacts releases, such as artifacts-2."""

ARTIFACTS_RELEASE_ASSET_LIMIT: int = 900
"""File count that moves uploads to the next release. GitHub stops at 1,000."""

ARTIFACTS_RELEASE_TITLE: str = "Durable post artifacts"
"""Human-readable title for the artifacts release."""

ARTIFACTS_RELEASE_NOTES: str = (
    "Permanent storage for small pictures linked from GitHub issue and pull "
    "request posts. Job scratch directories are ephemeral and get cleaned soon "
    "after a run; assets uploaded to this prerelease persist so a durable post "
    "can link a stable URL."
)
"""Release body written when the artifacts release is first created."""

GH_BINARY_NAME: str = "gh"
"""The GitHub CLI executable name."""

ASSET_NAME_TIMESTAMP_FORMAT: str = "%Y%m%d_%H%M%S_%f"
"""strftime format for the timestamp prefix on an uploaded asset name."""

ASSET_NAME_TEMPLATE: str = "{timestamp}_{basename}"
"""Template joining the timestamp prefix and the source file basename."""

ASSET_NAME_REPLACED_CHARACTERS_PATTERN: str = r"[^A-Za-z0-9_+@-]+"
"""Runs of characters that become one separator in an asset name. The dot is
part of the set, so a run of dots becomes one dot."""

ASSET_NAME_SEPARATOR: str = "."
"""Stands in for each replaced run, and never ends an asset name."""

RELEASE_ASSETS_JSON_KEY: str = "assets"
"""``gh release view --json`` field holding the release's asset list."""

ASSET_URL_JSON_KEY: str = "url"
"""Asset field carrying the browser download URL GitHub serves."""

ASSET_NAME_JSON_KEY: str = "name"
"""Asset field carrying the name GitHub stores the file under."""

NOTES_FILE_SUFFIX: str = ".md"
"""Suffix for the temporary release-notes file."""

UTF8_ENCODING: str = "utf-8"
"""Text encoding for subprocess output and temp files."""

PNG_SUFFIX: str = ".png"
"""Suffix of a file the upload shrinks with oxipng before it sends."""

JPEG_FORMAT: str = "JPEG"
"""Pillow name of the one picture kind that never holds an animation."""

ALL_PICTURE_FORMATS_BY_SUFFIX: dict[str, str] = {
    PNG_SUFFIX: "PNG",
    ".jpg": JPEG_FORMAT,
    ".jpeg": JPEG_FORMAT,
    ".gif": "GIF",
    ".webp": "WEBP",
}
"""Pillow format of each picture kind the upload takes. The upload refuses the rest."""

ALL_PICTURE_ENDINGS_BY_FORMAT: dict[str, bytes] = {
    "PNG": b"\x00\x00\x00\x00IEND\xaeB`\x82",
    JPEG_FORMAT: b"\xff\xd9",
    "GIF": b";",
}
"""Last bytes of a whole picture. A WebP names its own length instead."""

WEBP_LENGTH_FIELD: slice = slice(4, 8)
"""Where a WebP holds the count of bytes after its first eight."""

WEBP_BYTES_BEFORE_COUNT: int = 8
"""Bytes at the start of a WebP that its own length leaves out."""

MAXIMUM_PICTURE_BYTES: int = 10_000_000
"""Largest picture the upload takes, in bytes."""

WORKING_FILE_HOME_MESSAGE: str = (
    "GitHub is not file storage. Save the file to Google Drive and share its "
    "Drive link. In a checkout that has tools/drive_upload.py, run: "
    "python -m tools.drive_upload <file> --project <name>"
)
"""Where a refused file belongs."""

NOT_A_PICTURE_MESSAGE: str = (
    "{name} is not a whole PNG, JPEG, GIF or WebP picture that matches its "
    "file ending and holds nothing else. "
    + WORKING_FILE_HOME_MESSAGE
)
"""Failure text for a file that is no picture of the kind its suffix names."""

PICTURE_TOO_LARGE_MESSAGE: str = (
    "{name} holds {size:,} bytes, over the {limit:,} byte limit for a picture. "
    "To show it in a post, upload a smaller copy. "
    + WORKING_FILE_HOME_MESSAGE
)
"""Failure text for a picture over the size limit."""

PILLOW_MISSING_MESSAGE: str = (
    "Pillow is not installed. Run: python -m pip install Pillow, then upload again."
)
"""Failure text when the upload has no Pillow to read the picture with."""

OXIPNG_BINARY_NAME: str = "oxipng"
"""The oxipng executable name, looked up on PATH."""

ALL_OXIPNG_LOSSLESS_ARGUMENTS: tuple[str, ...] = (
    "--opt",
    "4",
    "--strip",
    "none",
    "--nb",
    "--nc",
    "--quiet",
)
"""Oxipng options: a slow lossless search that keeps every chunk, the bit
depth, and the color type."""

OXIPNG_MISSING_MESSAGE: str = (
    "oxipng is not on PATH. Install the release binary from "
    "https://github.com/oxipng/oxipng/releases, then upload again."
)
"""Failure text when a PNG upload finds no oxipng to shrink it first."""

SIZE_REPORT_TEMPLATE: str = "{name}: {original_size} -> {optimized_size} bytes"
"""Line naming an upload and its size before and after oxipng."""
