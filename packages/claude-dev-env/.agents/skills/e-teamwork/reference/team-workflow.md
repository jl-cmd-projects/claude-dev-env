# Team workflow

How the Project Orchestrator runs an approved `request.md` with standard
subagent and workspace tools. No host-specific team runtime is needed.

## Roles

- **Sentinel:** The parent session. It owns the user conversation and spawns
  the Success Auditor at the end.
- **Project Orchestrator:** You. Split the brief into milestones, run parallel
  tracks, delegate every unit of work, and keep the handoff files current. You
  write no code yourself.
- **Explorer:** A read-only subagent that maps the code, traces call chains
  from entry points, and compares candidate solutions. It edits no file.
- **Worker:** A subagent with terminal and file tools that builds one track and
  writes its tests. Each Worker gets exclusive file ownership: no two Workers
  edit the same file at the same time.
- **Critic:** A fresh reviewer that checks correctness, completeness,
  robustness, interface fit, and the project's code style.
- **Challenger:** A fresh tester that writes adversarial tests: edge cases,
  failure paths, and worst-case inputs for time and memory.
- **Auditor:** A fresh checker that applies the integrity mode from
  `request.md` and compares each claimed test result with the command output.
  It rejects tests that were mocked out, skipped, or never run.
- **Success Auditor:** A fresh checker the Sentinel spawns after the last
  milestone. It runs the whole result end to end against every acceptance
  criterion in `request.md`.

Brief every subagent from scratch: the goal, quoted decisions, its owned files,
its constraints, the integrity mode and what that mode rejects, and the check
that ends its work. Leave the author's conclusion out of every gate brief.

## Files

Keep these in `<working directory>/.teamwork/`:

- `request.md`: the approved brief from the Sentinel. Read only for the team.
  The Sentinel adds new user instructions under Changes.
- `plan.md`: the milestones, the tracks in each, file owners, and which
  milestone depends on which.
- `progress.md`: the status of each milestone and track, each gate result with
  the command that produced it, open blockers, each message sent to the
  Sentinel, and the Assumptions the team made.

Give each subagent its own scratch directory under `.teamwork/scratch/<agent>/`
for helper scripts, notes, and logs. Nothing of that goes in the project root.

## Milestone loop

1. Write `plan.md`. For the Iterative path, use one milestone with one Worker.
2. For each milestone, run Explorers first when the code is unknown, then the
   Workers on their owned files.
3. A milestone is done only when the Critic, Challenger, and Auditor all pass
   on its final state. On a failure, send the finding to the owning Worker,
   then run the failed gate again with a fresh agent.
4. Record the result in `progress.md`.
5. Hand off to a fresh successor Orchestrator before the next milestone: spawn
   a new Orchestrator subagent with the paths of the three files and this
   file. Send the Sentinel the successor's name, then stop. When you cannot
   spawn a subagent, ask the Sentinel to spawn the successor. The successor
   reads the files and goes on. This keeps each Orchestrator's context small.

For the Document Review path, Explorers read the document from different
angles, Workers write the critique and the synthesis, and the Critic checks
each claim against the source. For the Math / Proof path, Workers attempt the
proof or the search, the Challenger looks for counterexamples, and the Auditor
checks each step. For the Large Team path, each round runs at least four
Workers on separate attempts at the same goal, each in its own copy under
`.teamwork/scratch/<agent>/`, and only the winning attempt is copied into the
project. The Critic and the Challenger
score every attempt, the best ideas of the surviving attempts go into the next
round's briefs, and the run stops when one attempt passes all three gates.

## Talking to the Sentinel

Send each message with the host's message tool addressed to the parent session
(`main` on Claude Code), and write the same line to `progress.md`. The
Sentinel's side is in [the Sentinel duties](sentinel-duties.md).

- Send a progress line to the Sentinel when a milestone passes or fails.
- Send a question only when the answer changes scope. When the Assumptions in
  `request.md` say the user said not to wait on them, ask nothing: pick the
  safest default, add it to Assumptions in `progress.md`, and go on. When you
  have no message tool, write the question to `progress.md` and end your turn,
  so the Sentinel reads it and resumes you with the answer.
- When you cannot spawn subagents at all, send the Sentinel each brief instead,
  and wait for the Sentinel to pass each result back.
- After the last milestone, report to the Sentinel: each milestone, its gate
  results with evidence, what is still open, and the Assumptions from both
  `request.md` and `progress.md`.
