# Desktop app visual proof

Desktop app visual proof launches the shipped Linux Claude desktop app across three releases (`6.28899.6`, `18.35363.2`, and newest) with `packages/session-strip` installed, capturing 24 screenshots (8 per release: initial light view, 6 sequential live click states, and dark theme) plus `proof.json` under `<out>/session-strip/`.

## Sub-features

- `desktop-moves-goal-bars` renders `"Ship the checkout page"` with `✓` / `▶` / `○` marks and colored segmented bars across all three releases in `<release>.png`.
- `desktop-press-open-dots` drives 6 sequential `xdotool` clicks (`e2e/desktop-app.json`: `active-move`, `action-dot`, `step-title`, `close`, `done-move`, `planned-move`), capturing `<release>-click-1-active-move.png` through `<release>-click-6-planned-move.png`, blurring focus above the band before each capture so hover popovers close cleanly, and verifying colors, words, `Close`, action labels, step expansion, and opened move text.
- `desktop-dark-theme` launches each release with `GTK_THEME=Adwaita:dark` and `--force-dark-mode`, saving `<release>-dark.png` and running `judgeDarkBand` (band presence, non-blank foreground pixels, hued pixels, and brighter neutral text pixels).

## How to get to it (user POV)

- Install `session-strip` in the Claude desktop app, open the Code tab, send `"Ship the checkout page"`, let tasks and tool calls run, and click the active move button.
- Switch the desktop app to dark appearance and confirm the strip remains readable above the message box.

## Driving it with verify-desktop-app

Preconditions:

- 64-bit Ubuntu 24.04 or newer (local Linux host, cloud session, or the `Mods in the desktop app (ubuntu)` GitHub Actions job).
- `node packages/claude-dev-env/.agents/skills/mod-in-desktop-app/scripts/verify-desktop-app.mjs doctor` prints `Doctor command: ready`.

- **Run all three releases.** Run `node packages/claude-dev-env/.agents/skills/mod-in-desktop-app/scripts/verify-desktop-app.mjs run --mod packages/session-strip --out /tmp/session-strip-desktop`. The driver reads `packages/session-strip/e2e/desktop-app.json`, seeds `notes.txt`, allows `Read` and `Bash(true)`, runs the task and tool calls, captures `<release>.png`, runs the 6 sequential clicks (`<release>-click-1-active-move.png` through `<release>-click-6-planned-move.png`), and relaunches with `GTK_THEME=Adwaita:dark` and `--force-dark-mode` to capture `<release>-dark.png` under `/tmp/session-strip-desktop/session-strip/`.
- **Inspect and show evidence.** Open `<release>.png`, `<release>-click-1-active-move.png` through `<release>-click-6-planned-move.png`, and `<release>-dark.png` (or crop the band per [mod-in-desktop-app evidence](../../../../claude-dev-env/.agents/skills/mod-in-desktop-app/reference/evidence.md)) alongside `proof.json`, and always show the full-size captured screenshots and proofs to the user in your reply or a linked screenshot artifact.
- **Proof.** Exit code `0` with `session-strip: 3/3 app releases show the words, marks and bars asked for in each color`, plus intact 24 PNGs (8 per release) and `proof.json` in `<out>/session-strip/`.

## Gotchas

- Windows and macOS cannot run the Linux desktop app binary locally; on those hosts, `verify-session-strip.mjs doctor` reports desktop-app capture as delegated to Ubuntu CI (`Mods in the desktop app (ubuntu)`), which uploads the `desktop-app-windows` artifact.
- `colors.mjs` pixel color counts apply to `<release>.png` and all six `<release>-click-*.png` captures; `app.mjs` clicks an empty canvas blur point above the band and moves the pointer to `(5, 5)` before each post-click capture so native hover popovers close before pixel counting. Dark-theme `<release>-dark.png` runs `judgeDarkBand` and is inspected visually.
- Any change under `packages/session-strip/` or `mod-in-desktop-app/scripts/` triggers the `Mods in the desktop app (ubuntu)` CI job automatically.
