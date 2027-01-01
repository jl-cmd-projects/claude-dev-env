"""Constants for the measured lean pass the cleanup push gate asks for."""

from __future__ import annotations

import re
from pathlib import Path

from git_hooks_constants.cleanup_push_gate_constants import ALL_DEFAULT_RECORD_SUBPATH, ALL_SKIP_REF_PREFIXES

RECORD_PASS_SUBCOMMAND: str = "record-pass"
PASS_LIMIT: int = 3
WORTHWHILE_SHARE: float = 0.10
SLOWER_SHARE: float = 1.10
TIMING_NOISE_SECONDS: float = 0.1
GROWTH_ALLOWANCE_LINES: int = 50
TARGET_SHARE: float = 0.5
FINISHED_PATH: Path = Path.home().joinpath(*ALL_DEFAULT_RECORD_SUBPATH, "finished-lean-passes")
FINISHED_PATTERN: re.Pattern[str] = re.compile(r"[`* ]*LEAN-PASS ([0-9a-f]{40,64}) ([0-9a-f]{7,64})\b")
PASS_LOG_FORMAT: str = "--format=%x00%H %T%n%B"
TOKEN_PATTERN: re.Pattern[str] = re.compile(r"\w+|[^\w\s]")
TOKENS_PER_LINE: int = 10
STATEMENT_PATTERN: re.Pattern[str] = re.compile(
    r"""(?=[^;\s])(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`[^`]*`|\bfor\s*\((?:[^()]|\([^()]*\))*\)|\s(?:\#|//)\s.*|[^;])+|^[;\s]*$"""
)
ALL_PROSE_SUFFIXES: tuple[str, ...] = (".md", ".mdx")
PASS_PATTERN: re.Pattern[str] = re.compile(
    r"^Lean-pass: ([0-9a-f]{40,64}) (\d+)(?: (\d*\.?\d+)\s*s?\s*/\s*(\d*\.?\d+))?", re.MULTILINE
)
ALL_PUSHED_COMMITS_QUERY: tuple[str, ...] = (
    *(f"--exclude=*/{each_prefix.removeprefix('refs/heads/')}*" for each_prefix in ALL_SKIP_REF_PREFIXES),
    "--remotes",
)
ALL_BRANCHES_BELOW_QUERY: tuple[str, ...] = ("for-each-ref", "--format=%(objectname) %(refname)")
NO_PASS_REASON: str = "No agent other than the author has rewritten this branch to make it lean yet."
GIT_FAILED_MESSAGE: str = "Lean gate: a git command failed, so the push is refused. Push again.\n{detail}"
AGENT_ONLY_MESSAGE: str = "In a Claude session the lean pass is recorded when its subagent finishes. Start that subagent."
NOT_A_PASS_MESSAGE: str = "That is not a LEAN-PASS line."
REFUSAL_MESSAGE: str = """Lean gate: this branch adds {current} functional lines. {reason}
Start a fresh subagent that did not write this code (Agent tool, model opus, effort high), wait for it, then push the commit it leaves before you change or rebase it. When the last subagent ran out of time, start another from what it committed and write 15 and 14 minutes in place of 5 and 4 in its prompt. When the push asks for a cleanup record of that commit, write it from the checks the subagent reports. In a runtime without subagent hooks, record its last line with: python3 "{script}" record-pass "<line>"
Give it this prompt, with the user's request pasted in word for word:

Request: <paste every message in which the user asked for this change>
Outcome: this branch does what the request asks in about {target} functional lines or fewer, runs faster, and you finish within 5 minutes.
You did not write this branch. Trimming line by line has not reached that on past branches. Replacing the design has.
Repository: {repository}
Branch: the one that ends at {commit}. When another one is checked out there, work in a git worktree of this branch.
Diff: git diff {base} {commit}
Every message costs time and writing costs most, so send about five:
1. One message: read every changed file with the Read tool in parallel calls (hooks can refuse to write a file read another way), git grep who else uses them, and start the main command in the background with its output saved.
2. In short notes, without exploring further: list each way in (command, workflow, page, caller on the base branch) and everything the request names. Delete what neither needs: modules, options and fields only their own tests use, and code the repository already has. Where types, records or files hold the same facts, keep one. Read each input once, start each process once, and replace fixed waits.
3. One message, in parallel calls: remove what goes, and write each file that remains whole, once, with the file tools (hooks can refuse a file written from the shell). One file per job. Test through the ways in, in tables, and keep each behavior the tests check.
4. One message, all at the same time: the tests of this change, the formatter, the linter, and the main command again to compare its output and time. Leave the type check to the commit when a commit hook runs it.
5. One message: fix everything reported, rerun only what failed, break one line of the main path to see a test fail, undo that, and commit. Fix what the commit reports.
At 4 minutes, stop changing the design: restore any file that still fails from {commit}, and commit what passes.
Keep every behavior and safety check a caller or user can notice, and everything the request names, even when nothing calls or turns it on yet. Long lines count by their words and symbols, so packing statements onto one line cuts nothing. Do not move code outside the diff. If nothing worthwhile is left, change no file.
Suggested route: the five messages above.
On a blocker: try other routes that reach the outcome; ask the user nothing. Send me a question only I can settle, with your recommended answer, or put it on a line that starts with Question for the starting session: in your last message. Keep working on the rest.
End the last commit message with this line, with the measured seconds, or none when nothing runs. When you changed no file, make an empty commit that carries it.
Lean-pass: {commit} {current} <seconds before>/<seconds after>
When refused tools or the clock kept you from the redesign, commit what passes, leave out both lines that name the pass, and say what stopped you.
Do not push. Say which outputs matched and which test caught the broken line. List any behavior you removed, then end your reply with this line:
LEAN-PASS {commit} <output of git rev-parse HEAD^{{tree}}>
"""
