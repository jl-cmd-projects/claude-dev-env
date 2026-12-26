# Press steps and dots

Pressing a move opens its steps below the moves row with colored action dots beside each step, inline `Learned:` previews on closed steps when space allows, stack tiles for long runs of alike actions, desktop hover summary popovers on closed items, and expandable step detail showing non-redundant `Learned:` notes and grouped parts.

## Sub-features

- `press-move-open-close` opens a move's steps with `▾` and `✕ Close`, keeping every status, move, and goal word intact across widths; closed steps preview distinct `Learned:` notes inline when no step detail is open and spare rows allow.
- `press-move-paging` opens long moves around the active step and pages with `Earlier` and `Later` (anchored windows step by edge).
- `press-action-dots` shows colored action dots (`⌕`, `✎`, `▷`, `⑂`, `✕`) beside steps; pressing a dot reveals plain action words below the step (omitted when step detail already lists that outcome and label).
- `press-dot-stacks` folds six or more alike non-helper actions into one stack tile (`⌕…`) that unfolds on press, auto-selects its newest action in one click (yielding the preview at exact-fit height), and collapses with `Fold`.
- `press-step-detail` opens grouped parts and non-redundant `Learned:` notes when pressing a step title, shows the bold full title only when the step row clipped it, shows `Nothing yet` when a step has no actions, and clears another step's selected dot or stack.
- `press-hover-cards` attaches desktop-only native hover summary popovers (`hover={{ display: 'flex' }}`, redacted and clipped to 64 cells) to closed moves, closed steps, unlit dots, and stacked runs, while suppressing popovers on already-open moves, already-expanded steps, and already-lit dots.

## How to get to it (user POV)

- Press any move label in the moves row to open its steps; press the move again or `✕ Close` to shut it.
- Press any action dot (`⌕`, `✎`, `▷`, `⑂`, `✕`) or stack tile (`⌕…`) beside a step to inspect actions.
- Press a step title to inspect its full title, `Learned:` line, and grouped parts.

## Driving it with verify-session-strip

Preconditions:

- `node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs doctor` prints `Doctor command: ready`.

- **Run press-and-dots proof.** Run `node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs run --feature press`. The command validates the plugin and runs the live desktop press-matrix test in `e2e/moves.e2e.mjs`.
- **Run full press and chaos suites.** For action dots, stacked runs, hover cards, inline `Learned:` previews, step detail, and deduplication, run `claude plugin test packages/session-strip` and `node --experimental-strip-types --test packages/session-strip/e2e/moves.e2e.mjs packages/session-strip/e2e/chaos.e2e.mjs`.
- **Proof.** Inspect `summary.json` and `e2e-press.log` in the printed evidence folder. Confirm every move opens and closes across widths (`140`, `100`, `71`, `46`, `30`) while keeping every status, move, and goal word intact.

## Gotchas

- On desktop surfaces, action dot colors are rendered as a colored underline `Box` below the `Button` so all three desktop-app releases preserve the color.
- In short windows, `register.tsx` first sheds `doing`, `goal`, and `bar` to free a row for an open move; dots drop before steps do, and opened panels fall back to a 1-row horizontal drawer when space is tight.
- Starting a new request closes any open move panel. Terminal surfaces omit hover cards altogether.
