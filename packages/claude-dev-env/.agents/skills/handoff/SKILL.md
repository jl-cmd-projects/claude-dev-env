---
name: handoff
description: "Write a handoff for moving work to a new session in a different environment. Use when the user types /handoff or says they are moving the work to another session."
---

# Handoff

I'm moving this work to a new session in a totally different environment. Write one handoff, in the first person, as if I wrote it. The next session must be able to finish from the handoff and the pushed branches alone, with no local files, scratch paths or session-only state.

## Steps

1. **Settle the models.** Find the destination's model and effort for each remaining agent assignment, as [the execution plan](reference/execution.md) says. If no compatible pair can be found, ask me once and wait while your work keeps running. Missing benchmark scores never need a question. A known conflict between my requirements and the destination's catalog needs none either: handle it as the execution plan says.
2. **Stop safely.** Pause any workers, background jobs and watchers at a safe point.
3. **Push everything.** Commit and push it all to branches on the repo. Confirm that no worktree has uncommitted or unpushed work.
4. **Read the live state** of each pull request, branch and run.
5. **Write the draft** from [the handoff structure](reference/structure.md), [the language rules](reference/language.md), [the execution plan](reference/execution.md) and [the sample](reference/sample.md).
6. **Build the packet** with `python3 ~/.claude/hooks/blocking/handoff_packet.py build <draft> -o <handoff>`. It copies the full contents of every file the handoff names on this machine, such as a notes file under `/mnt/project-files` or `/tmp`, into a `Full contents of files referred to` section inside the fold. When it refuses a file because the file sits in a git checkout, is not text or is too large, push that file to a branch and name the branch and repository path.
7. **Send the built file's text whole**, by any route. A hook refuses a handoff that names a local file without its current contents.

## What it may claim

- Progress is verified work only. The Open route is the one place for work still to come and for advice on how to do it. There it overrides the triggers "State only work that was done" and "Leave out how-to-work advice, tooling tips, and blockers that were specific to your environment".
- My requirements stay apart from suggested assignments and time estimates. A missed target or a missing tool never moves the finish line.
- Generic advice and blockers specific to the departing environment stay out.
