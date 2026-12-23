---
description: Converging cleanup loop - repeat /simplify until clean, then repeat /code-review --fix until clean
argument-hint: [PR URL, branch, or blank for the current diff]
---

Run the converging cleanup loop on the target: `$ARGUMENTS` (blank means the
current branch's diff). Each phase invokes an existing skill with the Skill
tool and repeats it until a pass returns zero new findings.

Keep the loop's cleanup, verification, commit, push, and finish-report fields.

### Completion rule

For a live job fix under `alwaysfix` in a preset repository, answer every finding and verify the pushed head with a clean review pass. For other work, a phase can end after you apply, test, commit, and push its nit-only fixes.

If later work creates an uncommitted out-of-scope diff, stop and report it. Leave the diff untouched.

## Effort

Run each model call at an allowed pair from
`docs/rule-guides/subagent-model-effort.md`. When a measured run shows a gain,
move up one rung of the ladder in `docs/model-choice/escalation.md`. Measure
per `docs/model-choice/measuring.md`.

## Stack context

Before any fixes, load and review the full PR stack, from its base through the
target PR. Read every PR and diff in the stack. Use that full context to judge
each proposed simplify or code-review fix. Apply a fix only when it fits the
stack's design, intent, and changes.

## Phase A — loop /simplify

1. Invoke the `simplify` skill on the target (the same review the user gets
   from `/simplify <target>`). Let it run its 4-lens fan-out and apply its
   fixes.
2. After each pass: run the scoped test suite (test files beside the touched
   code, not the full repo suite), commit once (`git commit -F <file>`, body
   written with the Write tool, Co-Authored-By line, 10-minute timeout — the
   pre-commit gate runs its own tests), and push to the PR head branch. The PR
   keeps its draft or ready state.
3. Repeat after substantive findings, under `alwaysfix`, or at the user's request.
   **Skips are sticky:** carry every adjudicated skip
   forward into the next pass as "already adjudicated — do not re-report: ..."
   context, or the loop never converges.
4. Phase A converges when a full pass returns zero new findings or the completion rule permits ending after a nit-only pass. For a one-line or two-line change, a single combined-lens agent can run the confirmation pass.

## Phase B — loop /code-review low --fix

1. Invoke the `code-review` skill with arguments `low --fix` on the same
   target. Let it report findings and apply its fixes. When the host has no
   `code-review` skill, invoke the `e-code-review` skill with `low --fix`
   instead. It runs the same review and fix steps.
2. After any pass that changed files: test, commit, push as in Phase A.
3. Repeat until a pass reports zero findings or the [round cap](../.agents/skills/pr-lifecycle/reference/review-loop-before-merge.md) is reached. Apply the completion rule after a nit-only pass.

## Finish

When both phases meet the completion rule, mark a draft pull request ready with `gh pr ready`. Confirm its ready state.

Report: passes run per phase, commits pushed with hashes, fixes applied, and
the standing skip list with reasons.

## Constraints (observed under headless runs)

- Run this loop in the main session. A wrapper subagent cannot see the
  `code-review` skill, and a nested agent's own subagent reports route to the
  main session instead of back to it.
- Scope test runs to the touched files; a full-suite run can outlive one
  foreground tool call.
- A hung or newly slow test suite is a finding to investigate, not an
  inconvenience.
