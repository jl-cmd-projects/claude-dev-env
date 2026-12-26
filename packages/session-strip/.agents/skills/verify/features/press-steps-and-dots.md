# Press steps and dots

Pressing a move opens its steps below the moves row with colored action dots beside each step, stack tiles for long runs of alike actions, and expandable step detail showing `Learned:` and grouped parts.

## Sub-features

- `press-move-open-close` opens a move's steps with `▾` and `✕ Close`, keeping every status, move, and goal word intact across widths.
- `press-move-paging` opens long moves around the active step and pages with `Earlier` and `Later`.
- `press-action-dots` shows colored action dots (`⌕`, `✎`, `▷`, `⑂`, `✕`) beside steps; pressing a dot reveals plain action words below the step.
- `press-dot-stacks` folds six or more alike actions into one stack tile (`⌕…`) that expands on press and collapses with `Fold`.
- `press-step-detail` opens a step's full title, `Learned:` note, and grouped parts when pressing the step title.

## How to get to it (user POV)

- Press any move label in the moves row to open its steps; press the move again or `✕ Close` to shut it.
- Press any action dot (`⌕`, `✎`, `▷`, `⑂`, `✕`) or stack tile (`⌕…`) beside a step to inspect actions.
- Press a step title to inspect its full title, `Learned:` line, and grouped parts.

## Driving it with verify-session-strip

Preconditions:

- `node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs doctor` prints `Doctor command: ready`.

- **Run press-and-dots proof.** Run `node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs run --feature press`. The command validates the plugin and runs live desktop press-matrix tests in `e2e/moves.e2e.mjs`.
- **Run full press and chaos suites.** Run `claude plugin test packages/session-strip` and `node --experimental-strip-types --test packages/session-strip/e2e/chaos.e2e.mjs`.
- **Proof.** Inspect `summary.json` and `e2e-press.log` in the printed evidence folder. Confirm every move opens and closes across widths (`140`, `100`, `71`, `46`, `30`) while keeping every status, move, and goal word intact.

## Gotchas

- On desktop surfaces, action dot colors are rendered as a colored underline `Box` below the `Button` so all three desktop-app releases preserve the color.
- In short windows, dots drop before steps do, and opened panels use only rows left free.
- Starting a new request closes any open move panel.
