# Desktop app visual proof

Desktop app visual proof launches the shipped Linux Claude desktop app across three releases (`6.28899.6`, `18.35363.2`, and newest) with `packages/session-strip` installed, capturing light-theme, pressed-move, and dark-theme screenshots plus `proof.json`.

## Sub-features

- `desktop-moves-goal-bars` renders `"Ship the checkout page"` with `⚑` goal flag, `✓` / `▶` / `○` marks, and colored segmented bars across all three releases.
- `desktop-press-open-dots` clicks the active move button (`▶ Build page`) via `xdotool` after `Read` and `Bash` calls, opening `▶ Build the page` with `⌕` and `▷` colored action dots and `✕ Close`, verifying all words remain intact.
- `desktop-dark-theme` launches each release with `--force-dark-mode`, saving `<release>-dark.png` and confirming the band renders above the prompt.

## How to get to it (user POV)

- Install `session-strip` in the Claude desktop app, open the Code tab, send `"Ship the checkout page"`, let tasks and tool calls run, and click the active move button.
- Switch the desktop app to dark appearance and confirm the strip remains readable above the message box.

## Driving it with verify-desktop-app

Preconditions:

- 64-bit Ubuntu 24.04 or newer (local Linux host, cloud session, or the `Mods in the desktop app (ubuntu)` GitHub Actions job).
- `node packages/claude-dev-env/.agents/skills/mod-in-desktop-app/scripts/verify-desktop-app.mjs doctor` prints `Doctor command: ready`.

- **Run all three releases.** Run `node packages/claude-dev-env/.agents/skills/mod-in-desktop-app/scripts/verify-desktop-app.mjs run --mod packages/session-strip --out /tmp/session-strip-desktop`. The driver reads `packages/session-strip/e2e/desktop-app.json`, seeds `notes.txt`, allows `Read` and `Bash(true)`, runs the task and tool calls, captures `<release>.png`, clicks the active move to capture `<release>-open.png`, and relaunches with `--force-dark-mode` to capture `<release>-dark.png`.
- **Inspect evidence.** Open `<release>.png`, `<release>-open.png`, and `<release>-dark.png` (or crop the band per [mod-in-desktop-app evidence](../../../../claude-dev-env/.agents/skills/mod-in-desktop-app/reference/evidence.md)) alongside `proof.json`.
- **Proof.** Exit code `0` with `session-strip: 3/3 app releases show the words, marks and bars asked for in each color`, plus intact `<release>.png`, `<release>-open.png`, `<release>-dark.png`, and `proof.json` in the output folder.

## Gotchas

- Windows and macOS cannot run the Linux desktop app binary locally; on those hosts, `verify-session-strip.mjs doctor` reports desktop-app capture as delegated to Ubuntu CI (`Mods in the desktop app (ubuntu)`), which uploads the `desktop-app-windows` artifact.
- `colors.mjs` pixel color counts apply to light-theme `<release>.png` and `<release>-open.png`; dark-theme `<release>-dark.png` checks band presence between the pink observer edges and is inspected visually.
- Any change under `packages/session-strip/` or `mod-in-desktop-app/scripts/` triggers the `Mods in the desktop app (ubuntu)` CI job automatically.
