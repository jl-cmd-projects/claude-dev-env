# Properties and findings

## Properties

| Property | Plain statement | Harm if broken |
| --- | --- | --- |
| `SingleActiveMove` | Working mode marks at most one move as `now`, idle mode marks zero moves and zero step segments as `now`, every move has a unique id and non-empty label across one to three moves, and `doingOf` stays non-empty. | The strip highlights two moves at once, leaves a move lit after work stops, or renders blank or duplicate move rows. |
| `OneInProgressStep` | Every reachable journal holds at most one `in_progress` step and unique step ids. | Two steps claim to be running at once or collide under one id, scrambling move grouping and drill selection. |
| `ActiveInProgressStepMarked` | Whenever a non-set-aside `in_progress` step is present in `planOf(journal)`, working mode marks the move containing that step as `now`. | The active step in the turn record disagrees with the highlighted move on screen. |
| `ActivePausedStepInHandMarked` | Whenever a non-set-aside `paused` step sits at `currentStepId` and is present in `planOf(journal)`, working mode marks the move containing that step as `now`. | A carried paused task returned to hand disappears from the active move highlight while the strip still treats it as in hand. |
| `DrillWellFormed` | Every reachable drill state keeps positive page counts, string ids, mutual exclusion between `isAskOpen` and an open `moveId`, and bounded non-blank slices from `shownOf`. | Opening a move or prompt box leaves conflicting panels open or renders empty or out-of-range step slices. |
| `DrillCloseAndToggle` | `pressClose` always returns `CLOSED`, a second press on an open move, stuck action, or needs-you box closes it, `pressStep` toggles `stepId` and clears `partId`, and `foldRun` clears `runId` plus any folded `actionId`. | Clicking an open move, step, or close button fails to close or leaves stale nested selection behind. |
| `ActionCapAndHelperRetention` | Adding actions past the 400-action cap retains every action with a running helper, evicts older plain or finished-helper actions, and drops closed helpers once another action arrives. | Long turns drop an active background helper from the strip or grow `journal.actions` past the cap after helpers finish. |

## Findings at sync commit `d866f2ef8`

The baseline run on `d866f2ef8` passes five properties (`SingleActiveMove`, `OneInProgressStep`, `DrillWellFormed`, `DrillCloseAndToggle`, `ActionCapAndHelperRetention`) and reports two open findings in `origin/main`. Remove an entry below only in the change that fixes it.

### 1. `ActiveInProgressStepMarked` (3 steps)

1. `tasksFound([1:A in_progress])` creates `task:1` as `in_progress` with `currentStepId = 'task:1'`.
2. `interjected("Switch focus")` carries `task:1` with `isFromLastAsk` set while keeping `currentStepId = 'task:1'`.
3. `tasksFound([1:A in_progress, 2:B in_progress])` adds `task:2`, keeps `task:1` as `in_progress` via `enterUnderWay`, pauses `task:2`, and then `stillFromLastAsk` in `hooks/journal.ts` restores `isFromLastAsk` on `task:1`.

In `plannedMoves` (`hooks/moves.ts`), `hasNew` holds for `task:2`, so `inOrder` keeps only `task:2` and marks move `1` (`task:2`) as `now` while `planIn(journal)` reports `task:1` as `in_progress`.

### 2. `ActivePausedStepInHandMarked` (3 steps)

1. `tasksFound([1:A in_progress, 2:B in_progress])` enters `task:1` and pauses `task:2`.
2. `taskChanged(1:A -> pending)` invokes `backToPaused`, returning `currentStepId` to `task:2` with `status = 'paused'`.
3. `interjected("Switch focus")` (or `prompted("Build it")`) carries `task:2` with `isFromLastAsk` set while keeping `currentStepId = 'task:2'` and `status = 'paused'`.

In `plannedMoves` (`hooks/moves.ts`), `activeId` equals `'task:2'`, yet `inOrder` filters carried steps by `step.status === 'in_progress' || !oldIds.has(step.id)`. That excludes `task:2`, leaving `workingMoves` with zero moves marked `now` even though `task:2` is active in hand and reported as `in_progress` by `planIn(journal)`.
