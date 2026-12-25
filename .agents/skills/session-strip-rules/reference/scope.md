# Scope of the session strip check

## Step size

One event is one step. That matches the code, where each event is one `update()` of the atom in `register.tsx`.

## Bounds

At most two steps, ids `1` and `2`, names `A`, `B` and none, questions `q1?` and `q2?`, finish reasons `answer` and `aborted`, waiting counts 0 and 1, and the verdicts `left`, `unknown` and `done`. The walk calls `view()` and `movesOf()` for each state, both while the agent works and after.

## Assumptions

These mirror `register.tsx` by hand.

- While an `AskUserQuestion` call is open, the person submits no prompt and no turn starts or finishes.
- An `answered` event follows only an `asked` event.
- After each plan change, one `listed` event carries every planned step of the record.
- When the verdict reads done and every step is finished, the record finishes its last step too.

## Not covered

- `register.tsx` itself, including the survey case that hides the strip and the origins that count as a person.
- The record that the steps come from (`journal.ts`). The model hands the strip any list of steps, so it covers each list the record can send, up to two steps. `packages/session-strip/tests/strip.property.test.mjs` drives the record with generated plan events and checks the same rules.
- `planChange()`, `questionAsked()`, `questionIn()` and `clean()`, so which replies count as a question is not checked. `packages/session-strip/tests` covers these with generated input.
- An opened move and its `Earlier` and `Later`, which need more than two steps. `packages/session-strip/tests/moves.property.test.mjs` covers them.
- Questions that a helper agent asks, which the strip ignores by design.
- Whether the small model's verdict on the closing message is right.
