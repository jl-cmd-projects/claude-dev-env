"""Record a fresh agent's lean pass on a large branch, and decide when the branch needs another."""

from __future__ import annotations

import itertools
from collections.abc import Callable
from pathlib import Path

from git_hooks_constants import lean_pass_constants as lean


def record_pass(report: str) -> bool:
    """Save the commits a pass started from and left, when the reply closes with them."""
    last_line = report.replace("`", "").rstrip().rpartition("\n")[2].strip()
    found = lean.FINISHED_PATTERN.match(last_line)
    if found is None:
        return False
    finished_path = Path.home().joinpath(*lean.ALL_FINISHED_PATH_PARTS)
    finished_path.parent.mkdir(parents=True, exist_ok=True)
    with finished_path.open("a", encoding="utf-8") as finished_file:
        finished_file.write(f"{found[1]} {found[2]}\n")
    return True


def _trusted_passes(
    ask_git: Callable[[list[str]], str], resolve_commit: Callable[[str], str], base: str, commit: str
) -> list[tuple[str, int, str, str]]:
    """List the branch's last passes, oldest first: commit left, lines before, seconds before and after.

    A pass counts once an agent on this machine finished it, or once its commit is on a remote.
    """
    log = ask_git(["log", "--reverse", "--topo-order", lean.PASS_LOG_FORMAT, f"{base}..{commit}"])
    all_passes = [
        (each_commit, *each_pass)
        for each_commit, _, each_message in (each_entry.partition("\n") for each_entry in log.split("\0"))
        for each_pass in lean.PASS_PATTERN.findall(each_message)
    ]
    finished_path = Path.home().joinpath(*lean.ALL_FINISHED_PATH_PARTS)
    finished = finished_path.read_text(encoding="utf-8") if finished_path.is_file() else ""
    left_by_start = dict(each_line.split() for each_line in finished.splitlines())
    if any(each_pass[1] not in left_by_start for each_pass in all_passes):
        unpushed = ask_git(["rev-list", commit, "--not", base, *lean.ALL_PUSHED_COMMITS_QUERY])
        all_passes = [
            each_pass for each_pass in all_passes if each_pass[1] in left_by_start or each_pass[0] not in unpushed
        ]
    return [
        (resolve_commit(left_by_start.get(each_start, each_commit)) or each_commit, int(each_before), *each_seconds)
        for each_commit, each_start, each_before, *each_seconds in all_passes[-lean.PASS_LIMIT :]
    ]


def _growth_limit(lines: int) -> float:
    return lines + max(lean.GROWTH_ALLOWANCE_LINES, lines * lean.WORTHWHILE_SHARE)


def missing_pass_reason(
    ask_git: Callable[[list[str]], str],
    resolve_commit: Callable[[str], str],
    count_lines: Callable[[str], int],
    base: str,
    commit: str,
) -> str:
    """Return why the branch needs another lean pass, or an empty string."""
    all_passes = _trusted_passes(ask_git, resolve_commit, base, commit)
    if not all_passes:
        return lean.NO_PASS_REASON
    current = count_lines(commit)
    pass_commit, before, seconds_before, seconds_after = all_passes[-1]
    after = count_lines(pass_commit)
    if current > _growth_limit(after):
        return f"It has grown from {after} to {current} lines since the last lean pass."
    if len(all_passes) == lean.PASS_LIMIT and all(
        each_next[0] == each_pass[0] or each_next[1] <= _growth_limit(count_lines(each_pass[0]))
        for each_pass, each_next in itertools.pairwise(all_passes)
    ):
        return ""
    if after > _growth_limit(before):
        return f"The last lean pass made it longer, from {before} to {after} lines."
    if after > lean.REPEAT_ABOVE_LINES and before - after >= before * lean.WORTHWHILE_SHARE:
        return f"The last lean pass took it from {before} to {after} lines, so there is more to cut."
    slowest_allowed = float(seconds_before or 0) * lean.SLOWER_SHARE + lean.TIMING_NOISE_SECONDS
    if seconds_before and float(seconds_after) > slowest_allowed:
        return f"The last lean pass made the main path slower, from {seconds_before} s to {seconds_after} s."
    return ""
