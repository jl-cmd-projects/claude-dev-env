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

- Write the top for me, in plain words. A 12 year old should be able to read it and understand it. Use no jargon in its sentences or in the flowchart labels.
- Write the fold for an expert in the domain the work belongs to. Use the terms that domain's experts use.
- Name each thing by its own name: the exact identifier, API name, field name, repository path, error string, or the standard name of the method or measure.
- Leave a term of art as it is. Add no paraphrase of it and no definition an expert knows.
- Give each number with its unit, its sample size, and what it measured.

## Rules

- State only what is true now and needed to continue. Read the live state of each pull request, branch and run before you write it.
- State only work that was done.
- Leave out how-to-work advice, tooling tips, and blockers that were specific to your environment.
- Leave out every out: no optional steps, "if possible", "or report why", fallbacks, or any wording that lets an agent stop short of the goal.
- Be concise. Every sentence states a fact the next session needs.
