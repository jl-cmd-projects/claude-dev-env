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


def _trusted_passes(
    ask_git: Callable[[list[str]], str], base: str, commit: str
) -> list[tuple[str, str, str, str, str]]:
    """List the branch's last passes, oldest first: its commit, start commit, lines before, seconds before and after.

    A pass counts once an agent on this machine finished with that tree, or once its commit is on a remote.
    """
    log = ask_git(["log", "--first-parent", "--reverse", lean.PASS_LOG_FORMAT, f"{base}..{commit}"])
    finished = _finished_path().read_text(encoding="utf-8", errors="replace") if _finished_path().is_file() else ""
    all_finished = [each_line.partition(" ")[::2] for each_line in finished.splitlines()]
    pass_by_start: dict[str, tuple[str, str, str, str, str]] = {}
    unfinished_starts: set[str] = set()
    for each_names, _, each_message in (each_entry.partition("\n") for each_entry in log.split("\0")):
        each_commit, _, each_tree = each_names.partition(" ")
        for each_pass in lean.PASS_PATTERN.findall(each_message):
            if each_pass[0] in pass_by_start:
                continue
            pass_by_start[each_pass[0]] = (each_commit, *each_pass)
            if not any(start == each_pass[0] and left and each_tree.startswith(left) for start, left in all_finished):
                unfinished_starts.add(each_pass[0])
    all_passes = list(pass_by_start.values())
    if unfinished_starts:
        unpushed = ask_git(["rev-list", commit, "--not", base, *lean.ALL_PUSHED_COMMITS_QUERY])
        all_passes = [
            each_pass for each_pass in all_passes if each_pass[1] not in unfinished_starts or each_pass[0] not in unpushed
        ]
    return all_passes[-lean.PASS_LIMIT :]


def _growth_limit(lines: int) -> float:
    return lines + max(lean.GROWTH_ALLOWANCE_LINES, lines * lean.WORTHWHILE_SHARE)


def missing_pass_reason(
    ask_git: Callable[[list[str]], str],
    resolve_commit: Callable[[str], str],
    count_lines: Callable[[str], int],
    base: str,
    commit: str,
    is_large: bool,
) -> str:
    """Return why the branch needs another lean pass, or an empty string.

    Only a large branch has to start, or to start over after it grew. Once a pass ran, the loop goes on at any size.
    """

    def count_before(start_commit: str, typed_lines: str) -> int:
        return count_lines(start_commit) if resolve_commit(start_commit) else int(typed_lines)

    all_passes = _trusted_passes(ask_git, base, commit)
    if not all_passes:
        return lean.NO_PASS_REASON if is_large else ""
    current = count_lines(commit)
    pass_commit, start_commit, typed_lines, seconds_before, seconds_after = all_passes[-1]
    after = count_lines(pass_commit)
    if is_large and current > _growth_limit(after):
        return f"It has grown from {after} to {current} lines since the last lean pass."
    if len(all_passes) == lean.PASS_LIMIT and all(
        next_commit == each_commit or count_before(next_start, next_typed) <= _growth_limit(count_lines(each_commit))
        for (each_commit, *_), (next_commit, next_start, next_typed, *_) in itertools.pairwise(all_passes)
    ):
        return ""
    if after <= lean.GROWTH_ALLOWANCE_LINES:
        return ""
    before = count_before(start_commit, typed_lines)
    if after > _growth_limit(before):
        return f"The last lean pass made it longer, from {before} to {after} lines."
    if before - after >= before * lean.WORTHWHILE_SHARE:
        return f"The last lean pass took it from {before} to {after} lines, so there is more to cut."
    slowest_allowed = float(seconds_before or 0) * lean.SLOWER_SHARE + lean.TIMING_NOISE_SECONDS
    if seconds_before and float(seconds_after) > slowest_allowed:
        return f"The last lean pass made the main path slower, from {seconds_before} s to {seconds_after} s."
    return ""
