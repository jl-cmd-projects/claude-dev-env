# Rules and known findings

## Rules

| Rule | Plain sentence |
| --- | --- |
| `QuestionNeverHidden` | While a question waits for the person, the strip shows it. A permission box beside a question shows once the question is answered. |
| `NothingShownTwice` | No line appears twice. |
| `DoneNeverWithUnfinished` | The strip does not say done while a named step is unfinished. |
| `DoneOnlyWhenJudged` | The strip says done only after the closing message is judged finished and nothing still runs. |
| `OneCurrentStep` | At most one step is current. |
| `CurrentStepShown` | While working, the move holding the current step is marked, and no move is marked current when not working. |
| `PersonBeforeStuck` | While a question or a permission box waits, the headline says the agent needs the person. |
| `StuckOnlyWhileWorking` | The headline says stuck only while the agent works on something that keeps failing, and nothing waits for the person. |

## Findings at the sync commit

The default run has none, so any broken rule is new. Remove an entry below in the change that fixes it.

### QuestionNeverHidden with --overlap

`q1?` is asked, `q2?` is asked, the `q1?` call returns, and the `answered` event clears `q2?`. Whether Claude Code runs two `AskUserQuestion` calls at once is not verified, so this is conditional until a live session shows it. `PersonBeforeStuck` breaks in the same run for the same reason. The report says the model holds it because TLC names only the first rule that a state breaks.
