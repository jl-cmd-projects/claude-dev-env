#!/usr/bin/env python3
"""Upload a small picture to a repo's durable 'artifacts' release and print its URL.

A durable GitHub post (issue, PR, comment, review) must not link a file under a
job scratch directory or worktree, because that scratch is cleaned soon after
the run while the post lives forever. A picture that a post shows belongs in a
permanent place instead. Working files belong on Google Drive, so this tool
refuses any other kind of file, and any picture over 10 MB, before it contacts
GitHub. It then ensures the repo has a prerelease tagged ``artifacts``,
shrinks a PNG losslessly with oxipng, uploads the file under a timestamped asset
name, and prints the permanent download URL a post can safely link. The timestamped name keeps each upload a
distinct asset. An upload never overwrites an earlier one. A same-name collision
fails loudly instead of replacing the bytes an existing URL already serves.
GitHub holds 1,000 files on one release. At 900 files ``artifacts`` hands over to
``artifacts-2``, then ``artifacts-3``, each created when it is missing.

The picture check needs Pillow: ``python3 -m pip install Pillow``.

Usage::

    python3 gh_artifact_upload.py <picture-path> <owner/repo>
    -> https://github.com/<owner>/<repo>/releases/download/artifacts/20260707_140233_contact_sheet.png
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path, PureWindowsPath

from dev_env_scripts_constants.gh_artifact_upload_constants import (
    ALL_OXIPNG_LOSSLESS_ARGUMENTS,
    ALL_PICTURE_ENDINGS_BY_FORMAT,
    ALL_PICTURE_FORMATS_BY_SUFFIX,
    ARTIFACTS_RELEASE_ASSET_LIMIT,
    ARTIFACTS_RELEASE_NOTES,
    ARTIFACTS_RELEASE_TAG,
    ARTIFACTS_RELEASE_TITLE,
    ARTIFACTS_ROLLOVER_TAG_TEMPLATE,
    ASSET_NAME_JSON_KEY,
    ASSET_NAME_REPLACED_CHARACTERS_PATTERN,
    ASSET_NAME_SEPARATOR,
    ASSET_NAME_TEMPLATE,
    ASSET_NAME_TIMESTAMP_FORMAT,
    ASSET_URL_JSON_KEY,
    GH_BINARY_NAME,
    JPEG_FORMAT,
    MAXIMUM_PICTURE_BYTES,
    NOT_A_PICTURE_MESSAGE,
    NOTES_FILE_SUFFIX,
    OXIPNG_BINARY_NAME,
    OXIPNG_MISSING_MESSAGE,
    PICTURE_TOO_LARGE_MESSAGE,
    PILLOW_MISSING_MESSAGE,
    PNG_SUFFIX,
    RELEASE_ASSETS_JSON_KEY,
    SIZE_REPORT_TEMPLATE,
    UTF8_ENCODING,
    WEBP_BYTES_BEFORE_COUNT,
    WEBP_LENGTH_FIELD,
)

from subprocess_window_access import hidden_window_creation_flags

try:
    from PIL import Image, ImageSequence
except ImportError:
    Image = None


class ArtifactUploadError(Exception):
    """Raised when creating the release or uploading the asset fails."""


def _run_gh(all_arguments: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [GH_BINARY_NAME, *all_arguments],
        capture_output=True,
        text=True,
        encoding=UTF8_ENCODING,
        check=False,
        creationflags=hidden_window_creation_flags(),
    )


def artifacts_release_exists(
    repository: str, release_tag: str = ARTIFACTS_RELEASE_TAG
) -> bool:
    """Return whether a durable artifacts release already exists in the repo.

    Args:
        repository: The ``owner/repo`` slug.
        release_tag: The release to look for.

    Returns:
        True when ``gh release view`` finds the release.
    """
    completion = _run_gh(
        [
            "release",
            "view",
            release_tag,
            "--repo",
            repository,
            "--json",
            "tagName",
        ]
    )
    return completion.returncode == 0


def ensure_artifacts_release(
    repository: str, release_tag: str = ARTIFACTS_RELEASE_TAG
) -> None:
    """Create an artifacts prerelease when the repo does not already have it.

    A create that fails because another run made the release first counts as done.

    Args:
        repository: The ``owner/repo`` slug.
        release_tag: The release to create.

    Raises:
        ArtifactUploadError: When the release cannot be created.
    """
    if artifacts_release_exists(repository, release_tag):
        return
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=NOTES_FILE_SUFFIX, delete=False, encoding=UTF8_ENCODING
    ) as notes_file:
        notes_file.write(ARTIFACTS_RELEASE_NOTES)
        notes_path = notes_file.name
    completion = _run_gh(
        [
            "release",
            "create",
            release_tag,
            "--repo",
            repository,
            "--prerelease",
            "--title",
            ARTIFACTS_RELEASE_TITLE,
            "--notes-file",
            notes_path,
        ]
    )
    Path(notes_path).unlink(missing_ok=True)
    if completion.returncode != 0 and not artifacts_release_exists(
        repository, release_tag
    ):
        raise ArtifactUploadError(completion.stderr.strip())


def timestamped_asset_name(file_path: str) -> str:
    """Return ``YYYYMMDD_HHMMSS_ffffff_<basename>`` for a path with either slash direction.

    ::

        "stage/My Report.png"  ->  "20260707_140233_120000_My.Report.png"

    GitHub turns spaces and other special characters in an asset name into
    periods. Doing it before the upload keeps the stored name equal to this one.

    Args:
        file_path: The source file to be uploaded.

    Returns:
        The asset name that prefixes the basename with the current timestamp.
    """
    current_timestamp = datetime.datetime.now().strftime(ASSET_NAME_TIMESTAMP_FORMAT)
    asset_name = ASSET_NAME_TEMPLATE.format(
        timestamp=current_timestamp, basename=PureWindowsPath(file_path).name
    )
    return re.sub(
        ASSET_NAME_REPLACED_CHARACTERS_PATTERN, ASSET_NAME_SEPARATOR, asset_name
    ).rstrip(ASSET_NAME_SEPARATOR)


def _run_oxipng(oxipng_path: str, staged_path: Path) -> None:
    completion = subprocess.run(
        [oxipng_path, *ALL_OXIPNG_LOSSLESS_ARGUMENTS, str(staged_path)],
        capture_output=True,
        text=True,
        encoding=UTF8_ENCODING,
        check=False,
        creationflags=hidden_window_creation_flags(),
    )
    if completion.returncode != 0:
        raise ArtifactUploadError(completion.stderr.strip())


def optimize_png_losslessly(staged_path: Path) -> None:
    """Shrink a staged PNG in place with oxipng and report both sizes.

    ::

        contact_sheet.png: 361105 -> 308782 bytes

    Oxipng keeps every pixel and every chunk. Other suffixes stay as they are.

    Args:
        staged_path: The staged copy that the upload sends.

    Raises:
        ArtifactUploadError: When oxipng is missing or fails.
    """
    if staged_path.suffix.lower() != PNG_SUFFIX:
        return
    oxipng_path = shutil.which(OXIPNG_BINARY_NAME)
    if oxipng_path is None:
        raise ArtifactUploadError(OXIPNG_MISSING_MESSAGE)
    original_size = staged_path.stat().st_size
    _run_oxipng(oxipng_path, staged_path)
    size_report = SIZE_REPORT_TEMPLATE.format(
        name=staged_path.name,
        original_size=original_size,
        optimized_size=staged_path.stat().st_size,
    )
    print(size_report, file=sys.stderr)


def _release_assets(repository: str, release_tag: str) -> list[object]:
    completion = _run_gh(
        [
            "release",
            "view",
            release_tag,
            "--repo",
            repository,
            "--json",
            RELEASE_ASSETS_JSON_KEY,
        ]
    )
    if completion.returncode != 0:
        raise ArtifactUploadError(completion.stderr.strip())
    try:
        parsed_release = json.loads(completion.stdout)
    except json.JSONDecodeError as decode_error:
        raise ArtifactUploadError(f"could not read release assets: {decode_error}")
    return (
        parsed_release.get(RELEASE_ASSETS_JSON_KEY, [])
        if isinstance(parsed_release, dict)
        else []
    )


def _assets_of_ensured_release(repository: str, release_tag: str) -> list[object]:
    try:
        return _release_assets(repository, release_tag)
    except ArtifactUploadError:
        ensure_artifacts_release(repository, release_tag)
        return _release_assets(repository, release_tag)


def _release_tag_with_room(repository: str) -> str:
    """Return the first artifacts release that can take one more file.

    ::

        artifacts holds 900 files, artifacts-2 holds 12  ->  "artifacts-2"

    A release that is missing is created on the way.

    Args:
        repository: The ``owner/repo`` slug.

    Returns:
        The tag of the release to upload to.

    Raises:
        ArtifactUploadError: When a release cannot be created or read.
    """
    release_tag = ARTIFACTS_RELEASE_TAG
    ordinal = 1
    while (
        len(_assets_of_ensured_release(repository, release_tag))
        >= ARTIFACTS_RELEASE_ASSET_LIMIT
    ):
        ordinal += 1
        release_tag = ARTIFACTS_ROLLOVER_TAG_TEMPLATE.format(
            tag=ARTIFACTS_RELEASE_TAG, ordinal=ordinal
        )
    return release_tag


def _uploaded_asset_download_url(
    repository: str, release_tag: str, asset_name: str
) -> str:
    """Read the download URL of one named asset back from GitHub.

    ::

        asked for "..._sheet.02.png", release also holds "..._sheet.03.png"
        read-back -> the URL of "..._sheet.02.png"

    Uploads that run at the same time share a release, so the newest asset can
    belong to another run. The name picks out this upload.

    Args:
        repository: The ``owner/repo`` slug.
        release_tag: The release that took the upload.
        asset_name: The name the file was uploaded under.

    Returns:
        The browser download URL of that asset.

    Raises:
        ArtifactUploadError: When the read-back fails, the response cannot be
            parsed, the release does not hold exactly one asset of that name,
            or the asset carries no download URL.
    """
    all_matching_assets = [
        each_asset
        for each_asset in _release_assets(repository, release_tag)
        if isinstance(each_asset, dict)
        and each_asset.get(ASSET_NAME_JSON_KEY) == asset_name
    ]
    if len(all_matching_assets) != 1:
        raise ArtifactUploadError(
            f"expected one uploaded asset named {asset_name} on read-back, "
            f"found {len(all_matching_assets)}"
        )
    asset_url = all_matching_assets[0].get(ASSET_URL_JSON_KEY)
    if not isinstance(asset_url, str) or not asset_url:
        raise ArtifactUploadError("uploaded asset carries no download URL on read-back")
    return asset_url


def _ends_with_the_picture(picture: bytes, picture_format: str) -> bool:
    picture_ending = ALL_PICTURE_ENDINGS_BY_FORMAT.get(picture_format)
    if picture_ending is not None:
        return picture.endswith(picture_ending)
    named_length = int.from_bytes(picture[WEBP_LENGTH_FIELD], "little")
    return len(picture) == named_length + WEBP_BYTES_BEFORE_COUNT


def _is_readable_picture(source_path: Path, picture_format: str) -> bool:
    if Image is None:
        raise ArtifactUploadError(PILLOW_MISSING_MESSAGE)
    try:
        with Image.open(source_path, formats=[picture_format]) as picture:
            is_single_frame = picture_format == JPEG_FORMAT
            all_frames = [picture] if is_single_frame else ImageSequence.Iterator(picture)
            for each_frame in all_frames:
                each_frame.load()
    except (
        OSError,
        SyntaxError,
        ValueError,
        IndexError,
        struct.error,
        Image.DecompressionBombError,
    ):
        return False
    return _ends_with_the_picture(source_path.read_bytes(), picture_format)


def stage_small_picture(source_path: Path, staged_path: Path) -> None:
    """Copy a small picture for the upload, or refuse a file that belongs on Google Drive.

    The check reads the copy, so a source that changes later cannot slip past it.

    ::

        contact_sheet.png, 400 KB  ->  copied to staged_path
        kit.zip                    ->  ArtifactUploadError naming Google Drive
        kit.zip named kit.png      ->  ArtifactUploadError naming Google Drive
        GIF without its last byte  ->  ArtifactUploadError naming Google Drive
        photo.jpg with a zip after ->  ArtifactUploadError naming Google Drive
        wall.png, 12 MB            ->  ArtifactUploadError naming Google Drive

    Args:
        source_path: The file to check.
        staged_path: Where the checked copy goes.

    Raises:
        ArtifactUploadError: When the file cannot be read, is no readable
            picture, is over the size limit, or Pillow is missing.
    """
    picture_format = ALL_PICTURE_FORMATS_BY_SUFFIX.get(source_path.suffix.lower())
    if picture_format is None:
        raise ArtifactUploadError(NOT_A_PICTURE_MESSAGE.format(name=source_path.name))
    try:
        with source_path.open("rb") as picture_file:
            picture = picture_file.read(MAXIMUM_PICTURE_BYTES + 1)
        size = source_path.stat().st_size
    except OSError as read_error:
        raise ArtifactUploadError(f"could not read {source_path}: {read_error}")
    if len(picture) > MAXIMUM_PICTURE_BYTES:
        raise ArtifactUploadError(
            PICTURE_TOO_LARGE_MESSAGE.format(
                name=source_path.name,
                size=size,
                limit=MAXIMUM_PICTURE_BYTES,
            )
        )
    staged_path.write_bytes(picture)
    if not _is_readable_picture(staged_path, picture_format):
        raise ArtifactUploadError(NOT_A_PICTURE_MESSAGE.format(name=source_path.name))


def upload_artifact(file_path: str, repository: str) -> str:
    """Upload a small picture to the artifacts release and return its permanent URL.

    A PNG passes through oxipng on a staged copy first, so the source file
    stays unchanged.

    Args:
        file_path: The picture to upload.
        repository: The ``owner/repo`` slug.

    Returns:
        The permanent download URL for the uploaded asset.

    Raises:
        ArtifactUploadError: When the file is missing or is no small picture,
            oxipng cannot shrink a PNG, or the upload fails.
    """
    source_path = Path(file_path)
    if not source_path.is_file():
        raise ArtifactUploadError(f"file not found: {file_path}")
    asset_name = timestamped_asset_name(file_path)
    with tempfile.TemporaryDirectory() as staging_directory:
        staged_asset_path = Path(staging_directory) / asset_name
        stage_small_picture(source_path, staged_asset_path)
        release_tag = _release_tag_with_room(repository)
        optimize_png_losslessly(staged_asset_path)
        completion = _run_gh(
            [
                "release",
                "upload",
                release_tag,
                str(staged_asset_path),
                "--repo",
                repository,
            ]
        )
    if completion.returncode != 0:
        raise ArtifactUploadError(completion.stderr.strip())
    return _uploaded_asset_download_url(repository, release_tag, asset_name)


def main() -> int:
    """Parse arguments, upload the file, and print the permanent asset URL.

    Returns:
        ``0`` when the upload succeeds, ``1`` when it fails.
    """
    parser = argparse.ArgumentParser(
        description="Upload a small picture to a repo's durable 'artifacts' release."
    )
    parser.add_argument("file_path", help="Path to the picture to upload.")
    parser.add_argument(
        "repository", metavar="owner/repo", help="Target GitHub repository slug."
    )
    parsed_arguments = parser.parse_args()
    try:
        asset_url = upload_artifact(
            parsed_arguments.file_path, parsed_arguments.repository
        )
    except ArtifactUploadError as upload_error:
        print(f"gh-artifact-upload failed: {upload_error}", file=sys.stderr)
        return 1
    print(asset_url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
