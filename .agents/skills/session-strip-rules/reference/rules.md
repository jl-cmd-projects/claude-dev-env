# Rules and known findings

## Rules

| Rule | Plain sentence |
| --- | --- |
| `QuestionNeverHidden` | While a question waits for the person, the strip shows a question. |
| `NothingShownTwice` | No line appears twice, and no two moves share a name. |
| `DoneNeverWithUnfinished` | The strip does not say done while a named step is unfinished. |
| `DoneOnlyWhenJudged` | The strip says done only after the closing message is judged finished and nothing still runs. |
| `OneCurrentStep` | At most one step is current. |
| `CurrentStepShown` | While the agent works, the move that holds the current step is the one marked. |

## Findings at the sync commit

The default run has none, so any broken rule is new. Remove an entry below in the change that fixes it.

### QuestionNeverHidden with --overlap

`q1?` is asked, `q2?` is asked, the `q1?` call returns, and the `answered` event clears `q2?`. Whether Claude Code runs two `AskUserQuestion` calls at once is not verified, so this is conditional until a live session shows it.
