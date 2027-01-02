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
SHORT_PASS_LINES: int = 1500
SHORT_PASS_MINUTES: int = 5
LONG_PASS_MINUTES: int = 15
SLOW_COMMAND_SECONDS: float = 1.0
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
    r"^Lean-pass: ([0-9a-f]{40,64}) (\d+)(?: (\d*\.?\d+)\s*s?\s*/\s*(\d*\.?\d+)(?:\s*s?( speed\b))?)?", re.MULTILINE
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
Start a fresh subagent that did not write this code (Agent tool, model opus, effort high), wait for it, and change or rebase nothing it leaves before that commit is pushed. When the last subagent ran out of time, start another from what it committed, with 15 minutes as the limit and 14 as the stop in its prompt. In a runtime without subagent hooks, first record each reply that ends with a LEAN-PASS line, with python3 "{script}" record-pass "<line>". After each subagent, run python3 "{script}" check --repo "{repository}" --commit <commit it left> --remote <remote you push to> --remote-ref refs/heads/<branch you push to>. While it prints this lean gate message, start the next pass. Add the same --base when the check that refused had one, and leave the same branch checked out in that repository until the push, so both checks measure against the same base. Once it asks only for a cleanup record, or for nothing, prove that last commit once, yourself, before you push it, also when no record is due: run every test of this change and the repository's wider verification, compare its outputs with those of the commit before the first pass, and break one line of the main path to see a test fail. Write the record from that when one is due, then push.
When that check prints the speed step, start that.
Fill in every <...> above the numbered steps, because the subagent would spend its minutes finding them. Name tests that finish in about 30 seconds and leave slower ones to your own proof. Have the main command's output and seconds at this commit saved before you start it: a run while it edits would mix old and new code. Give it this prompt, with the user's request pasted in word for word:

Request: <paste every message in which the user asked for this change>
Outcome: this branch does what the request asks in about {target} functional lines or fewer, runs faster, and you commit within {minutes} minutes.
You did not write this branch. Trimming line by line has not reached that on past branches. Replacing the design has.
Repository: {repository}
Branch: the one that ends at {commit}. When another one is checked out there, work in a git worktree of this branch.
Diff: git diff {base} {commit}
Files that add lines, as plain line count and path (the totals above and below count long lines by their words, so they can be higher):
{files}
These counts leave out blank and comment-only lines.
Test command: <the command that runs this change's tests here, its seconds, and any test that already fails>
Main command: <the command this change is for, or none>. Its output and seconds at {commit} are in <file>.
The minutes go on writing, on waiting, and on refused commands, so send about six messages:
1. One message: read every changed file with the Read tool in parallel calls (hooks can refuse to write a file read another way), and git grep who else uses them.
2. In short notes, without exploring further, and start writing as soon as the list is made: list each way in (command, workflow, page, caller on the base branch) and everything the request names. Delete what neither needs: modules, options and fields only their own tests use, and code the repository already has. Where types, records or files hold the same facts, keep one. Read each input once, start each process once, and replace fixed waits.
3. One message, in parallel calls: make every cut with the Edit and Write tools, and delete whole files with git rm. Never change a file from a shell or Python script: hooks refuse those, and a refusal loses all the edits in it. Edit in place where most of a file stays. Write a file whole only when most of it changes. Make every cut on your list now, because a later round costs a minute. Test through the ways in, in tables, and keep each behavior the tests check, with the values the old tests expect and no new cases.
4. One command that changes files, by itself: the formatter and the linter with their fixes on, then git add. Everything after it then measures the code you commit.
5. One message, all at the same time, each once: the test command, the main command to compare its output and time, and git hook run --ignore-missing pre-commit. When this session's rules ask for a verification skill before a commit, load it in this message too. When the main command looks slower here, time it once more by itself before you write its seconds.
6. One message: fix everything reported, then rerun only the tests that failed, git add and commit in one command, so the commit holds what you tested. Where a test you rewrote fails for a reason you cannot see at once, put the old test back. Your first commit that passes ends the pass: reply at once.
Never wait for a command while there is something to write. Keep each shell command plain: hooks can refuse loops, substitutions and inline scripts they cannot read. Write no comparison script or broken-line proof: the agent that started you proves the last commit once, after all passes.
At {last_minute} minutes, stop changing the design: restore any file that still fails from {commit}, and commit what passes.
Keep every behavior and safety check a caller or user can notice, and everything the request names, even when nothing calls or turns it on yet. Long lines count by their words and symbols, so packing statements onto one line cuts nothing. Do not move code outside the diff. If nothing worthwhile is left, change no file.
Suggested route: the six messages above.
On a blocker: try other routes that reach the outcome; ask the user nothing. Send me a question only I can settle, with your recommended answer, or put it on a line that starts with Question for the starting session: in your last message. Keep working on the rest.
End the last commit message with this line, with the measured seconds, or none when nothing runs. When you changed no file, make an empty commit that carries it.
Lean-pass: {commit} {current} <seconds before>/<seconds after>
When refused tools or the clock stopped you before you cut a tenth of the lines, commit what passes, leave out both lines that name the pass, and say what stopped you. Otherwise keep both lines: the next pass takes what is left.
Do not push. Reply in about five lines: what the tests and the main command showed, what you left for the next pass, and any behavior you changed. End your reply with this line:
LEAN-PASS {commit} <output of git rev-parse HEAD^{{tree}}>
"""
SPEED_MESSAGE: str = """Speed step: the last lean pass left the main command at {seconds} s. A subagent asked only for speed gets it lower than a pass that also cuts lines, so start one. Each one takes about {minutes} minutes, and the next starts until one saves less than a tenth.
Start a fresh subagent that did not write this code (Agent tool, model opus, effort high), wait for it, and change or rebase nothing it leaves before that commit is pushed. In a runtime without subagent hooks, record its closing LEAN-PASS line as you did for the lean pass. Then run python3 "{script}" check --repo "{repository}" --commit <commit it left> --remote <remote you push to> --remote-ref refs/heads/<branch you push to>, with the same --base as before when you passed one. Once it asks only for a cleanup record, or for nothing, prove that last commit once, yourself, as the lean gate message said, then push.
Fill in every <...> above the numbered steps, and have the main command's output at {commit} saved before you start it. Give it this prompt:

