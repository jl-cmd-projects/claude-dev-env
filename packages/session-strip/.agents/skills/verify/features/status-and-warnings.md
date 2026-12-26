# Status and warnings

Status and warnings show where the agent stands at every moment above the message box: ready, working, checking whether it is done, waiting on background work or another session, needing user input for a question or permission prompt, stuck after two identical failures, stopped early, unfinished, unknown, or done with an Archive button.

## Sub-features

- `status-ready-working` shows ready before work, hides under a survey, and reads working during a turn without repeating `Working on your request` or an active move label.
- `status-needs-you` shows `✋ I need you` with an inline `→ <preview>` row for questions and permission boxes (replacing the headline at `maxRows === 1`); pressing it toggles the full unclipped question.
- `status-stuck` shows `⚠️ Stuck on:` when the same action fails twice with no later equal-or-higher-weight pass; pressing it opens the containing move, jumps to the failing step (centering on long moves with >6 steps), highlights the failing action, and toggles closed on a second press.
- `status-waiting` shows `⏳` naming up to 2 running background tasks, scheduled checks (`a scheduled check`), or busy delegated sessions (`+<N> more` when more wait).
- `status-done-archive` shows green done only when all steps finish and the closing verdict reads finished, and exposes `Archive` when available.

## How to get to it (user POV)

- Open a Claude Code session with `session-strip` enabled and observe the top headline row above the message box.
- Press `✋ I need you` to expand or fold a pending question.
- Press `⚠️ Stuck on:` to jump directly to the failing action.
- Press `Archive` when the session reaches done in the desktop app.

## Driving it with verify-session-strip

Preconditions:

- `node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs doctor` prints `Doctor command: ready`.

- **Run status proof.** Run `node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs run --feature status`. The command validates the plugin, checks `tests/inventory.test.mjs`, and runs the 3 smoke status tests in `e2e/states.e2e.mjs` (ready, working, pressing Stuck).
- **Run full status suite.** For deep status changes (including `needs-you` expansion, permissions, waiting, Archive, long-move Stuck jumps, and `Working on your request` suppression), run `claude plugin test packages/session-strip` and `node --experimental-strip-types --test packages/session-strip/e2e/states.e2e.mjs packages/session-strip/e2e/waiting.e2e.mjs`.
- **Proof.** Inspect `summary.json`, `validate.log`, `inventory.log`, and `e2e-status.log` inside the printed evidence folder. Confirm every step exited `0` and `scratchCleaned` is `true`.

## Gotchas

- An open task or todo keeps the strip off green even when the small model classifies the closing message as finished; a `done` verdict auto-completes the last `in_progress` app-plan step, and a set-aside interrupted plan downgrades `done` to ready.
- A reply that only asks a question back leaves `✋ I need you` on screen until the user answers; when two or more permission boxes are open simultaneously, the preview reads bare `Permission needed` until one is answered.
- `Archive` appears only when the `mcp__ccd_session_mgmt__archive_session` tool is present in the session.
