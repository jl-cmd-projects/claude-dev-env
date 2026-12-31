"""Record a fresh agent's lean pass on a large branch, and decide when the branch needs another."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from git_hooks_constants import lean_pass_constants as lean


def record_pass(report: str) -> bool:
    """Save the commit a pass started from, when the reply closes by saying that pass finished."""
    last_line = report.replace("`", "").rstrip().rpartition("\n")[2].strip()
    found = lean.FINISHED_PATTERN.match(last_line)
    if found is None:
        return False
    finished_path = Path.home().joinpath(*lean.ALL_FINISHED_PATH_PARTS)
    finished_path.parent.mkdir(parents=True, exist_ok=True)
    with finished_path.open("a", encoding="utf-8") as finished_file:
        finished_file.write(f"{found[1]}\n")
    return True


def _trusted_passes(
    ask_git: Callable[[list[str]], tuple[int, str]], base: str, commit: str
) -> list[tuple[str, int, str, str]]:
    """List the branch's passes, oldest first: commit, lines before, seconds before and after.

    A pass counts once an agent on this machine finished it, or once its commit is on a remote.
    """
    finished_path = Path.home().joinpath(*lean.ALL_FINISHED_PATH_PARTS)
    finished = finished_path.read_text(encoding="utf-8") if finished_path.is_file() else ""
    _, unpushed = ask_git(["rev-list", commit, "--not", base, "--remotes"])
    _, log = ask_git(["log", "--reverse", "--topo-order", lean.PASS_LOG_FORMAT, f"{base}..{commit}"])
    all_passes = []
    for each_line in log.splitlines():
        pass_commit, _, trailer = each_line.partition(" ")
        for each_start, each_before, *each_seconds in lean.PASS_PATTERN.findall(trailer)[-1:]:
            if each_start in finished or pass_commit not in unpushed:
                all_passes.append((pass_commit, int(each_before), *each_seconds))
    return all_passes


def _growth_limit(lines: int) -> float:
    return lines + max(lean.GROWTH_ALLOWANCE_LINES, lines * lean.WORTHWHILE_SHARE)


def missing_pass_reason(
    ask_git: Callable[[list[str]], tuple[int, str]],
    base: str,
    commit: str,
    count_lines: Callable[[str], int],
) -> str:
    """Return why the branch needs another lean pass, or an empty string."""
    all_passes = _trusted_passes(ask_git, base, commit)[-lean.PASS_LIMIT :]
    if not all_passes:
        return lean.NO_PASS_REASON
    current = count_lines(commit)
    all_after = [count_lines(each_commit) for each_commit, *_ in all_passes]
    _, before, seconds_before, seconds_after = all_passes[-1]
    after = all_after[-1]
    if current > _growth_limit(after):
        return f"It has grown from {after} to {current} lines since the last lean pass."
    if after > _growth_limit(before):
        return f"The last lean pass made it longer, from {before} to {after} lines."
    is_one_run = all(
        each_next[1] <= _growth_limit(each_after)
        for each_after, each_next in zip(all_after, all_passes[1:])
    )
    if len(all_passes) == lean.PASS_LIMIT and is_one_run:
        return ""
    if before - after >= before * lean.WORTHWHILE_SHARE:
        return (
            f"The last lean pass took it from {before} to {after} lines, so there is more to cut."
        )
    if seconds_before and float(seconds_after) > float(seconds_before) * lean.SLOWER_SHARE:
        return f"The last lean pass made the main path slower, from {seconds_before} s to {seconds_after} s."
    return ""
