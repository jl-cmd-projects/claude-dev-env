from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

try:
    from PIL import Image, ImageChops, UnidentifiedImageError
except ImportError:
    Image = None
    ImageChops = None
    UnidentifiedImageError = OSError

from ..config.witness_constants import (
    ALL_COMPARISON_BACKGROUND_RGBA,
    COMPARISON_GAP_PIXELS,
    FULL_CHANGE_RATIO,
    MAX_CHANNEL_DELTA,
    PIXEL_CHANNEL_DIFFERENCE_THRESHOLD,
    PIXEL_RGBA_MODE,
)
from .models import VisualChange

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
    for each_relative in all_relative_paths:
        before_path = _safe_join(base_root, each_relative)
        after_path = _safe_join(head_root, each_relative)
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


def _safe_join(worktree_root: Path, relative_path: str) -> Path | None:
    candidate = Path(relative_path)
    if candidate.is_absolute():
        return None
    resolved_root = worktree_root.resolve()
    resolved_target = (resolved_root / candidate).resolve()
    if not resolved_target.is_relative_to(resolved_root):
        return None
    return resolved_target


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
    if has_before and has_after and before_path.read_bytes() == after_path.read_bytes():
        return None, None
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
    before_image, _before_err = _load_rgba_image(before_path)
    after_image, after_err = _load_rgba_image(after_path)
    if after_path is not None and after_err is not None:
        return None, after_err
    before_dims = before_image.size if before_image is not None else None
    after_dims = after_image.size if after_image is not None else None
    comparison_path = _save_side_by_side(
        before_image, after_image, relative_path, artifact_directory
    )
    if before_image is None or after_image is None or before_dims != after_dims:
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
    except (OSError, UnidentifiedImageError, ValueError, SyntaxError) as failure:
        return None, str(failure)


def _compute_pixel_stats(diff_image: PilImage) -> tuple[float, int]:
    pixel_reader = getattr(diff_image, "get_flattened_data", diff_image.getdata)
    all_pixels = list(pixel_reader())
    if not all_pixels:
        return 0.0, 0
    changed_count = 0
    max_delta = 0
    for each_pixel in all_pixels:
        pixel_max = max(each_pixel)
        if pixel_max > PIXEL_CHANNEL_DIFFERENCE_THRESHOLD:
            changed_count += 1
        max_delta = max(max_delta, pixel_max)
    return round(changed_count / len(all_pixels), 6), int(max_delta)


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
    safe_stem = relative_path.replace("/", "_").replace("\\", "_")
    target_path = artifact_directory / f"compare_{safe_stem}.png"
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
