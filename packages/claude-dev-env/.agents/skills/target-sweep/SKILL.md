---
name: target-sweep
disable-model-invocation: true
description: Consolidate, tune P95, guard, and test any target via category playbooks.
---

# Target sweep

Route any target to category playbook(s), applying [references/shared-rules.md](references/shared-rules.md) and [references/inverse-trust-pyramid.md](references/inverse-trust-pyramid.md).

## Resolve and route

1. Take an explicit path, feature, PR, or `whole repo`; if omitted, infer from changed files or ask once.
2. Classify deterministically:

```bash
node <this-skill>/scripts/classify_target.mjs <target-or-paths...>
```

Validate this skill after editing: `node <this-skill>/scripts/check_target_sweep.mjs`.

3. Open every matched playbook (one fresh worker per playbook when `fan_out: true`; include `## Working principles` verbatim from `~/.claude/_shared/prompt-principles/principles.md` in each worker brief):

| Category | Playbook | Use when |
| --- | --- | --- |
| UI & dashboards | [`references/playbooks/ui-dashboard.md`](references/playbooks/ui-dashboard.md) | HTML/CSS/JS views, hubs, status/review pages |
| Theme & media pipelines | [`references/playbooks/theme-pipelines.md`](references/playbooks/theme-pipelines.md) | Prep, Convert, icons, Dialer, sounds, STP, cert fixes |
| Export & submission | [`references/playbooks/export-submission.md`](references/playbooks/export-submission.md) | Portal/CDP, discounts, uploads, publish, API sync |
| Tests & evals | [`references/playbooks/tests-evals.md`](references/playbooks/tests-evals.md) | Test suites, fixtures, evals, property/E2E checks |
| CI, hooks & tooling | [`references/playbooks/ci-hooks-tooling.md`](references/playbooks/ci-hooks-tooling.md) | Workflows, hooks, scripts, registries, CLI tools |
| Data, SQL & shared core | [`references/playbooks/data-shared-core.md`](references/playbooks/data-shared-core.md) | `shared_utils`, DB/SQL, configs, pure cores |
| Whole repo | [`references/playbooks/repo-wide.md`](references/playbooks/repo-wide.md) | Full-repo audit or 3+ matched categories |

## Composes with

`cleanup` (`full-mode` both lanes / `targeted-mode` speed or cleanup), `suggest`, `poteto-mode` (`perf-issue`, `hillclimb`, `architect`, `benchmark-checklist`), `deslop`, `no-comments`, `create-verification-skill`, `maintain-verification-skill`, `principle-encode-lessons-in-structure`, `principle-boundary-discipline`, `principle-separate-before-serializing-shared-state`, `principle-explain-the-number`.
