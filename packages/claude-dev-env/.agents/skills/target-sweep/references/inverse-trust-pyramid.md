# Inverse Trust Pyramid & Performance Compass

Rubric modeled on Lauren Tan's (`@poteto`) talk *All Code Is Slop (Except Mine)* and `pstack` principles.

## Inverse Trust Pyramid (widest = highest leverage)

1. **Codebase boundaries.** Split pure core, I/O/caches, adapters/render, and static guards so wrong imports fail.
2. **Static analysis.** Turn recurring regressions into lint or schema failures pointing to the sanctioned path.
3. **Verification.** Property tests (`fast-check` / `hypothesis`), built-artifact E2E tests, and frozen P95 budgets.
4. **Prose.** Keep only judgment calls no check can enforce.
5. **Human review.** Last resort, never the primary guard.

## Performance principles

Follow `~/.agents/AGENTS.md` (source: `packages/claude-dev-env/AGENTS.md`, section `#performance-principles`).

## Frozen P95 checklist

- Worst-case workload size and churn; ≥5 alternating A/B rounds reporting median, range, P95, and P99/max.
- Identical work done, `errors === 0`, and named limiter isolated before trusting timings.
- One hypothesis per run; revert noise or regressions.