Outcome: the main command runs as fast as you can make it within {minutes} minutes, with the same output.
You did not write this branch. Work on speed alone: no cleanup, no new behavior.
Repository: {repository}
Branch: the one that ends at {commit}. When another one is checked out there, work in a git worktree of this branch.
Diff: git diff {base} {commit}
Main command: <the command>. Its output at {commit} is in <file>, and it took {seconds} s.
Test command: <the command that runs this change's tests here>
1. Time one run yourself, because those seconds may come from a busier machine. When it takes 30 seconds or less, every time you compare, before and after a change, is the middle of three runs. When it takes longer, every one is a single run, and you profile a smaller input. Then profile before you read much, and find the few lines that take most of the time. Work out the floor: the seconds this data and these calls need at this machine's bandwidth and cores.
2. Change those lines with the Edit tool. List what reads each result on that path. Delete work nothing reads, move work that needs to run once out of the loop, and defer work nothing waits for. Fix the cause: add no cache, timeout or cap in place of fast code. Then look for work done twice, files or processes opened in a loop, fixed waits, loops a library call can do at once, and independent work that can use every core.
3. Run the main command, time it the same way and compare its output with the saved one. Undo a change unless the output is the same and the time drops by a tenth or more. Profile again while there is time.
4. In one message, run the test command, formatter, linter and git hook run --ignore-missing pre-commit. Fix what they report and commit.
Add {allowance} functional lines or fewer, counting ten words and symbols as a line where lines are long, because more calls for another lean pass.
At {last_minute} minutes, stop: restore what is unfinished, and commit what passes.
Suggested route: the four steps above.
On a blocker: try other routes that reach the outcome; ask the user nothing. Send me a question only I can settle, with your recommended answer, or put it on a line that starts with Question for the starting session: in your last message. Keep working on the rest.
End the commit message with this line and the measured seconds. When nothing made it faster, make an empty commit that carries it.
Lean-pass: {commit} {current} <seconds before>/<seconds after> speed
Do not push. Reply in about three lines: what was slow, what you changed, both times, and the floor. End your reply with this line:
LEAN-PASS {commit} <output of git rev-parse HEAD^{{tree}}>
"""
