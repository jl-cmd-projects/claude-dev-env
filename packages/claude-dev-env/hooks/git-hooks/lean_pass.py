"""Record a fresh agent's lean pass on a large branch, and decide when the branch needs another."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from git_hooks_constants import lean_pass_constants as lean
from git_hooks_constants.cleanup_push_gate_constants import ALL_DEFAULT_RECORD_SUBPATH


def record_pass(report: str) -> bool:
    """Save the lean pass a reply closes with, and return whether it closes with one."""
    last_line = report.replace("`", "").rstrip().rpartition("\n")[2].strip()
    if not lean.PASS_PATTERN.fullmatch(last_line):
        return False
    pass_path = Path.home().joinpath(*ALL_DEFAULT_RECORD_SUBPATH, f"{last_line.split()[1]}.passes")
    pass_path.parent.mkdir(parents=True, exist_ok=True)
    with pass_path.open("a", encoding="utf-8") as pass_file:
        pass_file.write(f"{last_line}\n")
    return True


def missing_pass_reason(pass_text: str, current: int, count_lines: Callable[[str], int]) -> str:
    """Return why a branch with these passes, oldest first, needs another, or an empty string."""
    all_passes = list(dict.fromkeys(lean.PASS_PATTERN.findall(pass_text)))
    if not all_passes:
        return lean.NO_PASS_REASON
    before_commit, after_commit, seconds_before, seconds_after = all_passes[-1]
    before, after = count_lines(before_commit), count_lines(after_commit)
    if not before or not after:
        return lean.NO_PASS_REASON
    if current > after + max(lean.GROWTH_ALLOWANCE_LINES, after * lean.WORTHWHILE_SHARE):
        return f"It has grown from {after} to {current} lines since the last lean pass."
    all_latest = [count_lines(each_after) for _, each_after, *_ in all_passes[-lean.PASS_LIMIT :]]
    if len(all_latest) == lean.PASS_LIMIT and all(all_latest):
        return ""
    if before - after >= before * lean.WORTHWHILE_SHARE:
        return (
            f"The last lean pass took it from {before} to {after} lines, so there is more to cut."
        )
    if seconds_before and float(seconds_after) > float(seconds_before) * lean.SLOWER_SHARE:
        return f"The last lean pass made the main path slower, from {seconds_before} s to {seconds_after} s."
    return ""
