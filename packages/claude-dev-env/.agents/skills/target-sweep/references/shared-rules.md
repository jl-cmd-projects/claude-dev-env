# Shared sweep rules

Every playbook follows these rules plus [inverse-trust-pyramid.md](inverse-trust-pyramid.md).

## Execution sequence

1. Freeze baseline: runtime lines, duplicates, passing checks, and 5-round P95 harness (`benchmark-checklist`).
2. Cut first: delegate to `cleanup` (target 90% deleted or 90% faster; stop at first failing gate).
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
