---
name: handoff
description: "Write a handoff for moving work to a new session in a different environment. Use when the user types /handoff or says they are moving the work to another session."
---

# Handoff

I'm moving this work to a new session in another environment. Write one brief handoff in the first person, as if I wrote it, so the next session can finish from the handoff alone, carrying any local text files inline through `handoff_packet.py build` and using pushed branches for repository work.

## Steps

1. **Pause safely.** Stop active workers, background jobs, and watchers at a safe point.
2. **Sync repository state when working in a repository.** Commit and push local changes to remote branches, confirm no worktree holds unpushed work, and read live branch and pull request state. Skip this step on non-repository work.
3. **Draft the handoff** following [the handoff specification](reference/structure.md) and [the samples](reference/sample.md).
4. **Build the packet** with `python3 ~/.claude/hooks/blocking/handoff_packet.py build <draft> -o <handoff>`. It injects `## Working principles` from `~/.claude/_shared/prompt-principles/principles.md` and inlines every local text file named in the handoff into `## Full contents of files referred to` inside the `Full detail` fold. When it refuses a file because it sits inside a git checkout, is binary, or exceeds the size limit, push repository files to a remote branch and name the repository, branch, and path.
5. **Send the built text whole.** A hook blocks a handoff that omits `## Working principles` or names a local file without its current contents.

## Boundaries

- State verified facts only for current status and prior attempts.
- Leave how to design, build, and solve the work to the receiving session, as [the handoff specification](reference/structure.md) defines.
- Keep hard boundaries apart from prior attempts, and leave out environment-specific blockers, build recipes, model tables, jargon, repetition, and filler.
