"""Committed-tree check that every inlined Docket kit block matches ``kit.css``."""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from pathlib import Path

from policy_lint.config.constants import UTF8_ENCODING

from repository_checks.config.constants import (
    ALL_APPLIED_STYLE_TYPES,
    CHECK_ID_DESIGN_KIT,
    DESIGN_KIT_ATTRIBUTE_NAME,
    DESIGN_KIT_ATTRIBUTE_PATTERN_TEXT,
    DESIGN_KIT_ATTRIBUTE_VALUE,
    DESIGN_KIT_BLOCK_PATTERN_TEXT,
    DESIGN_KIT_MESSAGE,
    DESIGN_KIT_PAGE_SUFFIX,
    DESIGN_KIT_RELATIVE_PATH,
    STYLE_TYPE_ATTRIBUTE_NAME,
    TEMPLATE_CLOSE_TAG_NAME,
)
from repository_checks.models import RepositoryFinding


def _is_kit_style(attributes_text: str) -> bool:
    """Tell whether a browser applies this style tag and its ``data-kit`` names the kit."""
    text_by_attribute: dict[str, str] = {}
    for each_attribute in re.finditer(
        DESIGN_KIT_ATTRIBUTE_PATTERN_TEXT, attributes_text, re.ASCII
    ):
        text_by_attribute.setdefault(
            each_attribute["name"].lower(),
            html.unescape(
                each_attribute["double"]
                or each_attribute["single"]
                or each_attribute["bare"]
                or ""
            ),
        )
    style_type = text_by_attribute.get(STYLE_TYPE_ATTRIBUTE_NAME, "").lower()
    return (
        style_type in ALL_APPLIED_STYLE_TYPES
        and text_by_attribute.get(DESIGN_KIT_ATTRIBUTE_NAME)
        == DESIGN_KIT_ATTRIBUTE_VALUE
    )


def _applied_kit_blocks(page_text: str) -> list[str]:
    """Return the text of each kit style block outside every ``<template>``."""
    all_blocks: list[str] = []
    template_depth = 0
    for each_token in re.finditer(
        DESIGN_KIT_BLOCK_PATTERN_TEXT, page_text, re.DOTALL | re.IGNORECASE | re.ASCII
    ):
        template_tag = each_token["template"]
        if template_tag is not None:
            is_closing = template_tag.lower() == TEMPLATE_CLOSE_TAG_NAME
            template_depth = max(0, template_depth + (-1 if is_closing else 1))
        elif (
            template_depth == 0
            and each_token["style"] is not None
            and _is_kit_style(each_token["attributes"])
        ):
            all_blocks.append(each_token["style"])
    return all_blocks


def collect_design_kit_findings(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> list[RepositoryFinding]:
    """Report each tracked page whose inlined kit block differs from the kit file.

    ::

        <style data-kit="docket">{kit.css}</style>        -> ok
        <style data-kit="docket">{an edited copy}</style> -> flag
        a page with no data-kit block                     -> ok
        a block inside a comment, script or template      -> ok

    Args:
        repository_root: Git repository root that holds the tracked files.
        all_tracked_paths: Tracked paths relative to the root.

    Returns:
        One finding for each page that carries a differing block.
    """
    all_blocks_by_page = {
        each_path: _applied_kit_blocks(
            (repository_root / each_path).read_text(
                encoding=UTF8_ENCODING, errors="replace"
            )
        )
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
