# Evidence and proof standards

`verify-session-strip.mjs run` writes proof artifacts into the printed evidence folder (preserved after cleanup):

- `doctor.json` records tool versions, plugin version, platform, and desktop-app capability at run start.
- `summary.json` records the selected feature, every command run, exit code, duration, and pass/fail status.
- `<step>.log` captures full stdout and stderr for every validation and test step.

Proof standards:

- Exercise user-visible strip outputs (`AbovePrompt` rendered tree, button keys `move:`, `step:`, `dot:`, `part:`, `action:`, `needs`, `stuck`, `close`, `archive`, and shipped desktop-app screenshots).
- Verify side effects alongside visible rows (redacted payloads sent to the small model, persisted session state across reloads, clean sandbox removal).
- Claim desktop-app visuals only from `<release>.png`, `<release>-click-1-active-move.png` through `<release>-click-6-planned-move.png`, `<release>-dark.png`, and `proof.json` under `<out>/session-strip/` produced by `verify-desktop-app.mjs run`.
- Always show the captured screenshots and proof outputs to the user in your reply or a linked screenshot artifact when reporting visual or UI work done.
