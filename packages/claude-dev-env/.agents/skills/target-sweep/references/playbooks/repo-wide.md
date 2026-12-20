# Whole-repo sweep

Consolidate, guard, benchmark, and verify every matched subsystem in isolated category slices, then retire legacy shims.

Follow [../inverse-trust-pyramid.md](../inverse-trust-pyramid.md) for layer order, performance mantras, the P95 benchmark checklist, and comment hygiene; do not restate those rules here.

## Use when

- Target is `whole repo`, `entire repo`, `all` (or `everything`, `repo-wide`, `monorepo`, or empty).
- `classify_target.mjs` returns 3+ categories (`fan_out: true`).
- Sweep spans both repositories or multiple top-level areas:
  - companion automation repo (~14,700 tracked files across `shared_utils`, `CDP Automations`, `.github`, `docs`, `tools`, `New Theme Automation`, `tests`).
  - `claude-dev-env` (`packages/claude-dev-env`, `.agents/skills`, hooks, `scripts`, `config`, `tests`, `.github`).

## Fan-out & isolation

1. Inventory every top-level directory and subtree: record file counts, runtime line totals, and duplicate scripts, daemons, or scheduled jobs before changing any file.
2. Run `node <this-skill>/scripts/classify_target.mjs <subtrees...>` to map each subtree to one playbook (`ui-dashboard`, `theme-pipelines`, `export-submission`, `tests-evals`, `ci-hooks-tooling`, `data-shared-core`).
3. Assign every shared file (`.github/workflows`, root `AGENTS.md`, lockfiles, config registries, `verify` router) to exactly one owner wave.
4. Spawn **one fresh worker per matched category**, each in an isolated git worktree with non-overlapping writable paths per `separate-before-serializing-shared-state`.
5. Never let two workers edit the same shared file, branch, or generated index; serialize shared-file updates through the coordinator.

## Baseline & P95 matrix

Build one table in a scratch file before edits, with one row per matched category:

| Category | Runtime lines | Duplicate files | Current P95 & named limiter | Test/guard coverage | Target budget |
| --- | --- | --- | --- | --- | --- |
| `data-shared-core` | TBD | TBD | TBD (limiter: TBD) | TBD | TBD |
| `ci-hooks-tooling` | TBD | TBD | TBD (limiter: TBD) | TBD | TBD |
| `<other matched>` | TBD | TBD | TBD (limiter: TBD) | TBD | TBD |

- Measure every row with one frozen repeatable harness matching the checklist in `../inverse-trust-pyramid.md`.
- Rank rows highest-leverage first: largest duplicate or dead surface, weakest structural guard, worst measured P95 bottleneck.
- Replace every `TBD` with measured values before starting edit waves; mark unmeasured cells `unmeasured` with the reason.

## Sequence & PR slicing

Execute four ordered waves and verify each wave before opening the next:

1. **Delete dead code & duplicates.** Run `cleanup` to remove unreachable scripts, duplicate daemons, stale configs, and dead fixtures before adding any abstraction.
2. **Establish shared core & structural guards.** Move canonical logic into `data-shared-core` and add fail-closed static or boundary guards (`guards/` or CI lints) so recurring regressions fail immediately.
3. **Land one cohesive PR slice per category.** Keep every PR under repo diff-size and CI-shard gates; execute category slices in parallel worktrees and merge one verified PR at a time.
4. **Delete legacy shims.** In the final caller wave, migrate remaining callers to the canonical path and delete compatibility wrappers, aliases, and fallback branches in the same wave.

## Cross-cutting verification

- Require every category slice to pass its playbook's property tests, end-to-end tests against the built artifact, and frozen P95 check.
- Run repo-level gates on the combined tree after each wave:
  - Zero cross-layer regressions across the companion automation repo (`shared_utils`, `CDP Automations`, `New Theme Automation`, `tools`) and `claude-dev-env` (`packages/claude-dev-env`, `.agents/skills`, hooks, `scripts`, `config`).
  - Zero context-budget bloat in root instructions, skill indexes, or always-loaded hooks.
  - Zero leaked secrets, credentials, or tracked local state in diffs, logs, or test fixtures.
  - Updated `verify` router rows covering every added, moved, or removed surface.
- Run `deslop` / `no-comments` hygiene on changed files before merge.

## Handoff & follow-up

Report one closing summary per matched category:

- **Line delta:** added, deleted, and net runtime lines plus duplicate files removed.
- **P95 delta:** before → after from the frozen harness (median, range, P95, P99/max, named limiter, error count).
- **Guards added:** file path and exact rule enforced.
- **Proofs run:** property test, E2E, and repo-gate commands with pass status.
- **Deferred items:** file each out-of-scope or blocked item as a tracked issue with owner area and reason.

Finish with `suggest` naming the single highest-impact next sweep based on measured remaining leverage.

## Pitfalls

- **Monolithic whole-repo PR.** Exceeds diff-size and review gates, hides which slice broke CI or P95, and prevents partial landing; slice strictly by category.
- **Micro-optimizing before deleting duplicates.** Tuning hot loops inside duplicate scripts, daemons, or speculative reads wastes effort; remove redundant work first.
- **Editing shared main checkouts directly.** Parallel workers collide on dirty files, lockfiles, and root configs; isolate every worker in its own git worktree with non-overlapping paths.
- **Reporting unmeasured proxy speedups.** Microbenchmarks, mock-only runs, or cold-cache guesses mask the active limiter; report only frozen alternating A/B runs with identical work and zero errors.
