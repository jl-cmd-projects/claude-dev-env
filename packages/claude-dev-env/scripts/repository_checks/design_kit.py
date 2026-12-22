"""Committed-tree check that every inlined Docket kit block matches ``kit.css``."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from policy_lint.config.constants import UTF8_ENCODING

from repository_checks.config.constants import (
    CHECK_ID_DESIGN_KIT,
    DESIGN_KIT_BLOCK_TEMPLATE,
    DESIGN_KIT_MARKER,
    DESIGN_KIT_MESSAGE,
    DESIGN_KIT_PAGE_SUFFIX,
    DESIGN_KIT_RELATIVE_PATH,
)
from repository_checks.models import RepositoryFinding


def collect_design_kit_findings(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> list[RepositoryFinding]:
    """Report each tracked page that names the kit outside an exact copy of it.

    The check compares text and never parses the page, so the rule is the same
    wherever the words stand.

    ::

        <style data-kit="docket">\\n{kit.css}</style>      -> ok
        a page that never says data-kit                   -> ok
        <style data-kit="docket">{an edited copy}</style> -> flag
        <style data-kit=docket>, any other use            -> flag

    Args:
        repository_root: Git repository root that holds the tracked files.
        all_tracked_paths: Tracked paths relative to the root.

    Returns:
        One finding for each page that names the kit any other way.
    """
    all_page_texts = {
        each_path: (repository_root / each_path).read_text(
            encoding=UTF8_ENCODING, errors="replace"
        )
        for each_path in all_tracked_paths
        if each_path.lower().endswith(DESIGN_KIT_PAGE_SUFFIX)
        and (repository_root / each_path).is_file()
    }
    all_kit_pages = {
        each_path: each_text
        for each_path, each_text in all_page_texts.items()
        if DESIGN_KIT_MARKER in each_text.lower()
    }
    if not all_kit_pages:
        return []
    kit_text = (repository_root / DESIGN_KIT_RELATIVE_PATH).read_text(
        encoding=UTF8_ENCODING
    )
    exact_block = DESIGN_KIT_BLOCK_TEMPLATE.format(kit_text=kit_text)
    return [
        RepositoryFinding(CHECK_ID_DESIGN_KIT, each_path, DESIGN_KIT_MESSAGE)
        for each_path, each_text in all_kit_pages.items()
        if DESIGN_KIT_MARKER in each_text.replace(exact_block, "").lower()
    ]
