# Inverse Trust Pyramid & Performance Compass

Modeled on Lauren Tan's (`@poteto`) SpaceXSI / Grok Bot talk *All Code Is Slop (Except Mine)* (AI Engineer Code Summit 2026) and the local `pstack` principles.

## Inverse Trust Pyramid (widest = highest leverage)

1. **Codebase boundaries (widest).** Separate pure domain (`core/`), I/O and caches (`ingest/`), render/adapters (`ui/`), and static gates (`guards/`). Make the slow or wrong path structurally impossible to import.
2. **Static analysis.** Convert every recurring regression (cross-layer imports, sync I/O on hot paths, blocking external fonts, ad-hoc timers, regex HTML surgery, hack comments, banned default colors) into an immediate lint/test failure pointing to the sanctioned path.
3. **Verification.** Machine-verifiable proofs: property tests (`fast-check` / `hypothesis`), true E2E tests against the real artifact, and frozen P95 budgets.
4. **Prose & prompts (thin).** Keep only judgment calls that cannot be mechanically checked. Never add a second warning paragraph when a check can fail closed.
5. **Human review (narrow tip).** Last resort, never the primary defense against regressions.

## Performance Mantras (apply cheapest-first)

1. **Don't do it** — delete unused work, duplicate daemons, blocking assets, and speculative reads.
2. **Don't do it again** — cache pre-parsed metadata, pre-serialized buffers, and ETags keyed by `mtime`/`size` or hash.
3. **Do it less** — bound scans, paginate/batch APIs, patch keyed DOM rows instead of rebuilding full lists.
4. **Do it later** — defer off-critical-path work behind background refreshes or explicit user actions.
5. **Do it when they're not looking** — precompute snapshots and indexes before the request arrives.
6. **Do it concurrently** — parallelize independent I/O (`Promise.all` / `ThreadPoolExecutor`) inside headroom guards.
7. **Do it cheaper** — only after 1→6, optimize hot loops and allocations.

## Frozen P95 Benchmark Checklist (`benchmark-checklist`)

Before claiming any speedup, freeze one repeatable harness and report:

- **Workload:** realistic worst-case size & churn (e.g., 100 rows, real repo size, real payload bytes).
- **Runs:** ≥5 alternating A/B rounds; report median, range, **P95**, and **P99/max**.
- **Work & errors:** verify identical work happened and `errors === 0`.
- **Named limiter:** isolate TCP/loopback/DNS overhead (e.g., keep-alive vs fresh connect) before trusting the number.
- **Keep-or-revert:** one hypothesis per measurement; revert changes that stay within noise or break the regression gate.

## Comment hygiene

Strip comments that excuse hacks (`// hack`, `// workaround`, `// TODO perf`). Future agents read them as permission slips. Fix the structure or put an explicit allowlist entry in the guard with an owner and expiry.
