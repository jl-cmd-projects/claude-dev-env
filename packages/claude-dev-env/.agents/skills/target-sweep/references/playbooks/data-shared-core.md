# Data, SQL & shared core

Apply [../shared-rules.md](../shared-rules.md) and [../inverse-trust-pyramid.md](../inverse-trust-pyramid.md).

## Use when

- Companion repo: `shared_utils/` (`theme_db/`), `config/`, `packages/` (`file_store/`), `data/midjourney_sref_catalog.json`, SQL migrations.
- `claude-dev-env`: `packages/claude-dev-env/`, `_shared/`, `config/`, `status_core.js`, `hub_core.js`, `board_core.js`.
- Triggers: `shared_utils`, `data`, `sql`, `neon`, `postgres`, `db`, `config`, `packages`, `schema`, `core`, `.sql`.

## Baseline & P95 target

- Query/compute P50, P95, P99 (ms), round-trips and N+1 count, peak RSS/heap bytes.
- Duplicate helper count (parsers, normalizers, SQL builders, validators) and cold import time (ms).
- Limiter: N+1 round-trips, full-table scans, repeated JSON parsing, or unindexed lookups.

## Consolidate & cut

- Migrate callers to one canonical API and delete legacy APIs in one wave.
- Collapse one-caller wrappers, pass-through adapters, and duplicate helpers into one schema/registry.
- Batch SQL/API (`WHERE id = ANY(...)`, joins); cache parsed metadata by `mtime`/size/hash.
- Delete unused exports, dead constants, and speculative columns before tuning loops.

## Structural guards

- Pure core ban: forbid `status_core.js`, `hub_core.js`, `board_core.js`, pure `shared_utils/` I/O/DB/env.
- Parameterized SQL only: reject string concat, f-strings, or template literals in SQL execute calls.
- Strict boundary parsing: validate external payloads, JSON, and DB rows at ingress with actionable errors.
- Atomic state writes: single writer or per-actor files via temp file + rename (`os.replace` / `fs.renameSync`).
- Budgets: file/hook caps in `.claude/context-budget.json`; 20k projection via `start_context_projection.py`.

## Testing & verify

- Property tests: idempotency, `parse(serialize(x))` round-trips, null/malformed/prototype inputs, sequence invariants.
- E2E: run SQL against isolated temp SQLite or Neon branch (never production); drive pure cores via live CLI/consumer.
- Verify docs: `neon-writes`, package README, `{status,hub,board}_core.test.mjs`, `shared_utils/*/tests/`.

## Pitfalls

- `index[userKey]` resolves inherited prototype keys; use `Object.hasOwn(index, key)`, `Map`, or `Object.create(null)`.
- Missing `parent_id` never means completed; keep orphaned state distinct and fail closed.
- Catching corrupt JSON and returning `{}` or `[]` destroys live state on next write; fail loudly and keep payload.
- Legacy compatibility shims let callers drift back; migrate and delete in one wave.
