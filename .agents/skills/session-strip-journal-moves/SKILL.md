---
name: session-strip-journal-moves
description: "Exhaustively check packages/session-strip turn-record, move-marking, press-drill, and action-cap invariants directly on journal.ts, moves.ts, drill.ts, steps.ts, helpers.ts, and view.ts. Use before and after any change to those files or types/index.d.ts, or when investigating carried-task move marks, drill toggles, or helper retention."
---

# Session strip journal, moves, and drill checks

The turn record, move builder, and press-drill helpers decide which move shows as active, what opens when a person clicks a move or step, and which running helpers survive the 400-action cap. A break hides active work, leaves a drill stuck open, or drops a running helper from the strip.

## Run

```sh
node --experimental-strip-types .agents/skills/session-strip-journal-moves/scripts/check.mjs
```

Flags, exit codes, and failure triage live in [reference/run.md](reference/run.md).

## Tool choice

The check runs a deterministic exhaustive state-space explorer in Node (`--experimental-strip-types`) directly against the production TypeScript modules. Java and TLC are absent on Windows workstations here, and executing the production modules directly prevents drift between a separate specification and the implementation.

## Properties and known findings

Plain-language statements of all seven properties, their user harms, and the two open findings at the sync commit are in [reference/properties.md](reference/properties.md).

## Scope, bounds, and coverage

Exact bounds, event alphabets, assumptions, and the function-level coverage map are in [reference/scope.md](reference/scope.md).

## Sync commit

`d866f2ef8a376dcdeec5a7f7ae9bcaa3f7339005` (`d866f2ef8`)

The check was confirmed against `packages/session-strip/hooks/journal.ts`, `moves.ts`, `drill.ts`, `steps.ts`, `helpers.ts`, `view.ts`, and `types/index.d.ts` at that commit. When `git log d866f2ef8..HEAD -- packages/session-strip/hooks packages/session-strip/types` shows later changes, re-run the check and confirm `scripts/check.mjs` still covers every public event kind and drill transition before advancing this commit SHA. Use `/maintain-formal-verification-skill` when a refactor drifts out of step with the check.
