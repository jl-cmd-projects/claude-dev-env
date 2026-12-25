# Scope of the session strip check

## Step size

One event is one step. That matches the code, where each event is one `update()` of the atom in `register.tsx`.

## Bounds

At most two steps, each from the desktop plan (`plan:1`, `plan:2`) or the task tools (`task:1`, `task:2`, only with a name and a plain status), names `A`, `B` and none, questions `q1?` and `q2?`, finish reasons `answer` and `aborted`, waiting counts 0 and 1, a permission box open or not, one failing action or none, and the verdicts `left`, `unknown`, `done` and `none`. The walk calls `view()` with 2, 3, 4 and 6 rows.

## Assumptions

These mirror `register.tsx` by hand.

- While an `AskUserQuestion` call is open, the person submits no prompt and no turn starts or finishes.
- An `answered` event follows only an `asked` event.
- After each plan change, one `listed` event carries every planned step of the record.
- A TodoWrite step (`todo:`) behaves as a task here, since a verdict checks off only a plan step.
- When the verdict reads done and every step is finished, the record finishes its last step too.
- The verdict `none` stands for a finished answer beside a plan the person stopped. The record keeps that plan and hands the strip none of its open steps.

## Not covered

- `register.tsx` itself, including the survey case that hides the strip and the origins that count as a person.
- The record that the steps come from (`journal.ts`). The model hands the strip any list of steps, so it covers each list the record can send, up to two steps. `packages/session-strip/tests/strip.property.test.mjs` drives the record with generated plan events and checks the same rules.
- `heldUpBy()` and `stuckOn()`, which decide what the box is for and when an action counts as failing. The live tests and `journal.test.ts` cover these.
- `planChange()`, `questionAsked()`, `questionIn()` and `clean()`, so which replies count as a question is not checked. `packages/session-strip/tests` covers these with generated input.
- The `+N more` line, which needs three steps.
- Questions that a helper agent asks, which the strip ignores by design.
- Whether the small model's verdict on the closing message is right.
