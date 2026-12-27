---
name: alwaysfix
description: Supervise a long-running automation and resolve incidents through tested fixes.
---

## The loop

Only repository code may touch production, including diagnosis. Snapshot before each production write. Park an isolated item failure. Stop affected work at an item boundary on repeated or fatal failures (auth, source changes, provenance mismatch, crash).

Monitor every terminal state and preserve sanitized per-item logs and UI evidence. A success-only filter hides crashes. On Windows Git Bash run [follow-log.sh](scripts/follow-log.sh) in the foreground. See [failure modes](reference/failure-modes.md).

For each incident reproduce the user-visible failure through the job entry point including transport, retries and wrappers against a local capture or sandbox. Require failure before the fix and success afterward. Test pushed commits in a separate run worktree before clearing the stop file and restarting. Verify live before queue merge unless the repository requires offline proof. Keep unrelated default-branch failures separate.
