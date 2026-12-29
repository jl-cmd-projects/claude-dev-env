from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

try:
    from PIL import Image, ImageChops, UnidentifiedImageError
    from PIL.Image import DecompressionBombError
except ImportError:
    Image = None
    ImageChops = None
    UnidentifiedImageError = OSError
    DecompressionBombError = OSError

from ..config.witness_constants import (
    ALL_COMPARISON_BACKGROUND_RGBA,
    ARTIFACT_HASH_PREFIX_LENGTH,
    COMPARISON_GAP_PIXELS,
    FULL_CHANGE_RATIO,
    MAX_CHANNEL_DELTA,
    PIXEL_CHANNEL_DIFFERENCE_THRESHOLD,
    PIXEL_RGBA_MODE,
)
from .models import VisualChange
from .worktree import safe_join_in_root

if TYPE_CHECKING:
    from PIL.Image import Image as PilImage


@dataclass(frozen=True)
class VisualDiffSummary:
    """Visual diff outcomes and any unreadable head image failures."""

    all_changes: tuple[VisualChange, ...]
    all_corrupt_head_images: tuple[tuple[str, str], ...]


def compare_visual_files(
    base_root: Path,
    head_root: Path,
    all_relative_paths: Sequence[str],
    artifact_directory: Path | None = None,
) -> VisualDiffSummary:
    """Compare changed image files between base and head trees safely.

    Args:
        base_root: Root directory of the base checkout.
        head_root: Root directory of the head checkout.
        all_relative_paths: Relative paths of candidate image files.
        artifact_directory: Optional directory for side-by-side comparison PNGs.

    Returns:
        VisualDiffSummary containing differing images and corrupt head errors.
    """
    all_changes: list[VisualChange] = []
    all_corrupt: list[tuple[str, str]] = []
    resolved_base_root = base_root.resolve()
    resolved_head_root = head_root.resolve()
    for each_relative in all_relative_paths:
        before_path = safe_join_in_root(resolved_base_root, each_relative)
        after_path = safe_join_in_root(resolved_head_root, each_relative)
        if before_path is None or after_path is None:
            all_corrupt.append((each_relative, "Image path escapes worktree root"))
            continue
        visual_change, corrupt_error = _compare_one_pair(
            before_path, after_path, each_relative, artifact_directory
        )
        if corrupt_error is not None:
            all_corrupt.append((each_relative, corrupt_error))
        elif visual_change is not None:
            all_changes.append(visual_change)
    return VisualDiffSummary(
        all_changes=tuple(all_changes),
        all_corrupt_head_images=tuple(all_corrupt),
    )


def _files_bytes_equal(before_path: Path, after_path: Path) -> bool:
    if before_path.stat().st_size != after_path.stat().st_size:
        return False
    chunk_size = 65536
    with before_path.open("rb") as left_file, after_path.open("rb") as right_file:
        while True:
            left_chunk = left_file.read(chunk_size)
            right_chunk = right_file.read(chunk_size)
            if left_chunk != right_chunk:
                return False
            if not left_chunk:
                return True


def _compare_one_pair(
    before_path: Path,
    after_path: Path,
    relative_path: str,
    artifact_directory: Path | None,
) -> tuple[VisualChange | None, str | None]:
    has_before = before_path.is_file()
    has_after = after_path.is_file()
    if not has_before and not has_after:
        return None, None
    try:
        if has_before and has_after and _files_bytes_equal(before_path, after_path):
            return None, None
    except OSError as failure:
        return None, str(failure)
    return _measure_visual_difference(
        before_path if has_before else None,
        after_path if has_after else None,
        relative_path,
        artifact_directory,
    )


