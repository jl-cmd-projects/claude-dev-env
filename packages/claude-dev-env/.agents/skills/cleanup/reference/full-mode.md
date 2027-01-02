# Cleanup: Full Mode

Runs **both** lanes (speed-focused Pass 1 plus structural consolidation and fresh-agent Pass 2 trim) on the first shot. Aim at the 90% deletion or 90% speedup bar without weakening invariants, coverage, or findings.

## Steps

1. **Draft-lock working PRs.** Mark each working PR draft before editing. Restore ready status only after final verification passes.
2. **Record the baseline.** Capture files in scope, exact per-file line counts (`git diff --numstat`) split into production vs tests, and passing checks. For executable targets, capture a deterministic output parity fixture, time it with interleaved A/B pairs, run a separate profiler, measure the startup and import floor, and name the slowest step.
3. **Check `origin/main` for shared helpers.** Inspect `origin/main` and sibling PRs or batches for reusable harnesses, wrappers, or boilerplate before editing one target in isolation. Never import unmerged sibling branches.
4. **Pass 1 — speed and structural consolidation.**
   - Follow `## Working principles` from `~/.claude/_shared/prompt-principles/principles.md` on every hot path before optimizing what remains.
   - Apply structural swaps aiming for 90% speedup (deterministic replay over OS threads, fewer builds and subprocesses, batched I/O, standard library or repository helpers).
   - Collapse fragmented single-caller modules, thin pass-through wrappers, constant-only files, redundant dataclasses, and verbose test fixtures or files in the same first-shot run (merge and parametrize repetitive tests while keeping every behavioral assertion and patching only external boundaries).
   - Never stop after surface trims (dead imports, whitespace, docstring edits, or small helper merges).
5. **Pass 2 — mandatory fresh-agent ruthless trim.**
   - Over 200 functional lines, the push gate prints this pass as a ready prompt, measures it with git, and says when another is due. [When it asks again](../../../../hooks/features/bash-dispatchers.md) decides over any other stopping rule here. Use that prompt, paste the user's request into it word for word, include `## Working principles` verbatim from `~/.claude/_shared/prompt-principles/principles.md`, and fix lint and type errors before the pass so they do not grow the branch after it.
   - Always run a fresh agent after Pass 1 or after any multi-agent speed graft to drive both production and test lines down to their floor while keeping Pass 1 speed across interleaved A/B pairs.
   - **Stopping gate:** Never stop while net lines grew or stayed near baseline. Keep iterating structural consolidation and trim until one of three gates is met: (a) 90% deletion from baseline, (b) total added lines fit under the repository PR size limit, or (c) every remaining file is at its formatter/AST statement floor for distinct required algorithms and assertions.
   - Run the repository's full linter, formatter, type-checker, and test-hygiene checks (no internal-helper mocks introduced by inlining).
   - Prove byte-for-byte output parity against the baseline fixture and run in-memory mutation proofs showing checks still catch defects (verifying test-failure exit codes, confirming tests executed).
   - Estimate reusable helper lines.
6. **Shared-helper PR and PR-size split check.** When multiple callers share repeated code, split it into one shared-helper PR. When a diff exceeds the repository size limit (for example, over 400 lines warns and over 600 lines splits), split into cohesive slices unless the user explicitly requested one combined PR.
7. **Verify, restore ready, and report.** Re-run tests and checks, re-measure runtime with interleaved A/B pairs, flip draft PRs back to ready, confirm prior approvals survived (note any invalidated approval), and complete every item in [output.md](output.md).
