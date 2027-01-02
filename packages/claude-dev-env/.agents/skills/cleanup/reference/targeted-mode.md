# Cleanup: Targeted Mode

Runs **one** lane — **speed-focused** OR **cleanup-focused** — chosen explicitly for the target. Record which lane you chose before editing.

Prior `cleanup/*` commits, a `cleanup: ran` label, or earlier cleanup passes never excuse skipping the chosen lane on the current `HEAD`.

## Common setup

1. Record the baseline: files in scope, line count, passing checks, and chosen lane (`speed-focused` or `cleanup-focused`).
2. Keep the diff focused on the target with zero unrelated files.

## Lane A: Speed-focused

1. Run baseline timing with interleaved A/B pairs, name the slowest step (limiter), and record the startup and import floor when relevant.
2. List who consumes each result on the hot path. Remove work no one consumes, move once-only work out of the loop, and defer work no one waits for. Then optimize what remains with structural swaps (for example, batching, deterministic replay over OS threads, or standard library helpers) without weakening invariants or findings.
3. Skip a separate Pass 2 line-trim pass; keep diffs clean and minimal.
4. Re-measure with interleaved A/B pairs, repeat until near the named floor, keep only measured gains, and verify existing checks pass.

## Lane B: Cleanup-focused

1. Delete dead or redundant code, shrink bloat, and consolidate repetition. For surgical bug fixes, keep the minimum lines needed to prove and repair the defect.
2. Skip chasing a 90% speedup swap and skip a separate speed pass.
3. When the target executes code, still run targeted timing before and after (use interleaved A/B pairs if reporting a speedup).
4. Verify parity, existing checks, and regression checks pass.

## Report

Complete every item in [output.md](output.md). Report surgical bug fixes separately from bulk code cuts.