def _measure_visual_difference(
    before_path: Path | None,
    after_path: Path | None,
    relative_path: str,
    artifact_directory: Path | None,
) -> tuple[VisualChange | None, str | None]:
    if Image is None or ImageChops is None:
        return _fallback_visual_change(before_path, after_path, relative_path), None
    before_image, before_err = _load_rgba_image(before_path)
    after_image, after_err = _load_rgba_image(after_path)
    if after_path is not None and after_err is not None:
        return None, after_err
    if before_path is not None and before_err is not None:
        return None, f"base image unreadable: {before_err}"
    before_dims = before_image.size if before_image is not None else None
    after_dims = after_image.size if after_image is not None else None
    if before_image is None or after_image is None or before_dims != after_dims:
        comparison_path = _save_side_by_side(
            before_image, after_image, relative_path, artifact_directory
        )
        return (
            VisualChange(
                relative_path=relative_path,
                before_path=str(before_path) if before_path else None,
                after_path=str(after_path) if after_path else None,
                before_dimensions=before_dims,
                after_dimensions=after_dims,
                changed_pixel_ratio=FULL_CHANGE_RATIO,
                max_channel_delta=MAX_CHANNEL_DELTA,
                changed_bounding_box=None,
                comparison_image_path=comparison_path,
            ),
            None,
        )
    diff_image = ImageChops.difference(before_image, after_image)
    changed_ratio, max_delta = _compute_pixel_stats(diff_image)
    if changed_ratio == 0.0 and max_delta == 0:
        return None, None
    comparison_path = _save_side_by_side(
        before_image, after_image, relative_path, artifact_directory
    )
    return (
        VisualChange(
            relative_path=relative_path,
            before_path=str(before_path),
            after_path=str(after_path),
            before_dimensions=before_dims,
            after_dimensions=after_dims,
            changed_pixel_ratio=changed_ratio,
            max_channel_delta=max_delta,
            changed_bounding_box=diff_image.getbbox(),
            comparison_image_path=comparison_path,
        ),
        None,
    )


def _load_rgba_image(file_path: Path | None) -> tuple[PilImage | None, str | None]:
    if file_path is None or Image is None:
        return None, None
    try:
        with Image.open(file_path) as opened:
            return opened.convert(PIXEL_RGBA_MODE), None
    except (
        OSError,
        UnidentifiedImageError,
        DecompressionBombError,
        ValueError,
        SyntaxError,
    ) as failure:
        return None, str(failure)


def _compute_pixel_stats(diff_image: PilImage) -> tuple[float, int]:
    total_pixels = diff_image.width * diff_image.height
    if total_pixels <= 0 or ImageChops is None:
        return 0.0, 0
    all_extrema = diff_image.getextrema()
    max_delta = max(high for _low, high in all_extrema)
    if max_delta == 0:
        return 0.0, 0
    all_channels = diff_image.split()
    combined = all_channels[0]
    for each_channel in all_channels[1:]:
        combined = ImageChops.lighter(combined, each_channel)
    histogram = combined.histogram()
    unchanged_count = sum(histogram[: PIXEL_CHANNEL_DIFFERENCE_THRESHOLD + 1])
    changed_count = max(0, total_pixels - unchanged_count)
    return round(changed_count / total_pixels, 6), int(max_delta)


def _save_side_by_side(
    before_image: PilImage | None,
    after_image: PilImage | None,
    relative_path: str,
    artifact_directory: Path | None,
) -> str | None:
    if (
        Image is None
        or artifact_directory is None
        or before_image is None
        or after_image is None
    ):
        return None
    artifact_directory.mkdir(parents=True, exist_ok=True)
    path_object = Path(relative_path)
    without_suffix = path_object.with_suffix("").as_posix()
    safe_stem = without_suffix.replace("/", "_").replace("\\", "_")
    short_hash = hashlib.sha256(relative_path.encode("utf-8")).hexdigest()[:ARTIFACT_HASH_PREFIX_LENGTH]
    target_path = artifact_directory / f"compare_{safe_stem}_{short_hash}.png"
    canvas_width = before_image.width + COMPARISON_GAP_PIXELS + after_image.width
    canvas_height = max(before_image.height, after_image.height)
    canvas = Image.new(
        PIXEL_RGBA_MODE,
        (canvas_width, canvas_height),
        ALL_COMPARISON_BACKGROUND_RGBA,
    )
    canvas.paste(before_image, (0, 0))
    canvas.paste(after_image, (before_image.width + COMPARISON_GAP_PIXELS, 0))
    canvas.save(target_path)
    return str(target_path)


def _fallback_visual_change(
    before_path: Path | None,
    after_path: Path | None,
    relative_path: str,
) -> VisualChange:
    return VisualChange(
        relative_path=relative_path,
        before_path=str(before_path) if before_path else None,
        after_path=str(after_path) if after_path else None,
        before_dimensions=None,
        after_dimensions=None,
        changed_pixel_ratio=FULL_CHANGE_RATIO,
        max_channel_delta=MAX_CHANNEL_DELTA,
        changed_bounding_box=None,
        comparison_image_path=None,
    )
