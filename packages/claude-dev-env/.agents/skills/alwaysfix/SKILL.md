---
name: alwaysfix
description: Keep a long automated job running while every obstacle it hits ends as a merged fix whose end-to-end test reproduces it, so the same problem never stops the job twice. Use for /alwaysfix, or when a long-running automation or production run keeps hitting failures.
---

# Always fix

## What this does

A long automated job keeps running while every problem it hits gets a lasting fix. Each fix is tested, reviewed, and merged, so the same problem never stops the job twice.

[The flowchart](reference/flowchart.md) shows the loop as boxes.

## Discipline

Production operations for a long-running automation, with incident triage and test-driven remediation.

## The goal

Every obstacle the live run hits ends as a merged pull request whose end-to-end test reproduces it.

## Invariants

- Only the repository's own code acts on production systems. No hand-driven step or ad-hoc script touches them, including for diagnosis.
- Each missing capability lands test-first, as an end-to-end test: red on the old code, then green on the fix. Avoid unit tests.
- One failing work item never halts the run. Failures are typed as item-blocked (park the item and go on) or run-fatal (stop the run: auth required, source changed, provenance mismatch, runtime crash).
- Production data is backed up or snapshotted before each production write.
- The operator is never the fallback. A fix that needs a person to click, sign in, or approve on each run fails this goal.

## Open route

Reach the goal any way that works. Use the world as your oyster. The loop below is a starting point. Adapt it to the project.

## The loop

One pass per incident. [The failure modes](reference/failure-modes.md) lists what this loop catches.

1. **Supervised run with observability.** A supervisor process runs the job, with a stop file it checks at item boundaries, a log per item, and run artifacts such as screenshots or recordings where the job drives a UI. A log tail filters for every terminal state: success lines, tracebacks, run-fatal errors, and job-stopped lines. A filter that matches success only is silent through a crash loop.
   In Git Bash on Windows, run the Monitor pipeline in the foreground. The [log reader](scripts/follow-log.sh) exits when Monitor stops its shell. Use one or more log paths and keep your existing filter. Example: `bash ~/.agents/skills/alwaysfix/scripts/follow-log.sh run.log | grep --line-buffered -Ei 'success|traceback|run-fatal|job-stopped'`.
2. **Contain first.** On a run-fatal or a repeating failure, write the stop file so the run halts at an item boundary. Keep the parts that are not affected running.
3. **Evidence before theory.** Read the item log and the artifacts at the failure timestamp. When code meets a state it cannot identify, it saves a sanitized snapshot of that state, with no secrets. The next diagnosis then reads the snapshot and does not guess. Rule out each hypothesis with evidence before you move to the next one.
4. **Root cause over symptom.** Trace the call path down to the transport or I/O layer. Ask why the existing tests missed the defect. The usual answer is a unit test that mocks a layer above the defect. Write the new test end-to-end:
   - It drives the job's own entry point through every production layer, including transport, retries, and wrappers.
   - It runs against a local stand-in for the external system: a captured or recorded copy of the pages or responses, served locally. Use a headless or sandbox instance where one exists.
   - It asserts on the outcome a user of the job observes.
   - It fails on the old code before any fix is written.
5. **Delegate the fix with a complete brief.** A fresh worker gets the evidence, the root cause, the invariants it must not break, the end-to-end test that must go red then green, and a one-line outcome. The worker adds no unit tests. The worker branches from the default branch, pushes, and answers every review finding until the review checks are green.
6. **Run the fix live before merge.** Apply the pushed commits to a dedicated run worktree that is separate from development checkouts. Run the suites. Each failure must be a known one that you can explain. Then clear the stop file and restart the supervisor. The live run is the acceptance test. Where the repository's own rules require an offline proof, that proof stands in for the live run before the merge.
7. **Loop until it passes live, or in the offline proof that stands in.** Each failure there brings new evidence and goes back to step 3. One incident often peels in layers: detection, then the transport, then an unhandled branch of a state machine.
8. **Close the loop.** Merge through the queue on green checks, and remove finished items from the task list. A red check caused by the default branch is named with its exact test and numbers, and fixed on the default branch. The feature branch carries no fix for it.

## Done when

- Each obstacle hit live has a merged pull request whose end-to-end test fails on the code before the fix.
- The project's job runs under a supervisor with a stop file, logs per item, and a log filter that matches every terminal state.
- No step of the run needs a person during the run.
