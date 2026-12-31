"""Ask for a fresh agent's lean pass on a large branch, and measure with git what it cut.

A pass counts by its commits, never by a typed number of lines::

    4973 -> 2400   more to cut, so another pass
    2400 -> 2310   under a tenth, so the push goes ahead
    2310 now 2600  grown since that pass, so another one
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from git_hooks_constants import lean_pass_constants as lean


def record_pass(report: object, record_directory: Path) -> bool:
    """Save the lean pass a reply closes with, and return whether it closes with one."""
    all_lines = report.replace("`", "").splitlines() if isinstance(report, str) else []
    last_line = next(
        (each_line.strip() for each_line in reversed(all_lines) if each_line.strip()), ""
    )
    found = lean.PASS_PATTERN.fullmatch(last_line)
    if found is None:
        return False
    record_directory.mkdir(parents=True, exist_ok=True)
    pass_path = record_directory / lean.PASS_FILE_TEMPLATE.format(branch_key=found["branch_key"])
    with pass_path.open("a", encoding="utf-8") as pass_file:
        pass_file.write(f"{last_line}\n")
    return True


def missing_pass_reason(
    pass_text: str, current_lines: int, count_lines: Callable[[str], int | None]
) -> str:
    """Return why the branch needs another lean pass, or an empty string.

    Args:
        pass_text: The branch's ``LEAN-PASS`` lines, oldest first.
        current_lines: The functional lines the pushed commit adds.
        count_lines: Counts the functional lines a commit adds, or None for an unknown commit.
    """
    all_passes = list(lean.PASS_PATTERN.finditer(pass_text))
    if not all_passes:
        return lean.NO_PASS_REASON
    last_pass = all_passes[-1]
    before, after = count_lines(last_pass["before"]), count_lines(last_pass["after"])
    if before is None or after is None:
        return lean.NO_PASS_REASON
    if current_lines > after + max(lean.GROWTH_ALLOWANCE_LINES, after * lean.GROWTH_SHARE):
        return lean.GROWTH_REASON.format(after=after, current=current_lines)
    if len(all_passes) >= lean.PASS_LIMIT:
        return ""
    if before - after >= before * lean.WORTHWHILE_CUT_SHARE:
        return lean.CUT_REASON.format(before=before, after=after)
    seconds_before, seconds_after = last_pass["seconds_before"], last_pass["seconds_after"]
    if seconds_before and float(seconds_after) > float(seconds_before) * lean.SLOWER_SHARE:
        return lean.SLOWER_REASON.format(before=seconds_before, after=seconds_after)
    return ""
