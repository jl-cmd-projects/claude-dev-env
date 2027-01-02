---
name: alwaysfix
description: Supervise a long-running automation and resolve incidents through tested fixes.
---

## The loop

Only repository code may touch production, including diagnosis. Snapshot before each production write. Park an isolated item failure. Stop affected work at an item boundary on repeated or fatal failures (auth, source changes, provenance mismatch, crash).

Monitor every terminal state and preserve sanitized per-item logs and UI evidence. A success-only filter hides crashes. On Windows Git Bash run [follow-log.sh](scripts/follow-log.sh) in the foreground. See [failure modes](reference/failure-modes.md).

For each incident reproduce the user-visible failure through the job entry point including transport, retries and wrappers against a local capture or sandbox. Require failure before the fix and success afterward. Test pushed commits in a separate run worktree before clearing the stop file and restarting. Verify live before queue merge unless the repository requires offline proof. Keep unrelated default-branch failures separate.

## Root causes and performance

Fix root causes on every incident: do the hard, right thing and reject workarounds. Caching, timeouts, limits, and caps are a crutch until the code is fast.

Keep cold bugfixes simple. On hot paths and at scale, never accept the first working result; compute hardware limits in bandwidth, cycles, cores, or frame time, iterate hard until near them, and keep only measured gains. Keep pacing and caps that protect an account or a person.

## Shared queue and existing fixes

Before opening a new repair pull request, inspect exact failing check names and error lines across both check runs and commit statuses, and search open and queued pull requests touching the failing file.

When a verified fix for a shared or default-branch break is already open or queued (especially a `MERGEABLE` entry queued behind failing earlier entries), promote that fix to the front of the queue to clear the blockage before queueing another repair.
