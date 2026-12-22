"""Committed-tree check that every inlined Docket kit block matches ``kit.css``."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

from policy_lint.config.constants import UTF8_ENCODING

from repository_checks.config.constants import (
    CHECK_ID_DESIGN_KIT,
    DESIGN_KIT_BLOCK_PATTERN_TEXT,
    DESIGN_KIT_MESSAGE,
    DESIGN_KIT_PAGE_SUFFIX,
    DESIGN_KIT_RELATIVE_PATH,
)
from repository_checks.models import RepositoryFinding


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
    kit_path = repository_root / DESIGN_KIT_RELATIVE_PATH
    block_pattern = re.compile(DESIGN_KIT_BLOCK_PATTERN_TEXT, re.DOTALL)
    all_findings: list[RepositoryFinding] = []
    for each_path in all_tracked_paths:
        page_path = repository_root / each_path
        if not each_path.endswith(DESIGN_KIT_PAGE_SUFFIX) or not page_path.is_file():
            continue
        all_blocks = block_pattern.findall(
            page_path.read_text(encoding=UTF8_ENCODING, errors="replace")
        )
        if not all_blocks:
            continue
        kit_text = kit_path.read_text(encoding=UTF8_ENCODING).strip()
        if any(each_block.strip() != kit_text for each_block in all_blocks):
            all_findings.append(
                RepositoryFinding(CHECK_ID_DESIGN_KIT, each_path, DESIGN_KIT_MESSAGE)
            )
    return all_findings
