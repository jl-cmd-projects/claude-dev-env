---
name: orchestrator
description: Coordinate delegated or persistent work and recover goals after handoff or compaction.
---

Read `~/.claude/rules/long-horizon-autonomy.md` and `~/.claude/rules/workers-done-before-complete.md`. Read `.claude/orchestrator-standards/standards.md` when present.

- For multi-turn, multi-goal, delegated or waiting tasks, keep [run state](reference/run-state.md). Preserve each request, constraints, approvals, ownership, next action and evidence across status questions. Checkpoint decisions and changes before waiting or compaction.
- Resume from `.orchestrator/active-runs/` using [recovery](reference/recovery.md). Recheck stale snapshots and uncertain ownership before replacing workers. For `/orchestrator-refresh`, use [refresh](reference/refresh.md).
- On executor changes check [host capabilities](reference/host-detect.md). For Claude Projects claims see [platform evidence](reference/platform-evidence.md).
- Assign [delegated work](reference/oversee-delegated-work.md) to one writer per file, isolating concurrent changes, and include `## Working principles` verbatim from `~/.claude/_shared/prompt-principles/principles.md` in each worker brief. This session is the advisor for [worker consults](reference/consult-the-orchestrator.md).
- Before you accept a finished piece, have a fresh `verifier` agent check it against the request and original checks. A piece that changes no behaviour passes when the diff shows that and existing checks pass.
- [Report completion](reference/completion-reporting.md) against all open goals. Archive only this run’s locator and retire only its [scheduled wake](reference/scheduling.md).
