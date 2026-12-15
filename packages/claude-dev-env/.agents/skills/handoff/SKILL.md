---
name: handoff
description: "Write a handoff for moving work to a new session in a different environment. Use when the user types /handoff or says they are moving the work to another session."
---

# Handoff

I'm moving this work to a new session in a totally different environment. First check whether you can identify the destination's model and effort for each remaining agent assignment, as [the execution plan](reference/execution.md) describes. If you cannot identify a compatible model and effort pair for a remaining assignment, ask me once and wait for the answer while your work keeps running. Missing benchmark scores alone never need a question. A known conflict between my requirements and the destination catalog needs no question: handle it as the execution plan says. Then, if you have workers, background jobs or watchers running, pause that work now and stop them at a safe point. Commit and push everything to branches on the repo, so a session outside your environment can reach all of it. Confirm that no worktree has uncommitted or unpushed work.

Then write one handoff, in the first person, as if I wrote it. It must be complete on its own: everything the next session needs is either in the handoff or in a pushed branch, with no local files, scratch paths or session-only state.

## Structure

Read [the handoff structure](reference/structure.md), [the execution plan](reference/execution.md) and [the sample](reference/sample.md) before you write. Keep the short top for me. Put the plan for the next session inside the single `Full detail` fold. The plan overrides the trigger "State only work that was done": the progress you report stays limited to verified work, and the Open route describes the work still to come. It also overrides the how-to-work advice part of the trigger "Leave out how-to-work advice, tooling tips, and blockers that were specific to your environment" for the plan's assignments. Blockers specific to the departing environment stay out.

## Language

Read [the language rules](reference/language.md) before you write. The top is in plain words for me. The fold names the exact discipline of the work and is written in that discipline's expert terms.

## Rules

- Read the live state of each pull request, branch and run. Claim only verified progress.
- Keep my requirements separate from suggested assignments and time estimates. Neither a missed target nor an unavailable tool changes the finish line.
- Leave out generic advice and blockers specific to the departing environment.
