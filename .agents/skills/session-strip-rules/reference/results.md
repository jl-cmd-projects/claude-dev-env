# Read a result and update the model

## Which side is wrong

- **Code `BROKEN`, model holds.** The code broke a rule. Replay the printed events through `reduce` and `view`. If the person would see the wrong strip, fix the code and leave the rule as it is. `ModelMatchesCode` can still say `yes`, because the graphs compare `reduce` and not `view`.
- **Every rule holds, `ModelMatchesCode: NO`.** `reduce` changed behavior without breaking a rule. When the change is intended, edit the matching action until it says `yes`.
- **Code and model both `BROKEN`.** The design breaks the rule. Report the printed events.
- **Model `BROKEN`, code holds.** The model is out of date or wrong.

## TLC violations

Read each TLC violation with the pstack `/statechart` skill. It shows the shortest path in plain words, and draws the states when the check passes. Give it `model/SessionStrip.tla` and a config with `SPECIFICATION Spec`, `CONSTANT MaxOpen = 1` and one `INVARIANT` line per rule.

## Where each function lives

| Code in `packages/session-strip` | Model | Walk in `scripts/check.mjs` |
| --- | --- | --- |
| `listed()`, `onlyCurrent()` | `FromItems`, `OnlyCurrent` | `items`, `itemLists` |
| `moved()` | `Moved`, `PlanMoved` | `stepEvents` |
| `changed()`, the `created` case | `Changed`, `TaskCreated` | `stepEvents` |
| The other `reduce()` cases | `QuestionAsked` to `TurnFinished` | `moves` |
| `view()`, `shownSteps()`, `fitted()` | `Shown`, `Done`, the invariants | `broken` |
| `State` in `types/index.d.ts` | `vars` | `key`, `fromTla` |
| Event order in `register.tsx` | The guards on `open` | `moves` |

A new event kind needs an action in the model and a move in the walk.
