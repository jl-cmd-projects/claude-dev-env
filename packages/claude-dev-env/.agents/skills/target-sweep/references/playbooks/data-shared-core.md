# Data, SQL & shared core

Consolidate shared data layers, cut P95 latency for reads and pure computes, and enforce invariants at boundaries and tests. Follow [`../inverse-trust-pyramid.md`](../inverse-trust-pyramid.md) for the trust pyramid, performance order, benchmark rules, and comment hygiene.

## Use when

- `python-automation`: `shared_utils/` (including `shared_utils/theme_db/`), `config/`, `packages/` (including `packages/file_store/`), `data/` (such as `data/midjourney_sref_catalog.json`), and Neon/Postgres theme DB schemas, migrations, or writers.
- `claude-dev-env`: `packages/claude-dev-env/`, root `config/`, `packages/claude-dev-env/_shared/`, and pure JS/Python cores such as `packages/claude-dev-env/.agents/skills/agent-status-page/status_core.js`, `agent-hub/hub_core.js`, and `work-board/board_core.js`.
- Triggers: `shared_utils`, `data`, `sql`, `neon`, `postgres`, `db`, `database`, `config`, `packages`, `schema`, `migration`, `core`, `model`, or `.sql` files.

## Baseline & P95 target

Freeze one repeatable harness per [`../inverse-trust-pyramid.md`](../inverse-trust-pyramid.md) at realistic worst-case row counts, payload bytes, and state depth before editing.

Record before and after:

- **Query and compute latency:** P50, P95, and P99 in ms.
- **Query count per operation:** total round-trips and N+1 count.
- **Peak memory:** resident bytes (RSS or heap) across the full run.
- **Duplicate helper count:** overlapping parsers, normalizers, SQL builders, and shape validators.
- **Cold import time:** fresh-process import duration in ms for core packages and CLIs.
- **Named limiter:** classify the bottleneck as N+1 round-trips, full-table scans, repeated JSON parsing, or unindexed lookups before tuning.

Confirm identical outputs and zero errors across every measured run. Revert changes whose P95 stays within noise.

## Consolidate & cut

Delegate the first cut to `cleanup`, backing up at the first failing gate:

- Migrate every caller to the single canonical API, then delete legacy APIs in one wave.
- Collapse one-caller wrappers, pass-through adapters, and duplicate helper files.
- Replace repeated shape assumptions across modules with one authoritative registry or schema (for example, config JSON schemas, table column lists, or typed record builders).
- Batch SQL and API reads (`WHERE id = ANY(...)`, joins, or bulk fetches) instead of looping per item.
- Cache pre-parsed immutable metadata (catalogs, schemas, compiled patterns) once per process or key by `mtime`/size or content hash.
- Delete unused exports, dead config constants, and speculative columns before adding indexes or tuning loops.

## Structural guards

Encode rules as failing lints or tests rather than prose warnings:

- **Pure core isolation:** fail if pure core modules (`status_core.js`, `hub_core.js`, `board_core.js`, or pure `shared_utils/` helpers) import `fs`, network clients, DB drivers, subprocesses, or `process.env`/`os.environ`.
- **Parameterized SQL only:** reject string concatenation, f-strings, or template literals inside SQL execution calls.
- **Strict boundary parsing:** validate external payloads, JSON files, and DB rows at ingress; reject malformed shapes with actionable errors instead of coercing them away.
- **Safe state writes:** enforce a single writer or separated per-actor state files, and persist via temp file plus atomic rename (`os.replace` / `fs.renameSync` after flush) so crashes never truncate live state.
- **Context and import budgets:** check start-context size against `.claude/context-budget.json` and fail when cold import time or transitive dependency count exceeds the frozen budget.

## Testing net

Avoid mock-only coverage for SQL, serialization, or core state machines.

- **Property tests** (`hypothesis` in Python, `fast-check` in JS/TS):
  - **Idempotency:** applying normalization, upsert prep, or state folding twice matches applying it once.
  - **Round-trip serialization:** `parse(serialize(x))` equals `x` across valid boundary shapes, Unicode, empty collections, and large integers.
  - **Null and malformed boundaries:** arbitrary nulls, missing keys, wrong types, prototype keys, and truncated strings reject cleanly or stay safe with no crash.
  - **Sequence invariants:** arbitrary operation sequences preserve ordering, counts, uniqueness, and derived totals.
- **True E2E tests:** run SQL builders, readers, and writers against an isolated temp SQLite database or an isolated Neon branch (never production), and run pure JS/Python cores through their real CLI or service consumer on representative fixtures.

## Verify & handoff

1. Re-run the frozen benchmark harness and record the before/after table with the verified limiter.
2. Update the affected verification surface: `.claude/skills/verify/neon-writes.md` for Neon/Postgres write changes, the affected package README, and the core test suite (for example, `status_core.test.mjs`, `hub_core.test.mjs`, `board_core.test.mjs`, or `shared_utils/*/tests/`).
3. Run `deslop` and `no-comments` on touched files before committing.
4. Confirm tests, lints, and structural guards pass at the final diff.
5. Finish with `suggest` for the single highest-impact follow-up.

## Pitfalls

- **Prototype lookup hazards:** `index[userKey]` resolves inherited keys such as `constructor`, `toString`, or `__proto__`. Use `Object.hasOwn(index, key)`, a `Map`, or `Object.create(null)`.
- **Treating an absent parent as completed:** a missing `parent_id` target or deleted parent record does not mean the child finished. Keep it distinct as missing or orphaned state and fail closed where completion matters.
- **Silent fallback coercing corrupt JSON to empty state:** catching parse errors and returning `{}` or `[]` destroys real state on the next write. Fail loudly at the boundary and preserve the corrupt payload for inspection.
- **Leaving legacy compatibility shims behind:** keeping old re-exports, dual field names, or fallback wrappers after a migration lets callers drift back onto dead paths. Migrate callers and delete the old API in one wave.
