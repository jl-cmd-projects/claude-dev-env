# Scope, bounds, and coverage

## Coverage map

| File | Functions covered |
| --- | --- |
| `packages/session-strip/hooks/journal.ts` | `record`, `planned`, `tasksFound`, `moved`, `taskChanged`, `taskDeleted`, `backToPaused`, `stillFromLastAsk`, `prompted`, `interjected`, `turnStarted`, `turnEnded`, `actionEnded`, `labelled`, `answered` |
| `packages/session-strip/hooks/moves.ts` | `isPlanned`, `movesOf`, `plannedMoves`, `unplannedMoves`, `currentIn`, `stepMarksOf` |
| `packages/session-strip/hooks/drill.ts` | `CLOSED`, `isOpen`, `pageSize`, `pressClose`, `pressNeeds`, `pressMove`, `pressStuck`, `pressStep`, `pressPart`, `pressRun`, `foldRun`, `pressAction`, `showMore`, `showOlder`, `anchorAt`, `shownOf` |
| `packages/session-strip/hooks/steps.ts` | `EMPTY_JOURNAL`, `enter`, `addAction`, `withinLimit`, `isHelpRunning`, `isInHand`, `isSetAside` |
| `packages/session-strip/hooks/helpers.ts` | `helperStarted`, `helperEnded`, `withHelper`, `withEnd`, `outcomeWith` |
| `packages/session-strip/hooks/view.ts` | `planOf`, `stepsOf`, `actionsOf`, `doingOf` |
| `packages/session-strip/types/index.d.ts` | `Journal`, `RecordStep`, `Action`, `Move`, `Drill`, `DrillAnchor` |

## Bounds

1. **Journal + Moves BFS (`exploreJournalMoves`)**:
   - Exhaustive breadth-first search from `EMPTY_JOURNAL` up to depth `4` (`--maxDepth` default `4`).
   - Canonical state key deduplicates on `(ask, ending, currentStepId, asked, doing, moves, steps, actions)`.
   - Bounded step slots: desktop plan items (`plan:1`, `plan:2`) and tasks (`task:1`, `task:2`) with titles `'A'` and `'B'`, `serial <= 2` for `planned`, `serial <= 3` and `< 2` actions for `actionStarted`, `ask < 2` for `prompted`.
   - Event alphabet covers `planned`, `tasksFound`, `taskChanged` (plain and helper), `moved`, `prompted`, `interjected`, `answered`, `turnStarted`, `turnEnded` (finished and stopped), `actionStarted`, `actionEnded`, and `labelled` with custom move groupings.
   - At commit `d866f2ef8`, explores `17,128` unique states and `54,566` transitions exhaustively to depth 4.

2. **Drill BFS (`exploreDrill`)**:
   - Exhaustive breadth-first search from `CLOSED` with zero depth cap (safety limit `20,000` states).
   - Bounded ids: `moveId` in `['0', '1']`, both planned and unplanned `isPlan` modes, `stepId` in `['s1', 's2']`, `partId` `'p1'`, `runId` `'r1'`, `actionId` `'a1'`, `pages <= 3`, `dotPages <= 2`, anchors `('start', 0)` and `('end', 5)`.
   - Evaluates `shownOf` against a 10-step sample list on every reachable state.
   - At commit `d866f2ef8`, exhausts all `1,730` unique reachable states and `33,140` transitions.

3. **Action cap + Helper retention grid (`verifyActionCapAndHelpers`)**:
   - Exhaustive Cartesian grid over `runningCount` in `{0, 1, 2, 3}`, `finishedCount` in `{0, 1, 2}`, `extraActions` in `{400, 405}`, and `endOutcome` in `{'passed', 'failed', 'stopped'}` (`72` scenarios).

## Assumptions and exclusions

- One `record(journal, event)` call or one `drill.ts` handler call is one atomic transition, matching `register.tsx`.
- `stuckOn` heuristics, `redact.ts` redaction rules, `plain.ts` phrasing rules, React rendering in `draw.tsx`, and `register.tsx` hook wiring stay outside this check (`packages/session-strip/tests` and `.agents/skills/session-strip-rules` cover strip rendering and redaction).
- Counterexamples longer than depth 4 in `journal.ts` + `moves.ts` require passing a higher `--maxDepth`.
