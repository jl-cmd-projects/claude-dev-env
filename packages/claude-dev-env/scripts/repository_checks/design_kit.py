"""Committed-tree check that every inlined Docket kit block matches ``kit.css``."""

from __future__ import annotations

from collections.abc import Sequence
from html.parser import HTMLParser
from pathlib import Path

from policy_lint.config.constants import UTF8_ENCODING

from repository_checks.config.constants import (
    CHECK_ID_DESIGN_KIT,
    DESIGN_KIT_BLOCK_ATTRIBUTE,
    DESIGN_KIT_MESSAGE,
    DESIGN_KIT_PAGE_SUFFIX,
    DESIGN_KIT_RELATIVE_PATH,
    DESIGN_KIT_STYLE_TAG,
)
from repository_checks.models import RepositoryFinding


class _KitBlockReader(HTMLParser):
    """Collect the text of each kit style block in one page."""

    def __init__(self, page_text: str) -> None:
        """Read the whole page."""
        super().__init__()
        self.all_blocks: list[str] = []
        self._is_in_block = False
        self.feed(page_text)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Start a block at a style tag that carries the kit attribute."""
        self._is_in_block = (
            tag == DESIGN_KIT_STYLE_TAG and DESIGN_KIT_BLOCK_ATTRIBUTE in attrs
        )
        if self._is_in_block:
            self.all_blocks.append("")

    def handle_endtag(self, tag: str) -> None:
        """End the open block."""
        self._is_in_block = False

    def handle_data(self, data: str) -> None:
        """Add text to the open block."""
        if self._is_in_block:
            self.all_blocks[-1] += data


def collect_design_kit_findings(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> list[RepositoryFinding]:
    """Report each tracked page whose inlined kit block differs from the kit file.

    ::

        <style data-kit="docket">{kit.css}</style>        -> ok
        <style data-kit="docket">{an edited copy}</style> -> flag
        a page with no data-kit block                     -> ok

    Args:
        repository_root: Git repository root that holds the tracked files.
        all_tracked_paths: Tracked paths relative to the root.

    Returns:
        One finding for each page that carries a differing block.
    """
    all_blocks_by_page = {
        each_path: _KitBlockReader(
            (repository_root / each_path).read_text(
                encoding=UTF8_ENCODING, errors="replace"
            )
        ).all_blocks
        for each_path in all_tracked_paths
        if each_path.endswith(DESIGN_KIT_PAGE_SUFFIX)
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
