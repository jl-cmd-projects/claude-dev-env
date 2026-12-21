---
name: cleanup
description: Delete 90% of target code or optimize 90% without breaking checks.
---

# Cleanup

Run a focused deletion and optimization pass on `<target>`.

## Resolve the target

- Use the explicit `<target>` when the user names one.
- If `<target>` is omitted, infer it from session context:
  - When this session worked on one or more PRs, target those PRs.
  - When this session focused on a feature, module, or diff, target that scope.
  - Otherwise, ask the user which target to clean up.

## Classify the target

Split targets before setting expectations:

- **New scaffolding, scripts, or large additions:** apply the 90% deletion or 90% speedup bar.
- **Surgical bug fixes (small production diffs):** keep the minimum lines needed to prove and repair the defect with zero unrelated files. Report these separately from bulk code cuts.

## Procedure

1. Record the baseline: files in scope, line count, passing checks, and target classification. Whenever the target runs code (scripts, checks, tests, builds), time it before editing and name the slowest step.
2. When cleaning multiple PRs, a folder, or a batch, inspect sibling PRs and existing repository helpers before editing one target in isolation. Pull repeated harnesses, wrappers, or boilerplate into one shared helper instead of leaving copies behind.
3. Have an agent run the optimization pass. For new scaffolding, scripts, or large additions, try to delete 90% of the code without breaking anything; for surgical bug fixes, trim only unused code or unrelated files.
4. For 90%-bar targets where trimming lines stalls below 90%, test at least one structural swap before settling — for example, replace OS threads with deterministic replay, cache repeated builds or subprocesses, or replace custom code with the standard library or an existing repository helper.
5. For 90%-bar targets, do not stop after minor trims (dead imports, whitespace, tiny helper merges). If you still cannot hit 90% deletion or 90% speedup without breaking checks, back up to the smallest working point and list each kept block with why removing it breaks behavior and which structural swap you tried.
6. Re-run the relevant tests and checks, and re-measure runtime for every executable target, to prove the final state works.

## Output

Follow the required report checklist in [reference/output.md](reference/output.md).
