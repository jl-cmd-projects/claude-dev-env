---
name: e-swarm
description: Quota heavy. Coordinate parallel workers through a shared board.
disable-model-invocation: true
metadata:
  icon: hub
  logo: logo.svg
---

Use the [board](reference/portable-board-and-workers.md) for separate assignments, ownership and acceptance criteria. Include `## Working principles` verbatim from `~/.claude/_shared/prompt-principles/principles.md` in each worker's initial assignment brief. Keep verifiers read-only. Show the board or summary at creation and on request.

Wake the next peer with `@name`, `@prefix`, `@#channel` or swarm-wide `@all`. Tag `@coordinator` for decisions, blockers and deliverables. Pass the highest processed `#seq` as `since` (0 if lost) to avoid skipping concurrent posts. When everyone waits, the coordinator owns the next move. See [state](reference/overview-and-state.md) and [stalls](reference/stall-monitor.md).

Pause with `waiting`. Killing a worker destroys its isolated workspace. Land authorized changes first and account for child helpers. Close with `[done] <summary>` without mentions.
