# Shared sweep rules

Every playbook follows these rules, `## Working principles` from `~/.claude/_shared/prompt-principles/principles.md` (included verbatim in every spawned worker brief), and [inverse-trust-pyramid.md](inverse-trust-pyramid.md).

## Execution sequence

1. Freeze baseline: runtime lines, duplicates, passing checks, and 5-round P95 harness (`benchmark-checklist`).
2. Cut first: route `cleanup` to one mode (stop at first failing gate):
   - `full-mode` (both lanes): speed-focused Pass 1 plus cleanup/trim-focused Pass 2 for new scaffolding, scripts, large additions, multi-PR or repo-wide sweeps (90% bar, draft-lock working PRs, shared-helper estimate and PR-size split check, restore ready after checks).
   - `targeted-mode` (one lane, chosen explicitly): `speed-focused` (structural swaps, interleaved A/B timing, named limiter/floor, clean diff without Pass 2 trim) OR `cleanup-focused` (delete dead/redundant code, shrink bloat, consolidate repetition; time if executable and verify parity/tests, skipping 90% speedup swaps).
3. Optimize cheaply: apply Mantras 1→7 before hot-loop edits; revert changes within noise or raising errors.
4. Lock structurally: add fail-closed guards so slow, unsafe, or duplicate paths fail before merge.
5. Prove behavior: add `fast-check` / `hypothesis` property tests and built-artifact E2E tests (avoid mock proxies).
6. Re-measure: rerun the frozen harness with identical work, `errors === 0`, and named limiter; drop backups.

## Handoff & hygiene

- Update the matching verify playbook or `.agents/skills/verify/features/` map when contracts change.
- Run `deslop` and `no-comments` before commit; remove excuse comments and banned emphasis words.
- Keep diffs free of secrets, tokens, cookies, local home paths, and prohibited private terms.
- Isolate test state (`tmp_path` or `mkdtempSync` + cleanup) and scrub inherited live env vars.
- Close with `suggest` naming the single highest-impact follow-up.
