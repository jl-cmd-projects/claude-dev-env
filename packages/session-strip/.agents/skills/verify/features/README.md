# session-strip verification map

This directory is the maintained source for verifying user-facing behavior of `packages/session-strip`. Read this index before driving the plugin, then follow the matching feature file as the recipe.

## Baseline preconditions

- Node.js 22 or newer and `claude` are on `PATH`.
- Run `node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs doctor` and require `Doctor command: ready`.
- Every live E2E test creates its own disposable sandbox (`HOME`, `USERPROFILE`, `CLAUDE_CONFIG_DIR`, `CLAUDE_CODE_TMPDIR`) and tears it down on exit.
- Visual desktop-app proof runs on 64-bit Ubuntu 24.04+ or in the `Mods in the desktop app (ubuntu)` CI job via `mod-in-desktop-app`.

## Driving conventions

- Run local feature proofs through `node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs run --feature <id>`.
- Keep quoted flags and `--test-name-pattern` values literal.
- Prefer stable button keys (`move:`, `step:`, `dot:`, `part:`, `action:`, `needs`, `stuck`, `close`, `archive`) and rendered text over pixel coordinates.
- Keep proof artifacts in the printed evidence folder after cleanup.

## Proof and skip reporting

- Record the feature ID, commands, exit codes, and full stdout/stderr logs in `summary.json` and `<step>.log`.
- Desktop-app visual claims require `<release>.png`, `<release>-click-1-active-move.png` through `<release>-click-6-planned-move.png`, `<release>-dark.png`, and `proof.json` under `<out>/session-strip/` across all three default releases (`6.28899.6`, `18.35363.2`, newest), and the captured screenshots must be shown to the user.
- When running on Windows or macOS, report desktop-app visual proof as delegated to Ubuntu CI (`Mods in the desktop app (ubuntu)`).

## Feature entry contract

Each feature file starts with an H1 title and one paragraph describing the user-visible behavior. It then uses four H2 sections in this order:

1. `Sub-features` lists short IDs with one line for each behavior.
2. `How to get to it (user POV)` lists every user entry point.
3. `Driving it with <harness>` starts with `Preconditions:` and pairs each user action with an exact command and observable result.
4. `Gotchas` lists traps that can waste or invalidate a verification run.

## Features

- [Status and warnings](./status-and-warnings.md) covers ready, working, needs-you questions and permissions, stuck failures, waiting jobs, done verdict, and Archive.
- [Moves and goal](./moves-and-goal.md) covers the now line, up to three plain moves with segmented bars, goal after `⚑`, and narrow or short window layout.
- [Press steps and dots](./press-steps-and-dots.md) covers pressing a move to open steps, colored action dots, stacking six alike into `⌕…` / `Fold`, and step detail with `Learned:` and grouped parts.
- [Secret hiding](./secret-hiding.md) covers redacting secrets to `[hidden]` in steps, questions, closing messages, Archive replies, and small-model calls.
- [Desktop app visual proof](./desktop-app-visual-proof.md) covers running the shipped Claude desktop app across three releases for goal flag, moves row, pressed move with action dots, and dark theme.
