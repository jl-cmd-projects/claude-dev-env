"""Record a fresh agent's lean pass on a large branch, and decide when the branch needs another."""

from __future__ import annotations

import itertools
from collections.abc import Callable
from pathlib import Path

from git_hooks_constants import lean_pass_constants as lean


def _finished_path() -> Path:
    return Path.home().joinpath(*lean.ALL_FINISHED_PATH_PARTS)


def record_pass(report: str) -> bool:
    """Save the commit a pass started from and the tree it left, when the reply closes with them."""
    found = lean.FINISHED_PATTERN.match(report.rstrip("`* \r\n").rpartition("\n")[2])
    if found is None:
        return False
    _finished_path().parent.mkdir(parents=True, exist_ok=True)
    with _finished_path().open("a", encoding="utf-8") as finished_file:
        finished_file.write(f"{found[1]} {found[2]}\n")
    return True


def trusted_passes(ask_git: Callable[[list[str]], str], base: str, commit: str) -> list[tuple[str, ...]]:
    """List the branch's last passes, oldest first: its commit, start commit, lines before, seconds before and after.

    A pass counts once an agent on this machine finished with that tree, or once its commit is on a remote.
    """
    log = ask_git(["log", "--first-parent", "--reverse", lean.PASS_LOG_FORMAT, f"{base}..{commit}"])
    finished = _finished_path().read_text(encoding="utf-8", errors="replace") if _finished_path().is_file() else ""
    all_finished = tuple(each_line for each_line in finished.splitlines() if " " in each_line)
    unpushed = ""
    pass_by_start: dict[str, tuple[str, ...]] = {}
    for each_names, _, each_message in (each_entry.partition("\n") for each_entry in log.split("\0")):
        each_commit, _, each_tree = each_names.partition(" ")
        for each_pass in lean.PASS_PATTERN.findall(each_message):
            is_finished = f"{each_pass[0]} {each_tree}".startswith(all_finished)
            if not is_finished and not unpushed:
                unpushed = ask_git(["rev-list", commit, "--not", base, *lean.ALL_PUSHED_COMMITS_QUERY])
            if is_finished or each_commit not in unpushed:
                pass_by_start.setdefault(each_pass[0], (each_commit, *each_pass))
    return list(pass_by_start.values())[-lean.PASS_LIMIT :]


def _growth_limit(lines: int) -> float:
    return lines + max(lean.GROWTH_ALLOWANCE_LINES, lines * lean.WORTHWHILE_SHARE)


def missing_pass_reason(
    all_passes: list[tuple[str, ...]], count_lines: Callable[..., int], current: int, is_large: bool
) -> str:
    """Return why the branch needs another lean pass, or an empty string.

    Only a large branch has to start, or to start over after it grew. Once a pass ran, the loop goes on at any size.
    """
    if not all_passes:
        return lean.NO_PASS_REASON if is_large else ""
    pass_commit, start_commit, typed_lines, seconds_before, seconds_after = all_passes[-1]
    after = count_lines(pass_commit)
    if is_large and current > _growth_limit(after):
        return f"It has grown from {after} to {current} lines since the last lean pass."
    is_limit_reached = len(all_passes) == lean.PASS_LIMIT and all(
        following[0] == each[0] or count_lines(following[1], following[2]) <= _growth_limit(count_lines(each[0]))
        for each, following in itertools.pairwise(all_passes)
    )
    if is_limit_reached or after <= lean.GROWTH_ALLOWANCE_LINES:
        return ""
    before = count_lines(start_commit, typed_lines)
    if after > _growth_limit(before):
        return f"The last lean pass made it longer, from {before} to {after} lines."
    if before - after >= before * lean.WORTHWHILE_SHARE:
        return f"The last lean pass took it from {before} to {after} lines, so there is more to cut."
    if seconds_before and float(seconds_after) > float(seconds_before) * lean.SLOWER_SHARE + lean.TIMING_NOISE_SECONDS:
        return f"The last lean pass made the main path slower, from {seconds_before} s to {seconds_after} s."
    return ""
