# Cleanup: Full Mode

Runs **both** lanes — speed-focused Pass 1 AND cleanup/trim-focused Pass 2 — on new scaffolding, scripts, large additions, multi-PR batches, repo-wide sweeps, or targets aiming at the 90% deletion or 90% speedup bar.

Prior `cleanup/*` commits, a `cleanup: ran` label, or earlier cleanup passes never excuse skipping a fresh Pass 1 or Pass 2 on the current `HEAD`.

## Steps

1. **Draft-lock working PRs.** Mark each working PR draft before editing. Restore ready status only after final verification passes.
2. **Record the baseline.** Capture files in scope, line count, and passing checks. For executable targets, time them before editing with interleaved A/B pairs, run a separate profiler, measure the startup and import floor, and name the slowest step.
3. **Check `origin/main` for shared helpers.** Inspect `origin/main` and sibling PRs or batches for reusable harnesses, wrappers, or boilerplate before editing one target in isolation. Never import unmerged sibling branches.
4. **Pass 1 — speed-focused lane (as-is).** Apply structural swaps and dead-code cuts aiming for 90% speedup or 90% deletion without weakening invariants or findings. Examples include deterministic replay over OS threads, cached builds or subprocesses, and standard library or repository helpers. Do not stop after minor trims (dead imports, whitespace, tiny helper merges). If stopping below 90%, back up to the smallest working point and record each kept block with why removing it breaks behavior and which swap you tried. Always run a fresh speed benchmark and optimization attempt on the current `HEAD` regardless of prior cleanup history.
5. **Pass 2 — cleanup/trim-focused lane (fresh agent).** Run a fresh agent to cut dead or redundant code and trim lines back down (mandatory whenever Pass 1 grew lines) while keeping Pass 1 speed across interleaved A/B pairs. Prove byte-for-byte output parity and run in-memory mutation proofs showing checks still catch defects. Estimate reusable helper lines. Always run a fresh deletion and simplification attempt on the current `HEAD` regardless of prior cleanup history.
6. **Shared-helper PR and PR-size split check.** When multiple callers share repeated code, split it into one shared-helper PR. When a diff exceeds the repository size limit (for example, over 400 lines warns and over 600 lines splits), split into cohesive slices.
7. **Verify, restore ready, and report.** Re-run tests and checks, re-measure runtime with interleaved A/B pairs, flip draft PRs back to ready, confirm prior approvals survived (note any invalidated approval), and complete every item in [output.md](output.md).
