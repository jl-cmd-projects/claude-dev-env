"""Constants for the measured lean pass the cleanup push gate asks for."""

from __future__ import annotations

import re

RECORD_PASS_SUBCOMMAND: str = "record-pass"
PASS_FILE_TEMPLATE: str = "{branch_key}.passes"
PASS_LIMIT: int = 3
ALL_COMMON_DIRECTORY_QUERY: tuple[str, ...] = ("rev-parse", "--path-format=absolute", "--git-common-dir")
PUSHED_RANGE_TEMPLATE: str = "{base}..refs/remotes/{remote}/{branch}"
PUSHED_PASS_FORMAT_TEMPLATE: str = (
    "--format=LEAN-PASS {branch_key} %(trailers:key=Lean-pass-from,valueonly,separator=) %H seconds=none"
)
WORTHWHILE_CUT_SHARE: float = 0.10
SLOWER_SHARE: float = 1.10
GROWTH_SHARE: float = 0.10
GROWTH_ALLOWANCE_LINES: int = 50
TARGET_SHARE: float = 0.5
PASS_PATTERN: re.Pattern[str] = re.compile(
    r"LEAN-PASS (?P<branch_key>[0-9a-f]{16}) (?P<before>[0-9a-f]{40,64}) (?P<after>[0-9a-f]{40,64}) "
    r"seconds=(?:none|(?P<seconds_before>\d+(?:\.\d+)?)/(?P<seconds_after>\d+(?:\.\d+)?))"
)
NO_PASS_REASON: str = (
    "No agent other than the author has rewritten this branch to make it lean yet."
)
CUT_REASON: str = (
    "The last lean pass took it from {before} to {after} lines, so there is more to cut."
)
SLOWER_REASON: str = "The last lean pass made the main path slower, from {before} s to {after} s."
GROWTH_REASON: str = "It has grown from {after} to {current} lines since the last lean pass."
AGENT_ONLY_MESSAGE: str = "In a Claude session the lean pass is recorded when its subagent finishes. Start that subagent.\n"
NOT_A_PASS_MESSAGE: str = "That is not a LEAN-PASS line.\n"
REFUSAL_MESSAGE: str = """Lean gate: this branch adds {current} functional lines. {reason}
Start a fresh subagent that did not write this code (Agent tool, model opus, effort high), wait for it, then push the commit it leaves. In a runtime without subagent hooks, record its last line with: python3 "{script}" record-pass "<line>"
Give it this prompt, with the user's request pasted in word for word:

Request: <paste every message in which the user asked for this change>
Outcome: this branch does what the request asks in about {target} functional lines or fewer, and runs faster.
You did not write this branch. Trimming line by line has not reached that on past branches. Replacing the design has.
Repository: {repository}
Diff: git diff {base} {commit}
1. List each way in (command, workflow, page, caller on the base branch) and everything the request names. Save the output of each now, to compare later.
2. Delete what neither the request nor a way in needs: modules, options and fields only their own tests use, and code the repository already has (git grep before keeping a helper).
3. Redesign the data: where types, records or files hold the same facts, keep one. Read each input once, start each process once, and replace fixed waits.
4. Rewrite the files that remain from that design. One file per job. Test through the ways in, in tables, and keep each behavior the tests check.
5. Compare the saved outputs. Run the tests, linter, formatter and type check, and fix what they report before you count lines. Time the main path before and after.
Keep every behavior and safety check a caller or user can notice, and everything the request names even when nothing calls it yet. Do not pack statements onto one line or move code outside the diff. If nothing worthwhile is left, change nothing.
Suggested route: the five steps above.
On a blocker: try other routes that reach the outcome; ask the user nothing. Send me a question only I can settle, with your recommended answer, or put it on a line that starts with Question for the starting session: in your last message. Keep working on the rest.
Commit to the branch, with this as the last line of the last commit message: Lean-pass-from: {commit}
Do not push. List any behavior you removed, then end your reply with this line, with the commit you leave and the measured times (or seconds=none when nothing runs):
LEAN-PASS {branch_key} {commit} <commit you leave> seconds=<before>/<after>
"""
