"""Committed-tree check that every inlined Docket kit block matches ``kit.css``."""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from pathlib import Path

from policy_lint.config.constants import UTF8_ENCODING

from repository_checks.config.constants import (
    CHECK_ID_DESIGN_KIT,
    DESIGN_KIT_ATTRIBUTE_NAME,
    DESIGN_KIT_ATTRIBUTE_PATTERN_TEXT,
    DESIGN_KIT_ATTRIBUTE_VALUE,
    DESIGN_KIT_BLOCK_PATTERN_TEXT,
    DESIGN_KIT_MESSAGE,
    DESIGN_KIT_PAGE_SUFFIX,
    DESIGN_KIT_RELATIVE_PATH,
)
from repository_checks.models import RepositoryFinding


def _is_kit_style(attributes_text: str) -> bool:
    """Tell whether a style tag's decoded ``data-kit`` value names the kit."""
    all_kit_names = [
        html.unescape(
            each_attribute["double"]
            or each_attribute["single"]
            or each_attribute["bare"]
            or ""
        )
        for each_attribute in re.finditer(
            DESIGN_KIT_ATTRIBUTE_PATTERN_TEXT, attributes_text
        )
        if each_attribute["name"].lower() == DESIGN_KIT_ATTRIBUTE_NAME
    ]
    return all_kit_names[:1] == [DESIGN_KIT_ATTRIBUTE_VALUE]


def collect_design_kit_findings(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> list[RepositoryFinding]:
    """Report each tracked page whose inlined kit block differs from the kit file.

    ::

        <style data-kit="docket">{kit.css}</style>        -> ok
        <style data-kit="docket">{an edited copy}</style> -> flag
        a page with no data-kit block                     -> ok
        a block inside a comment, script or attribute     -> ok

    Args:
        repository_root: Git repository root that holds the tracked files.
        all_tracked_paths: Tracked paths relative to the root.

    Returns:
        One finding for each page that carries a differing block.
    """
    block_pattern = re.compile(
        DESIGN_KIT_BLOCK_PATTERN_TEXT, re.DOTALL | re.IGNORECASE
    )
    all_blocks_by_page = {
        each_path: [
            each_token["style"]
            for each_token in block_pattern.finditer(
                (repository_root / each_path).read_text(
                    encoding=UTF8_ENCODING, errors="replace"
                )
            )
            if each_token["style"] is not None
            and _is_kit_style(each_token["attributes"])
        ]
        for each_path in all_tracked_paths
        if each_path.lower().endswith(DESIGN_KIT_PAGE_SUFFIX)
        and (repository_root / each_path).is_file()
    }
    if not any(all_blocks_by_page.values()):
        return []
    kit_path = repository_root / DESIGN_KIT_RELATIVE_PATH
    kit_text = kit_path.read_text(encoding=UTF8_ENCODING).strip()
    return [
        RepositoryFinding(CHECK_ID_DESIGN_KIT, each_path, DESIGN_KIT_MESSAGE)
        for each_path, all_blocks in all_blocks_by_page.items()
        if any(each_block.strip() != kit_text for each_block in all_blocks)
    ]
