# Scope of the session strip check

## Step size

One event is one step. That matches the code, where each event is one `update()` of the atom in `register.tsx`.

## Bounds

At most two steps, ids `1` and `2`, names `A` and `B`, questions `q1?` and `q2?`, finish reasons `answer` and `aborted`, waiting counts 0 and 1, and the verdicts `left`, `unknown` and `done`. The walk calls `view()` with 2, 3, 4 and 6 rows.

## Assumptions

These mirror `register.tsx` by hand.

- While an `AskUserQuestion` call is open, the person submits no prompt and no turn starts or finishes.
- An `answered` event follows only an `asked` event.

## Not covered

- `register.tsx` itself, including the survey case that hides the strip and the origins that count as a person.
- `taskEvent()`, `questionAsked()`, `questionIn()` and `clean()`, so which replies count as a question is not checked. `packages/session-strip/tests` covers these with generated input.
- The `+N more` line, which needs three steps.
- Questions that a helper agent asks, which the strip ignores by design.
- Task tool calls that fail without a `deny`.
- Whether the small model's verdict on the closing message is right.
