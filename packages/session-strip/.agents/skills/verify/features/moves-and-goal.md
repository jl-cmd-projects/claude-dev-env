# Moves and goal

Moves and goal summarize the whole job under the status line as a plain now line, up to three plain moves marked `▶`, `✓`, or `○` with segmented progress bars on wide screens, and the user's goal after `⚑`.

## Sub-features

- `moves-now-line` shows one plain line under status taken from the active step or request, with no file names, commands, or counts.
- `moves-three-bars` renders up to three moves with `✓` (green), `▶` (blue), and `○` (gray) marks and segmented bars.
- `moves-goal-flag` displays the user's request after `⚑` alongside or below the moves, excluding chat messages and multi-part caveats.
- `moves-responsive` adapts to narrow columns (`< 72`) and hides moves in short windows when status and questions need the rows.

## How to get to it (user POV)

- Send a clear work request (such as `"Ship the checkout page"`) in Claude Code while `session-strip` is loaded.
- Watch the now line, segmented bars, move marks, and `⚑` goal update as tasks or steps advance.

## Driving it with verify-session-strip

Preconditions:

- `node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs doctor` prints `Doctor command: ready`.

- **Run moves proof.** Run `node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs run --feature moves`. The command validates the plugin and runs live moves and goal assertions in `e2e/moves.e2e.mjs`.
- **Run full moves suite.** For layout or label changes, run `node --experimental-strip-types --test packages/session-strip/e2e/moves.e2e.mjs packages/session-strip/e2e/labels.e2e.mjs`.
- **Proof.** Inspect `summary.json` and `e2e-moves.log` in the printed evidence folder. Confirm `three moves show the current one and the goal` and `the line under working says what the current step is on desktop` passed.

## Gotchas

- Chat-only prompts such as `"hello"` or `"thanks"` suppress both the goal flag and a request-derived now line.
- Counts, file paths, and terminal control characters are stripped from the now line and moves.
- Terminal resize tests inside `e2e/moves.e2e.mjs` require `tmux` and skip automatically on Windows.
