# Whole-repo sweep

Apply [../shared-rules.md](../shared-rules.md) and [../inverse-trust-pyramid.md](../inverse-trust-pyramid.md).

## Use when

- Target is `whole repo`, `entire repo`, `all`, `everything`, `repo-wide`, `monorepo`, or empty.
- `classify_target.mjs` returns 3+ categories (`fan_out: true`), or spans both repos:
  - Companion: `shared_utils`, `CDP Automations`, `.github`, `docs`, `tools`, `New Theme Automation`, `tests`.
  - `claude-dev-env` (`packages/claude-dev-env`, `.agents/skills`, hooks, `scripts`, `config`, `tests`, `.github`).

## Fan-out & isolation

1. Inventory top-level dirs: file counts, runtime lines, duplicate scripts, daemons, scheduled jobs.
2. Run `node <this-skill>/scripts/classify_target.mjs <subtrees...>` to map each subtree to one playbook.
3. Assign shared files (`.github/workflows`, `AGENTS.md`, lockfiles, registries, `verify` router) to one owner wave.
4. Spawn one worker per category in an isolated worktree (`separate-before-serializing-shared-state`).
   Carry `## Working principles` verbatim from `~/.claude/_shared/prompt-principles/principles.md`.
5. Serialize shared-file edits through the coordinator.

## Baseline & P95 matrix

| Category | Runtime lines | Duplicate files | Current P95 & limiter | Test/guard coverage | Target budget |
| --- | --- | --- | --- | --- | --- |
| `data-shared-core` | TBD | TBD | TBD (limiter: TBD) | TBD | TBD |
| `ci-hooks-tooling` | TBD | TBD | TBD (limiter: TBD) | TBD | TBD |
| `<other matched>` | TBD | TBD | TBD (limiter: TBD) | TBD | TBD |

Replace every `TBD` (or mark `unmeasured` with reason) before edit waves; rank highest-leverage rows first.

## Waves & cross-cutting verify

1. Delete dead code, unreachable scripts, duplicate daemons, stale configs, and dead fixtures.
2. Establish canonical `data-shared-core` helpers and fail-closed static/boundary guards (`guards/` or CI lints).
3. Land one cohesive PR slice per category inside diff-size and CI-shard gates.
4. Migrate remaining callers and delete legacy compatibility shims in one final wave.
5. Gate combined tree: zero cross-layer regressions, context-budget bloat, or leaked state; update `verify` router rows.

## Handoff

- Per category: line delta, duplicate files removed, before/after P95 + limiter + errors, guards added, proofs run.
- File out-of-scope or blocked items as tracked issues with owner area and reason.

## Pitfalls

- Monolithic PRs hide regressions and exceed review gates; slice strictly by category.
- Tuning loops inside duplicate scripts wastes effort; delete duplicates before optimizing.
- Editing shared main checkouts causes collisions; isolate each worker in its own worktree.
- Proxy microbenchmarks or cold-cache guesses mask the active limiter; report alternating A/B runs only.
