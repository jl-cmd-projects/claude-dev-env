# Running the check

## Command

Run from the repository root:

```sh
node --experimental-strip-types .agents/skills/session-strip-journal-moves/scripts/check.mjs
```

Requires Node 22.6 or later (verified on Node 24.19.0) with zero external tools or JVM dependencies. Typical runtime is about 6 seconds.

## Options

- `--hooks <dir>`: verify an alternate `packages/session-strip/hooks` directory.
- `--maxDepth <n>`: override the default depth-4 exhaustive BFS bound for `journal.ts` + `moves.ts`.

## Exit codes

- `0`: every property holds within the stated bounds.
- `1`: one or more properties failed; stdout prints the shortest counterexample for each failed property.
- `2`: the state space hit its safety cap before exhaustion, or the script failed to start.

## Reading a failure

- **A passing property fails after an edit.** Replay the printed counterexample steps against `record`, `movesOf`, `stepMarksOf`, or the `drill.ts` handlers. When the printed sequence shows a broken move mark, stuck drill state, blank label, or dropped running helper, fix the production code and keep the property intact.
- **A new event kind or drill control appears in the hooks.** Add the new event to `journalEventsFor` or `drillEventsFor` in `scripts/check.mjs` so the bounded search covers it, then rerun.
- **Never weaken a property or narrow the event alphabet to turn a failure green.** Known findings on `main` stay documented in [properties.md](properties.md) until a dedicated fix lands.
