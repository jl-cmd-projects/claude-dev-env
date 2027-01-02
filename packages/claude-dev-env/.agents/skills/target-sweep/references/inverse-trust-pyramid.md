# Inverse Trust Pyramid & Performance Compass

Rubric modeled on Lauren Tan's (`@poteto`) talk *All Code Is Slop (Except Mine)* and `pstack` principles.

## Inverse Trust Pyramid (widest = highest leverage)

1. **Codebase boundaries.** Split pure core, I/O/caches, adapters/render, and static guards so wrong imports fail.
2. **Static analysis.** Turn recurring regressions into lint or schema failures pointing to the sanctioned path.
3. **Verification.** Property tests (`fast-check` / `hypothesis`), built-artifact E2E tests, and frozen P95 budgets.
4. **Prose.** Keep only judgment calls no check can enforce.
5. **Human review.** Last resort, never the primary guard.

## Performance Mantras (cheapest first)

1. **Don't do it** — list who consumes each result, then delete unused work, duplicate daemons, blocking assets, speculative reads.
2. **Don't do it again** — move work that needs to run once out of the loop, and read, parse or build each input once per run. A cache is a crutch until the code behind it is fast.
3. **Do it less** — bound scans, batch APIs, patch keyed DOM rows in place.
4. **Do it later** — defer off-critical-path work to background refresh or user action.
5. **Do it when idle** — precompute snapshots and indexes ahead of requests.
6. **Do it concurrently** — parallelize independent I/O inside headroom caps.
7. **Do it cheaper** — tune hot loops and allocations last, until near the hardware limit for this data.

## Frozen P95 checklist

- Worst-case workload size and churn; ≥5 alternating A/B rounds reporting median, range, P95, and P99/max.
- Identical work done, `errors === 0`, and named limiter isolated before trusting timings.
- One hypothesis per run; revert noise or regressions.
