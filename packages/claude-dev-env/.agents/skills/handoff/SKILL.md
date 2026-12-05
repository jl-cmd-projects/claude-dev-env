---
name: handoff
description: "Write a handoff for moving work to a new session in a different environment. Use when the user types /handoff or says they are moving the work to another session."
---

# Handoff

I'm moving this work to a new session in a totally different environment. If you have workers, background jobs or watchers running, pause that work now and stop them at a safe point. Commit and push everything to branches on the repo, so a session outside your environment can reach all of it. Confirm that no worktree has uncommitted or unpushed work.

Then write one handoff, in the first person, as if I wrote it. It must be complete on its own: everything the next session needs is either in the handoff or in a pushed branch, with no local files, scratch paths or session-only state.

## Structure

Read [the handoff structure](reference/structure.md) and [the sample](reference/sample.md) before you write. The handoff has a short top for me, which is What this does and a flowchart, and one `Full detail` fold for the next session.

## Language

Read [the language rules](reference/language.md) before you write. The top is in plain words for me. The fold names the exact discipline of the work and is written in that discipline's expert terms.

## Rules

- State only what is true now and needed to continue. Read the live state of each pull request, branch and run before you write it.
- State only work that was done.
- Leave out how-to-work advice, tooling tips, and blockers that were specific to your environment.
- Leave out every out: no optional steps, "if possible", "or report why", fallbacks, or any wording that lets an agent stop short of the goal.
- Be concise. Every sentence states a fact the next session needs.
