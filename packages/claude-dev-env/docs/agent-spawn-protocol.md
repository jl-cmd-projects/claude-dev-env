# Worker brief

The one brief for a subagent, thread, session, or headless worker, and the one report it sends back.
The worker sees only this text, so a phrase such as "as above" means nothing to it.

## Before you write

Name the files, the limits, and the check that ends the work. When one is missing, read the code first. Ask the user only for what the code and their messages cannot settle.
Set the model and effort from [Subagent model and effort](rule-guides/subagent-model-effort.md). A search or log read goes to a cheaper model, as [Subagents and fan-out](model-choice/subagents-and-fan-out.md) says.
Give each worker one closed task. Two workers never own the same file.

## The brief

Keep the labels as written, each at the start of its line. Spawn hooks read `Outcome:`, `Scope settled:`, and `On a blocker:`.

```text
Outcome: <what the user can do when this passes its check>
Scope settled: <what the user authorized, in their words, and why the scope is clear>
Work in: <absolute folder, and the branch or worktree>
May change: <exact files, or none for read-only work>
Leave alone: <files and actions out of scope>
Checked so far: <facts you confirmed, with file:line or commit>
Suggested route: <a starting point the worker may change>
On a blocker: Try another permitted route, then finish the rest. Ask the user nothing. Send the lead session a question only it can settle, with your recommended answer, or put it on a line that starts with `Question for the starting session:` in your last message. Write any obstacle and its evidence there too.

Done when:
1. <what anyone can observe, and the command that shows it>
2. <the next one>

Report back in this shape, in 40 lines or fewer, and stop.
Verdict: <done, partly done, or blocked>
Changed: <each file and what changed in it, or none>
Proof: <for each Done when line: met or not met, with the command, its exit code and last lines, or file:line>
Open: <unverified claims, scope gaps, and what blocks you, or none>
```

For a worker that writes code, add:

```text
Make the smallest change that meets Done when: one item, based on main. Aim for 400 changed lines or fewer with tests, and say under Open why a change needs more.
Prove it through the entry point a user or caller uses, before and after. Add a unit test only for what that proof cannot reach.
Do not commit, push, or call gh. The lead session reviews the diff and owns every Git step.
```

Drop the last line when the worker owns its own branch and pull request.

## When the report comes back

Fetch the report yourself. A cloud session often has no route back to the PC, so read its last message with `mcp__claude-code-remote__list_events`, and answer there any line that starts with `Question for the starting session:`. Give a cloud brief no session address, because its message tool can stop on a permission card.
Answer a helper's question yourself, from the user's words, the rules, or a sensible default. Take it to the user only for a password, a cost, or a step that cannot be undone.
Read the diff, run the named checks again, and match each `Done when` line to its proof before you accept the verdict.
