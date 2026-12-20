---
name: target-sweep
disable-model-invocation: true
description: Consolidate, tune P95, guard, and test any target via category playbooks.
---

# Target sweep

Consolidate overlap, cut bloat, optimize P95, lock slow paths out structurally, add property + true E2E tests, and update the target's verification skill — on **any** target you point at.

## Resolve and route

1. Accept an explicit target path, feature, PR, or `whole repo`. If omitted, infer from the current session's changed files or ask once.
2. Run the deterministic classifier to pick matching playbook(s):

```bash
node <this-skill>/scripts/classify_target.mjs "<target-or-paths>"
```

3. Open every matched playbook below (or all matched playbooks when sweeping a whole repo — **one fresh worker per playbook**, separated by path):

| Category | Playbook | Use when |
| --- | --- | --- |
| UI & dashboards | [`references/playbooks/ui-dashboard.md`](references/playbooks/ui-dashboard.md) | HTML/CSS/JS views, status pages, hubs, review pages, Electron/web UI |
| Theme & media pipelines | [`references/playbooks/theme-pipelines.md`](references/playbooks/theme-pipelines.md) | Convert, Prep, icons, Dialer, sounds, wallpaper strips, STP promotion, cert fixes |
| Export & submission | [`references/playbooks/export-submission.md`](references/playbooks/export-submission.md) | Portal/CDP automations, Seller Portal, discounts, YouTube uploads, delivery/API sync |
| Tests & evals | [`references/playbooks/tests-evals.md`](references/playbooks/tests-evals.md) | Test suites, fixtures, eval harnesses, property tests, Playwright E2E |
| CI, hooks & tooling | [`references/playbooks/ci-hooks-tooling.md`](references/playbooks/ci-hooks-tooling.md) | `.github/workflows`, `.github/ci`, `.claude/hooks`, scripts, CLI tools |
| Data, SQL & shared core | [`references/playbooks/data-shared-core.md`](references/playbooks/data-shared-core.md) | `shared_utils`, DB/SQL, config registries, pure core libraries, packages |
| Whole repo / multi-area | [`references/playbooks/repo-wide.md`](references/playbooks/repo-wide.md) | Full-repo audit, cross-area overlap, or targets matching 3+ categories |

## Shared sequence (every playbook)

Follow [`references/inverse-trust-pyramid.md`](references/inverse-trust-pyramid.md) (Lauren Tan's Poteto Pyramid + Performance Mantras) at every step:

1. **Audit & freeze baseline.** Record runtime line count, duplicate/overlap files, passing checks, and a repeatable **5-round P95 benchmark** (with error count, work done, and named limiter per `benchmark-checklist`).
2. **Consolidate & cut.** Delegate to `cleanup` (try deleting 90% or reaching 90% faster without breaking behavior; back up at the first failing gate). Apply Performance Mantras 1→7 before micro-optimizing.
3. **Lock down structurally.** Add automated boundary/static/runtime guards (`guards/` or repo lint/test) so slow, blocking, duplicate, or low-contrast paths fail immediately instead of becoming prose warnings.
4. **Prove every feature.** Add property tests (`fast-check` / `hypothesis`) for every domain invariant and true E2E tests for every user-facing flow — never mock-only proxies.
5. **Re-measure & keep honest.** Re-run the exact frozen P95 harness, compare before vs after, and drop dead backups.
6. **Update verification & pick next.** Update the target's verification skill (`create-verification-skill` / `maintain-verification-skill` / project `verify`), run `deslop` / `no-comments` before commit, and finish with `suggest` for the single highest-impact follow-up.

## Composes with (do not duplicate)

- `cleanup` — 90% deletion / optimization pass
- `suggest` — single highest-impact follow-up
- `poteto-mode` — `perf-issue`, `hillclimb`, `architect`, `benchmark-checklist`
- `principle-encode-lessons-in-structure`, `principle-boundary-discipline`, `principle-separate-before-serializing-shared-state`, `principle-explain-the-number`
